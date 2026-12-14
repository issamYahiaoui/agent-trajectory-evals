"""Redaction: the Redactor itself, and `--trail-redact` on every output of the plugin."""

import shutil
from pathlib import Path

import pytest
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor

from trajassert.adapters import telemetry
from trajassert.adapters.loaders import load
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.redaction import MASK, InvalidRedactionPatternError, Redactor
from trajassert.domain.score import ScoreFile

EXAMPLE = Path(__file__).parent.parent / "examples" / "support_refund.trajectory.json"
SECRET = r"A-\d+"

SUITE = """
def test_leaky(agent_run):
    run = agent_run("run.json")
    run.tool_args("lookup_order", where={"order_id": "B-1"})
    run.final_answer(contains="R-99")
    run.called("issue_refund")
"""


def test_masks_strings_inside_values_and_keeps_the_rest() -> None:
    redactor = Redactor.compile([SECRET, "secret"])
    value = {"order_id": "A-1042", "nested": ["x A-7 y", 3, None, {"k": "secret!"}], "n": 1.5}
    assert redactor.value(value) == {
        "order_id": MASK,
        "nested": [f"x {MASK} y", 3, None, {"k": f"{MASK}!"}],
        "n": 1.5,
    }


def test_masks_a_trajectory_but_not_its_identifiers() -> None:
    run = load(EXAMPLE)
    masked = Redactor.compile([SECRET, "R-77"]).trajectory(run)
    assert masked.steps[1].arguments == {"order_id": MASK}
    assert masked.steps[3].result == {"refund_id": MASK}
    assert masked.final_answer == f"Your refund {MASK} of $59.00 for order {MASK} has been issued."
    assert (masked.run_id, masked.task_id, masked.steps[3].name) == (
        run.run_id,
        run.task_id,
        run.steps[3].name,
    )
    assert masked.steps[3].arguments["amount"] == 59.0


def test_masks_step_errors_and_check_results() -> None:
    run = load(EXAMPLE)
    step = run.steps[1].model_copy(update={"error": "order A-1042 locked"})
    assert Redactor.compile([SECRET]).step(step).error == f"order {MASK} locked"
    chain = TrajectoryAssertions(run, soft=True)
    chain.tool_args("lookup_order", where={"order_id": "A-9"})
    masked = Redactor.compile([SECRET]).result(chain.results[0])
    assert "A-" not in masked.message
    assert "A-" not in masked.name


def test_no_patterns_changes_nothing() -> None:
    run = load(EXAMPLE)
    redactor = Redactor.compile([])
    assert not redactor
    assert redactor.trajectory(run) is run
    chain = TrajectoryAssertions(run, soft=True).called("lookup_order")
    assert redactor.result(chain.results[0]) is chain.results[0]


def test_invalid_pattern_is_a_readable_error() -> None:
    with pytest.raises(InvalidRedactionPatternError, match=r"invalid redaction pattern '\('"):
        Redactor.compile(["("])


@pytest.fixture
def leaky(pytester: pytest.Pytester) -> pytest.Pytester:
    shutil.copy(EXAMPLE, pytester.path / "run.json")
    pytester.makepyfile(test_leaky=SUITE)
    return pytester


def test_unredacted_outputs_quote_the_value(leaky: pytest.Pytester) -> None:
    """The control case: without --trail-redact the order id is everywhere."""
    result = leaky.runpytest("--trail-score=score.json", "--trail-html=report.html")
    result.assert_outcomes(failed=1)
    assert "A-1042" in result.stdout.str()
    assert "A-1042" in (leaky.path / "score.json").read_text()
    assert "A-1042" in (leaky.path / "report.html").read_text()


def test_failure_message_is_redacted(leaky: pytest.Pytester) -> None:
    result = leaky.runpytest(f"--trail-redact={SECRET}", "--trail-redact=R-77")
    result.assert_outcomes(failed=1)
    out = result.stdout.str()
    assert "2 trajectory check(s) failed" in out
    assert f"order_id={MASK!r}" in out
    assert "A-1042" not in out
    assert "R-77" not in out


def test_score_file_is_redacted(leaky: pytest.Pytester) -> None:
    leaky.runpytest(f"--trail-redact={SECRET}", "--trail-score=score.json")
    text = (leaky.path / "score.json").read_text()
    assert "A-1042" not in text
    score = ScoreFile.model_validate_json(text)
    assert score.counts == (1, 3)
    assert MASK in score.tests[0].runs[0].checks[0].message


def test_html_report_is_redacted(leaky: pytest.Pytester) -> None:
    leaky.runpytest(f"--trail-redact={SECRET}", "--trail-redact=R-77", "--trail-html=report.html")
    html = (leaky.path / "report.html").read_text()
    assert "A-1042" not in html
    assert "R-77" not in html
    assert MASK in html
    assert "issue_refund" in html


def test_event_explanations_are_redacted(
    leaky: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    exporter = InMemoryLogRecordExporter()
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    monkeypatch.setattr(telemetry, "otlp_logger_provider", lambda: provider)
    leaky.runpytest(f"--trail-redact={SECRET}", "--trail-otel", "--trail-otel-content")
    explanations = [
        str((log.log_record.attributes or {}).get("gen_ai.evaluation.explanation"))
        for log in exporter.get_finished_logs()
        if "gen_ai.evaluation.explanation" in (log.log_record.attributes or {})
    ]
    assert len(explanations) == 3
    assert not any("A-1042" in text for text in explanations)
    assert any(MASK in text for text in explanations)


def test_redaction_holds_under_xdist(leaky: pytest.Pytester) -> None:
    leaky.runpytest("-n", "2", f"--trail-redact={SECRET}", "--trail-score=score.json")
    assert "A-1042" not in (leaky.path / "score.json").read_text()


def test_invalid_pattern_is_a_usage_error(leaky: pytest.Pytester) -> None:
    result = leaky.runpytest("--trail-redact=(")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "--trail-redact: invalid redaction pattern '('" in result.stderr.str()


def test_kept_trajectories_are_redacted(leaky: pytest.Pytester) -> None:
    leaky.runpytest(f"--trail-redact={SECRET}", "--trail-score=score.json", "--trail-trajectories")
    text = (leaky.path / "score.json").read_text()
    assert "A-1042" not in text
    trajectory = ScoreFile.model_validate_json(text).tests[0].runs[0].trajectory
    assert trajectory is not None
    assert trajectory.steps[1].arguments["order_id"] == MASK
