"""Score files, their comparison, and the pull-request comment."""

from datetime import UTC, datetime

import pytest

from trajassert.adapters.report.markdown import MARKER, render_markdown
from trajassert.domain.score import (
    CheckRecord,
    Outcome,
    RunRecord,
    ScoreFile,
    TestRecord,
    diff_scores,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _test(nodeid: str, *passed: bool, outcome: Outcome = "passed") -> TestRecord:
    checks = [CheckRecord(name=f"c{i}", passed=p, message="m") for i, p in enumerate(passed)]
    run = RunRecord(
        run_id="r", task_id="t", harness="h", model="m", steps=1, cost_usd=0, checks=checks
    )
    return TestRecord(nodeid=nodeid, outcome=outcome, duration_s=0.1, runs=[run])


def _file(*tests: TestRecord, commit: str = "c") -> ScoreFile:
    return ScoreFile(commit=commit, created_at=NOW, tests=list(tests))


def test_scores() -> None:
    score = _file(_test("a", True, True), _test("b", True, False, outcome="failed"))
    assert score.counts == (3, 4)
    assert score.score == 0.75
    assert _file().score == 1.0
    assert _test("x", outcome="skipped").model_copy(update={"runs": []}).score is None


def test_diff_finds_regressions_new_and_removed_tests() -> None:
    base = _file(_test("a", True, True), _test("gone", True), commit="base")
    head = _file(_test("a", True, False), _test("new", True), commit="head")
    diff = diff_scores(base, head, threshold=0.1)
    assert [d.nodeid for d in diff.changed] == ["a", "gone", "new"]
    a = diff.changed[0]
    assert (a.base, a.head, a.newly_failed) == (1.0, 0.5, ("r: c1",))
    assert a.change == -0.5
    assert diff.change == pytest.approx(2 / 3 - 1)
    assert diff.failed


def test_diff_within_threshold_and_unchanged() -> None:
    base = _file(*(_test(str(i), True) for i in range(50)))
    head = _file(*(_test(str(i), i != 0) for i in range(50)))
    assert not diff_scores(base, head, threshold=0.02).failed
    assert diff_scores(base, head, threshold=0.0).failed
    same = diff_scores(base, base)
    assert same.changed == ()
    assert not same.failed


def test_markdown_comment() -> None:
    base = _file(_test("a", True, True), _test("gone", True), _test("same", True), commit="b" * 40)
    head = _file(_test("a", True, False), _test("new", True), _test("same", True), commit="h" * 40)
    body = render_markdown(diff_scores(base, head, threshold=0.05))
    assert body.startswith(MARKER)
    assert "**75.0%** (3/4 checks), base 100.0%: **-25.0 pts**." in body
    assert "❌ Score dropped by more than the allowed 5.0%." in body
    assert "| 🔻 `a` | 100.0% | 50.0% | `r: c1` |" in body
    assert "| 🗑️ `gone` | 100.0% | — |  |" in body
    assert "| 🆕 `new` | — | 100.0% |  |" in body
    assert "`bbbbbbbbbbbb` → head `hhhhhhhhhhhh`" in body


def test_markdown_variants() -> None:
    up = render_markdown(
        diff_scores(_file(_test("a", False)), _file(_test("a", True)), threshold=0.01)
    )
    assert "🔺" in up
    assert "✅ Within the allowed drop." in up
    flat = render_markdown(diff_scores(_file(_test("a", True)), _file(_test("a", True))))
    assert "No test changed score." in flat
    assert "✅ No drop." in flat
    moved = render_markdown(
        diff_scores(
            _file(*(_test(str(i), True) for i in range(35)), commit=""),
            _file(*(_test(str(i), False) for i in range(35))),
        )
    )
    assert "…and 5 more." in moved
    assert "base `unknown`" in moved
    reordered = diff_scores(
        _file(_test("a", True, False)), _file(_test("a", False, True)), threshold=1
    )
    assert "| = `a` | 50.0% | 50.0% | `r: c0` |" in render_markdown(reordered)


def test_a_run_without_kept_steps_has_no_trajectory_key() -> None:
    run = RunRecord(run_id="r", task_id="t", harness="h", model="m", steps=0, cost_usd=0)
    assert "trajectory" not in run.model_dump_json()
