"""Every loader is tested against a fixture recorded from the real SDK or tracer output.

The fixtures in tests/fixtures/ were produced by scripts/recorders/: the same scripted
support-refund run through each SDK. All of them must load to the same sequence of steps.
"""

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from trajassert import expect
from trajassert.adapters.loaders import (
    LoaderError,
    detect_format,
    load,
    load_c1,
    load_c1_lines,
    load_claude_agent_sdk,
    load_langgraph,
    load_openai_agents,
    load_otel,
    load_otel_all,
    load_pydantic_ai,
)

FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLE = Path(__file__).parent.parent / "examples" / "support_refund.trajectory.json"
RECORDED = {
    "pydantic_ai": "pydantic_ai.messages.json",
    "otel": "otel.otlp.json",
    "langgraph": "langgraph.messages.json",
    "openai_agents": "openai_agents.state.json",
    "claude_agent_sdk": "claude_agent_sdk.stream.jsonl",
}
TOOLS = ["lookup_order", "check_refund_policy", "issue_refund"]
ANSWER = "Your refund R-77 of $59.00 for order A-1042 has been issued."


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _claude_lines() -> list[dict[str, Any]]:
    text = (FIXTURES / RECORDED["claude_agent_sdk"]).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.mark.parametrize("fmt", sorted(RECORDED))
def test_recorded_fixture_loads_to_the_same_run(fmt: str) -> None:
    run = load(FIXTURES / RECORDED[fmt])
    assert [s.name for s in run.tool_calls] == TOOLS
    assert [s.type for s in run.steps] == ["llm_call", "tool_call"] * 3 + ["llm_call"]
    assert run.steps[1].arguments == {"order_id": "A-1042"}
    assert run.steps[1].result == {"status": "delivered", "total": 59.0}
    assert run.steps[3].result == "eligible"
    assert run.final_answer == ANSWER
    assert run.stop_reason == "completed"
    assert run.usage.output_tokens == 160
    assert run.usage.cached_tokens == 1024
    expect(run).called_before("check_refund_policy", "issue_refund").max_steps(7)


@pytest.mark.parametrize("fmt", sorted(RECORDED))
def test_detect_format(fmt: str) -> None:
    text = (FIXTURES / RECORDED[fmt]).read_text(encoding="utf-8")
    first = json.loads(text) if fmt != "claude_agent_sdk" else json.loads(text.splitlines()[0])
    assert detect_format(first) == fmt


def test_detect_format_c1_and_items() -> None:
    assert detect_format(json.loads(EXAMPLE.read_text(encoding="utf-8"))) == "c1"
    assert detect_format([{"role": "user", "content": "hi"}]) == "openai_agents"
    assert detect_format([[{"kind": "request", "parts": []}]]) == "pydantic_ai"
    with pytest.raises(LoaderError, match="could not tell"):
        detect_format({"what": 1})


def test_load_rejects_non_json(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("not json\n", encoding="utf-8")
    with pytest.raises(LoaderError, match="not JSON"):
        load(path)


def test_load_names_the_file_on_error(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    path.write_text('{"schema_version": "1", "steps": []}', encoding="utf-8")
    with pytest.raises(LoaderError, match=r"run\.json: c1: the document is not a valid"):
        load(path)


# C1 ------------------------------------------------------------------------------------------


def test_c1_from_path_text_and_dict() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert load_c1(EXAMPLE) == load_c1(text) == load_c1(text.encode()) == load_c1(json.loads(text))


def test_c1_lines(tmp_path: Path) -> None:
    run = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(json.dumps(run | {"run_id": f"r{i}"}) for i in range(3)) + "\n\n")
    assert [t.run_id for t in load_c1_lines(path)] == ["r0", "r1", "r2"]
    assert len(load_c1_lines(json.dumps([run, run]))) == 2
    with pytest.raises(LoaderError, match="entry 2"):
        load_c1_lines([run, {"bad": True}])
    with pytest.raises(LoaderError, match="line 1 is not valid JSON"):
        load_c1_lines("{oops\n{}")


def test_invalid_json_text() -> None:
    with pytest.raises(LoaderError, match="c1: input is not valid JSON"):
        load_c1("{")


# OpenTelemetry --------------------------------------------------------------------------------


def test_otel_durations_and_harness() -> None:
    run = load_otel(FIXTURES / RECORDED["otel"], task_id="refund", cost_usd=0.01)
    assert run.harness == "pydantic-ai"
    assert run.task_id == "refund"
    assert run.usage.cost_usd == 0.01
    assert run.duration_ms > 0
    assert all(step.duration_ms > 0 for step in run.steps)


def _otel_export() -> dict[str, Any]:
    return _json(RECORDED["otel"])


def _spans(export: dict[str, Any]) -> list[dict[str, Any]]:
    return export["resourceSpans"][0]["scopeSpans"][0]["spans"]


def test_otel_tool_error_from_span_status() -> None:
    export = _otel_export()
    tool = next(s for s in _spans(export) if s["name"] == "execute_tool issue_refund")
    tool["status"] = {"code": "STATUS_CODE_ERROR", "message": "refund service down"}
    run = load_otel(export)
    assert run.calls_to("issue_refund")[0].error == "refund service down"


def test_otel_root_error_and_attribute_fallbacks() -> None:
    export = _otel_export()
    spans = _spans(export)
    root = next(s for s in spans if s["name"].startswith("invoke_agent"))
    root["status"] = {"code": 2}
    for span in spans:
        span["attributes"] = [
            a
            for a in span["attributes"]
            if a["key"]
            not in {"gen_ai.operation.name", "gen_ai.request.model", "gen_ai.response.model"}
        ]
    spans.append(
        {
            "traceId": spans[0]["traceId"],
            "spanId": "x",
            "name": "execute_tool flaky",
            "startTimeUnixNano": root["endTimeUnixNano"],
            "endTimeUnixNano": root["endTimeUnixNano"],
            "attributes": [
                {"key": "error.type", "value": {"stringValue": "TimeoutError"}},
                {"key": "retries", "value": {"arrayValue": {"values": [{"intValue": "1"}]}}},
                {"key": "ok", "value": {"boolValue": False}},
                {"key": "ratio", "value": {"doubleValue": 0.5}},
                {"key": "empty", "value": {}},
            ],
        }
    )
    run = load_otel(export)
    assert run.stop_reason == "error"
    assert run.steps[0].name == "fake-support-model"
    assert run.calls_to("flaky")[0].error == "TimeoutError"


def test_otel_without_root_or_content() -> None:
    export = _otel_export()
    spans = [s for s in _spans(export) if not s["name"].startswith("invoke_agent")]
    for span in spans:
        span["attributes"] = [a for a in span["attributes"] if a["key"] != "gen_ai.output.messages"]
    _spans(export)[:] = spans
    run = load_otel(export)
    assert run.final_answer is None
    assert run.harness == "pydantic-ai"


@pytest.mark.parametrize(
    "output",
    ["not json", json.dumps({"role": "x"}), json.dumps(["not a message"])],
)
def test_otel_unreadable_output_messages(output: str) -> None:
    export = _otel_export()
    for span in _spans(export):
        for attribute in span["attributes"]:
            if attribute["key"] == "gen_ai.output.messages":
                attribute["value"] = {"stringValue": output}
    assert load_otel(export).final_answer is None


def test_otel_several_traces() -> None:
    first = _otel_export()
    second = copy.deepcopy(first)
    for span in _spans(second):
        span["traceId"] = "other"
    lines = json.dumps(first) + "\n" + json.dumps(second) + "\n"
    runs = load_otel_all(lines, task_id="t")
    assert [r.run_id for r in runs] == [_spans(first)[0]["traceId"], "other"]
    with pytest.raises(LoaderError, match="has 2 traces"):
        load_otel(lines)
    assert load_otel(lines, trace_id="other").run_id == "other"
    with pytest.raises(LoaderError, match="'missing' is not in the export"):
        load_otel(lines, trace_id="missing")


def test_otel_errors() -> None:
    with pytest.raises(LoaderError, match="no spans"):
        load_otel({"resourceSpans": []})
    with pytest.raises(LoaderError, match="not an OTLP JSON trace export"):
        load_otel({"spans": []})
    export = _otel_export()
    for span in _spans(export):
        for attribute in span["attributes"]:
            if attribute["key"] == "gen_ai.tool.call.arguments":
                attribute["value"] = {"stringValue": "{broken"}
    with pytest.raises(LoaderError, match="arguments of tool 'lookup_order' are not valid JSON"):
        load_otel(export)


# Pydantic AI ----------------------------------------------------------------------------------


def test_pydantic_ai_failed_tool_retry_and_output_tool() -> None:
    messages = _json(RECORDED["pydantic_ai"])
    returns = [p for m in messages for p in m["parts"] if p["part_kind"] == "tool-return"]
    returns[0]["outcome"] = "failed"
    returns[1].update(part_kind="retry-prompt", content=[{"msg": "reason is required"}])
    last = messages[-1]
    last["parts"] = [
        {"part_kind": "tool-call", "tool_name": "final_result", "args": '{"ok": true}'}
    ]
    last["usage"]["cost"] = 0.002
    messages.append({"kind": "request", "parts": [{"part_kind": "user-prompt", "content": "x"}]})
    run = load_pydantic_ai(json.dumps(messages), task_id="t", run_id="mine")
    assert run.run_id == "mine"
    assert run.steps[1].error is not None
    assert run.steps[1].error.startswith("failed:")
    assert run.steps[3].error == '[{"msg": "reason is required"}]'
    assert run.final_answer == '{"ok": true}'
    assert run.usage.cost_usd == pytest.approx(0.002)


def test_pydantic_ai_without_answer_is_an_error_stop() -> None:
    messages = _json(RECORDED["pydantic_ai"])[:-1]
    for message in messages:
        message.pop("timestamp", None)
        message.pop("usage", None)
        message.pop("model_name", None)
        message.pop("run_id", None)
    run = load_pydantic_ai(messages)
    assert run.stop_reason == "error"
    assert run.final_answer is None
    assert run.run_id == "pydantic-ai-run"
    assert run.model == "unknown"


def test_pydantic_ai_errors() -> None:
    with pytest.raises(LoaderError, match="expected a JSON array"):
        load_pydantic_ai({"kind": "request"})
    with pytest.raises(LoaderError, match="not a Pydantic AI message history"):
        load_pydantic_ai([{"kind": "other"}])
    with pytest.raises(LoaderError, match="are not a JSON object"):
        load_pydantic_ai(
            [
                {
                    "kind": "response",
                    "parts": [{"part_kind": "tool-call", "tool_name": "t", "args": 3}],
                }
            ]
        )


# LangGraph -----------------------------------------------------------------------------------


class _FakeMessage:
    """Stands in for a LangChain message object: anything with `model_dump()`."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def model_dump(self) -> dict[str, Any]:
        return self._data


def test_langgraph_accepts_objects_state_and_errors() -> None:
    messages = _json(RECORDED["langgraph"])
    messages[2]["data"]["status"] = "error"
    messages[2]["data"]["content"] = "order service unavailable"
    messages[-1]["data"]["content"] = [{"type": "text", "text": "Sorry, "}, "try later."]
    objects = [_FakeMessage(m["data"]) for m in messages]
    run = load_langgraph({"messages": objects}, run_id="lg")
    assert run.steps[1].error == "order service unavailable"
    assert run.final_answer == "Sorry, try later."


def test_langgraph_invalid_tool_call_and_odd_content() -> None:
    run = load_langgraph(
        [
            {"type": "ai", "content": "", "invalid_tool_calls": [{"name": "t", "args": "{x"}]},
            {"type": "ai", "content": {"weird": 1}},
        ]
    )
    assert run.steps[1].error == "invalid tool call: '{x'"
    assert run.final_answer == "{'weird': 1}"
    assert run.model == "unknown"


def test_langgraph_errors() -> None:
    with pytest.raises(LoaderError, match="expected a list of messages"):
        load_langgraph({"foo": 1})
    with pytest.raises(LoaderError, match="not a LangChain message list"):
        load_langgraph([{"content": "no type"}])


# OpenAI Agents SDK -------------------------------------------------------------------------------


def test_openai_agents_state_options() -> None:
    state = _json(RECORDED["openai_agents"])
    run = load_openai_agents(state, model="gpt-x", task_id="t", cost_usd=0.5)
    assert run.model == "gpt-x"
    assert {s.name for s in run.steps if s.type == "llm_call"} == {"gpt-x"}
    assert run.usage.cost_usd == 0.5


def test_openai_agents_state_details_shapes_and_turn_limit() -> None:
    state = _json(RECORDED["openai_agents"])
    state["context"]["usage"]["input_tokens_details"] = {"cached_tokens": 7}
    state["current_turn"], state["max_turns"] = 11, 10
    state["model_responses"] = state["model_responses"][:-1]
    run = load_openai_agents(state)
    assert run.usage.cached_tokens == 7
    assert run.stop_reason == "step_limit"
    state["context"]["usage"]["input_tokens_details"] = None
    assert load_openai_agents(state).usage.cached_tokens == 0


def test_openai_agents_input_list() -> None:
    items = [
        {"role": "user", "content": "refund A-1042"},
        {"type": "function_call", "name": "lookup_order", "call_id": "c1", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": '{"total": 59.0}'},
        {"type": "message", "role": "assistant", "content": "Done."},
    ]
    run = load_openai_agents(items)
    assert [s.type for s in run.steps] == ["llm_call", "tool_call", "llm_call"]
    assert run.steps[1].result == {"total": 59.0}
    assert run.final_answer == "Done."
    assert load_openai_agents(items[:3]).stop_reason == "error"


def test_openai_agents_errors() -> None:
    with pytest.raises(LoaderError, match="expected a RunState"):
        load_openai_agents("3")
    with pytest.raises(LoaderError, match="not an OpenAI Agents SDK run state"):
        load_openai_agents({"model_responses": "x"})


# Claude Agent SDK ------------------------------------------------------------------------------


def test_claude_keeps_mcp_prefix_on_request() -> None:
    run = load_claude_agent_sdk(_claude_lines(), strip_mcp_prefix=False)
    assert run.tool_calls[0].name == "mcp__support__lookup_order"


def test_claude_tool_error_and_stop_reasons() -> None:
    lines = _claude_lines()
    user = next(line for line in lines if line["type"] == "user")
    user["message"]["content"][0].update(is_error=True, content="permission denied")
    result = lines[-1]
    result.update(subtype="error_max_turns", is_error=False, result=None)
    run = load_claude_agent_sdk(lines)
    assert run.steps[1].error == "permission denied"
    assert run.stop_reason == "step_limit"
    assert run.final_answer == ANSWER
    result["is_error"] = True
    assert load_claude_agent_sdk(lines).stop_reason == "error"


def test_claude_without_result_line() -> None:
    lines = [line for line in _claude_lines() if line["type"] != "result"]
    run = load_claude_agent_sdk(lines)
    assert run.stop_reason == "completed"
    assert run.usage.cost_usd == 0
    assert run.usage.input_tokens == 1600
    assert load_claude_agent_sdk(lines[:4]).stop_reason == "error"


def test_claude_errors() -> None:
    with pytest.raises(LoaderError, match="not a Claude Agent SDK message stream"):
        load_claude_agent_sdk([{"no": "type"}])


# Claude Agent SDK message objects. These mirror the SDK's dataclass names and fields, so the
# object path is tested without installing the SDK and its bundled CLI.


class _Dataclasses:
    @dataclass
    class TextBlock:
        text: str

    @dataclass
    class ToolUseBlock:
        id: str
        name: str
        input: dict[str, Any]

    @dataclass
    class ToolResultBlock:
        tool_use_id: str
        content: str | list[dict[str, Any]] | None = None
        is_error: bool | None = None

    @dataclass
    class AssistantMessage:
        content: list[Any]
        model: str
        message_id: str | None = None
        usage: dict[str, Any] | None = None

    @dataclass
    class UserMessage:
        content: str | list[Any]

    @dataclass
    class SystemMessage:
        subtype: str
        data: dict[str, Any]

    @dataclass
    class ResultMessage:
        subtype: str
        duration_ms: int
        is_error: bool
        session_id: str
        total_cost_usd: float | None = None
        usage: dict[str, Any] | None = None
        result: str | None = None


def test_claude_sdk_message_objects() -> None:
    d = _Dataclasses
    stream: list[Any] = [
        d.SystemMessage(subtype="init", data={}),
        d.UserMessage(content="refund A-1042"),
        d.AssistantMessage(
            content=[d.ToolUseBlock(id="t1", name="mcp__s__lookup_order", input={"order_id": "A"})],
            model="claude-x",
            message_id="m1",
            usage={"input_tokens": 10, "output_tokens": 2},
        ),
        d.UserMessage(content=[d.ToolResultBlock(tool_use_id="t1", content='{"total": 1}')]),
        d.AssistantMessage(content=[d.TextBlock(text="Done.")], model="claude-x"),
        d.ResultMessage(
            subtype="success", duration_ms=5, is_error=False, session_id="s", total_cost_usd=0.1
        ),
        d.TextBlock,
    ]
    run = load_claude_agent_sdk(stream[:-1])
    assert [s.name for s in run.steps] == ["claude-x", "lookup_order", "claude-x"]
    assert run.steps[1].result == {"total": 1}
    assert run.final_answer == "Done."
    assert run.usage.input_tokens == 10
    assert run.usage.cost_usd == 0.1
    with pytest.raises(LoaderError):
        load_claude_agent_sdk(stream)
