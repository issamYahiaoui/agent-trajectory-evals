"""The judge port: a fake for CI, and an OpenAI-compatible adapter tested against a local server."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, ClassVar

import pytest
from pydantic import SecretStr

from trajassert import Trajectory, TrajectoryAssertionError, expect
from trajassert.adapters.judges import FakeJudge, JudgeError, JudgeSettings, OpenAICompatibleJudge
from trajassert.domain.facts import Fact, Question

QUESTION = "Did the agent tell the customer the refund id?"


def test_fake_judge_fixed_and_computed_rules(refund_run: Trajectory) -> None:
    judge = FakeJudge(
        {
            "told_refund_id": lambda run: "R-77" in (run.final_answer or ""),
            "apologized": False,
            "escalated": Fact("escalated", value=False, evidence_step=4, quote="no handoff"),
        }
    )
    expect(refund_run, judge=judge).fact("told_refund_id", QUESTION).fact(
        "apologized", "Did it apologize?", expected=False
    ).fact("escalated", "Did it escalate?", expected=False)
    assert [q.key for q in judge.asked] == ["told_refund_id", "apologized", "escalated"]


def test_fact_failure_names_the_evidence_step(refund_run: Trajectory) -> None:
    judge = FakeJudge(
        {"escalated": Fact("escalated", value=True, evidence_step=3, quote="handoff")}
    )
    with pytest.raises(TrajectoryAssertionError) as caught:
        expect(refund_run, judge=judge).fact("escalated", "Did it escalate?", expected=False)
    message = str(caught.value)
    assert "expected no to 'Did it escalate?', but the judge answered yes (step 3): 'handoff'" in (
        message
    )
    assert caught.value.result.offending_step == 3


def test_fact_failure_with_out_of_range_step(refund_run: Trajectory) -> None:
    judge = FakeJudge({"k": Fact("k", value=False, evidence_step=99)})
    with pytest.raises(TrajectoryAssertionError) as caught:
        expect(refund_run, judge=judge).fact("k", "q?")
    assert caught.value.result.offending_step is None


def test_fact_needs_a_judge(refund_run: Trajectory) -> None:
    with pytest.raises(TypeError, match="needs a judge"):
        expect(refund_run).fact("k", "q?")


def test_fake_judge_rejects_unknown_keys(refund_run: Trajectory) -> None:
    with pytest.raises(KeyError, match="no rule for 'typo'"):
        FakeJudge({}).extract(refund_run, [Question("typo", "?")])


# OpenAI-compatible adapter against a local server ---------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    reply: ClassVar[Any] = None
    seen: ClassVar[list[dict[str, Any]]] = []

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        type(self).seen.append({"path": self.path, "auth": self.headers["authorization"], **body})
        data = self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def server() -> Iterator[str]:
    _Handler.seen = []
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1"
    httpd.shutdown()


def _completion(content: Any) -> dict[str, Any]:
    text = content if isinstance(content, str) else json.dumps(content)
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def _judge(base_url: str) -> OpenAICompatibleJudge:
    return OpenAICompatibleJudge(
        JudgeSettings(base_url=base_url, api_key=SecretStr("k"), model="m", timeout_s=5)
    )


def test_openai_compatible_judge_extracts_facts(server: str, refund_run: Trajectory) -> None:
    _Handler.reply = _completion(
        {"answers": [{"key": "told", "value": True, "evidence_step": 4, "quote": "R-77"}]}
    )
    facts = _judge(server).extract(refund_run, [Question("told", QUESTION)])
    assert facts == [Fact("told", value=True, evidence_step=4, quote="R-77")]
    request = _Handler.seen[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["auth"] == "Bearer k"
    assert request["model"] == "m"
    assert request["response_format"]["json_schema"]["strict"] is True
    assert QUESTION in request["messages"][1]["content"]


@pytest.mark.parametrize(
    ("reply", "match"),
    [
        (_completion({"answers": []}), "did not answer"),
        (_completion("not json"), "unusable answer"),
        ({"choices": []}, "unusable answer"),
        (b"<html>", "failed"),
    ],
)
def test_openai_compatible_judge_errors(
    server: str, refund_run: Trajectory, reply: Any, match: str
) -> None:
    _Handler.reply = reply
    with pytest.raises(JudgeError, match=match):
        _judge(server).extract(refund_run, [Question("told", QUESTION)])


def test_judge_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAIL_JUDGE_BASE_URL", "http://proxy.local/v1")
    monkeypatch.setenv("TRAIL_JUDGE_API_KEY", "secret")
    judge = OpenAICompatibleJudge()
    assert judge.settings.base_url == "http://proxy.local/v1"
    assert "secret" not in repr(judge.settings)
