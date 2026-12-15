"""The engine behind the browser playground: parsing assertion lines and reporting checks."""

import json
from pathlib import Path

import pytest

from trajassert.adapters.loaders import detect_text_format, load_text
from trajassert.playground import (
    MAX_ASSERTIONS_CHARS,
    MAX_CHECKS,
    MAX_TRAJECTORY_CHARS,
    PlaygroundError,
    evaluate,
    parse_assertions,
    run_json,
)

ROOT = Path(__file__).parent.parent
REFUND = (ROOT / "examples" / "support_refund.trajectory.json").read_text(encoding="utf-8")
SKIPS_POLICY = (ROOT / "examples" / "support_refund_skips_policy.trajectory.json").read_text(
    encoding="utf-8"
)
OTEL = (Path(__file__).parent / "fixtures" / "otel.otlp.json").read_text(encoding="utf-8")


def test_parses_one_call_per_line_with_literal_arguments() -> None:
    calls = parse_assertions(
        'called("lookup_order", times=1)\n'
        "# a comment\n"
        '.tool_args("issue_refund", where={"amount": 59.0})\n'
    )
    assert [(c.line, c.name, c.args, c.kwargs) for c in calls] == [
        (1, "called", ("lookup_order",), {"times": 1}),
        (3, "tool_args", ("issue_refund",), {"where": {"amount": 59.0}}),
    ]


def test_parses_a_chain_on_one_line_keeping_its_line_number() -> None:
    calls = parse_assertions('max_steps(8)\n\ncalled("a").never_called("b")')
    assert [(c.line, c.name) for c in calls] == [
        (1, "max_steps"),
        (3, "called"),
        (3, "never_called"),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "no assertions"),
        ("# only a comment", "no assertions"),
        ('called("a")\ncalld("b")', "line 2: unknown assertion 'calld'"),
        ('called("a")\nfact("k", "q")', "line 2: unknown assertion 'fact'"),
        ("called(tool)", "line 1: arguments must be literals"),
        ('tool_args("a", where=lambda a: True)', "line 1: arguments must be literals"),
        ('called("a"', r"line 1: '\(' was never closed"),
        ('called("a")\n__import__("os")', "line 2: unknown assertion"),
        ('called("a")[0]', "line 1: write each assertion as a call"),
    ],
)
def test_rejects_bad_assertions_with_the_line(text: str, message: str) -> None:
    with pytest.raises(PlaygroundError, match=message):
        parse_assertions(text)


def test_caps_assertion_size_and_count() -> None:
    with pytest.raises(PlaygroundError, match="longer than"):
        parse_assertions("#" * (MAX_ASSERTIONS_CHARS + 1))
    with pytest.raises(PlaygroundError, match=f"at most {MAX_CHECKS}"):
        parse_assertions('called("a")\n' * (MAX_CHECKS + 1))


def test_passing_example_reports_every_check() -> None:
    result = evaluate(REFUND, 'called("lookup_order")\ncost_under(0.01)')
    assert result.error is None
    assert result.run is not None
    assert result.run.format == "c1"
    assert [step.name for step in result.run.steps][:2] == ["example-model", "lookup_order"]
    assert [(c.passed, c.line) for c in result.checks] == [(True, 1), (True, 2)]
    assert result.checks[1].explanation == result.checks[1].message


def test_failure_names_and_marks_the_offending_step() -> None:
    result = evaluate(SKIPS_POLICY, 'called_before("check_refund_policy", "issue_refund")')
    (check,) = result.checks
    assert not check.passed
    assert check.offending_step == 2
    assert check.related_steps == [3]
    assert "> [  2] issue_refund" in check.explanation
    assert "failed for run 'run-0002'" in check.explanation


def test_all_checks_run_after_a_failure() -> None:
    result = evaluate(REFUND, 'never_called("issue_refund")\ncalled("lookup_order")')
    assert [c.passed for c in result.checks] == [False, True]


def test_loads_other_formats() -> None:
    result = evaluate(OTEL, 'called("lookup_order", times=1)')
    assert result.run is not None
    assert result.run.format == "otel"
    assert result.checks[0].passed


@pytest.mark.parametrize(
    ("trajectory", "message"),
    [
        ("", "Run: the run is empty"),
        ("{", "Run: not JSON"),
        ('{"hello": 1}', "Run: could not tell the format"),
        ('{"schema_version": "1", "steps": []}', "Run: c1: the document is not a valid"),
        ("x" * (MAX_TRAJECTORY_CHARS + 1), "Run: the run is longer than"),
    ],
)
def test_bad_runs_come_back_as_errors(trajectory: str, message: str) -> None:
    result = evaluate(trajectory, 'called("a")')
    assert result.error is not None
    assert result.error.startswith(message)
    assert result.run is None


def test_bad_assertions_keep_the_run() -> None:
    result = evaluate(REFUND, 'called("a", 1, 2, 3)')
    assert result.error is not None
    assert result.error.startswith("Assertions: line 1: called():")
    assert result.run is not None
    assert result.checks == []


def test_run_json_is_what_the_page_reads() -> None:
    page = json.loads(run_json(REFUND, 'never_called("issue_refund")'))
    assert page["error"] is None
    assert page["checks"][0]["offending_step"] == 3
    assert page["run"]["steps"][3]["arguments"] == {"order_id": "A-1042", "amount": 59.0}


def test_load_text_detects_the_format() -> None:
    assert detect_text_format(OTEL) == "otel"
    assert load_text(REFUND).run_id == "run-0001"
    assert load_text(OTEL, format="otel").final_answer is not None


def test_called_in_order_runs_in_the_playground() -> None:
    flow = 'called_in_order(["lookup_order", "check_refund_policy", "issue_refund"])'
    assert evaluate(REFUND, flow).checks[0].passed
    (check,) = evaluate(SKIPS_POLICY, flow).checks
    assert not check.passed
    assert check.offending_step == 2
    assert "> [  2] issue_refund" in check.explanation


def test_an_empty_order_is_a_readable_error() -> None:
    result = evaluate(REFUND, "called_in_order([])")
    assert result.error is not None
    assert result.error.startswith("Assertions: line 1: called_in_order(): expected a list")


def test_token_and_latency_budgets_run_in_the_playground() -> None:
    result = evaluate(REFUND, "tokens_under(input=5000, output=500)\nstep_duration_under(50)")
    budget, latency = result.checks
    assert budget.passed
    assert not latency.passed
    assert latency.line == 2
    assert latency.offending_step == latency.related_steps[0]


def test_a_budget_without_a_limit_is_a_readable_error() -> None:
    result = evaluate(REFUND, "tokens_under()")
    assert result.error == (
        "Assertions: line 1: tokens_under(): set a token limit: input=..., output=... or both"
    )
