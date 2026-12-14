"""The side-by-side comparison page and `trajassert report`.

The snapshot pins the whole page for a regression the sample agent can make: the refund is
issued before the policy check. Regenerate it after an intended change with
`TRAIL_UPDATE_SNAPSHOTS=1 make test`, then read the diff.
"""

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trajassert.adapters.loaders import load
from trajassert.adapters.report.compare import render_comparison
from trajassert.application.recording import SuiteRecorder, TestRecorder
from trajassert.cli import main
from trajassert.domain.redaction import MASK, Redactor
from trajassert.domain.score import ScoreFile, diff_scores

EXAMPLES = Path(__file__).parent.parent / "examples"
SNAPSHOT = Path(__file__).parent / "snapshots" / "compare.html"
FLOW = ["lookup_order", "check_refund_policy", "issue_refund"]


def _score(
    example: str, commit: str, *, keep: bool = True, redactor: Redactor | None = None
) -> ScoreFile:
    suite = SuiteRecorder(commit=commit, keep_trajectories=keep, redactor=redactor or Redactor())
    for nodeid in ("test_agent.py::test_refund_flow", "test_agent.py::test_no_deletes"):
        recorder = TestRecorder(nodeid)
        chain = recorder.open(load(EXAMPLES / example), judge=None)
        if nodeid.endswith("flow"):
            chain.called_in_order(FLOW).called("lookup_order")
        else:
            chain.never_called("delete_account")
        outcome = "failed" if chain.failures else "passed"
        suite.add(recorder, outcome, 0.01)
    return suite.score_file(now=datetime(2026, 12, 14, 6, 0, tzinfo=UTC))


@pytest.fixture
def base() -> ScoreFile:
    return _score("support_refund.trajectory.json", "1111111111111111")


@pytest.fixture
def head() -> ScoreFile:
    return _score("support_refund_skips_policy.trajectory.json", "2222222222222222")


def test_snapshot(base: ScoreFile, head: ScoreFile) -> None:
    html = render_comparison(diff_scores(base, head))
    if os.environ.get("TRAIL_UPDATE_SNAPSHOTS"):
        SNAPSHOT.write_text(html, encoding="utf-8")
    assert html == SNAPSHOT.read_text(encoding="utf-8")


def test_changed_test_is_aligned_by_step(base: ScoreFile, head: ScoreFile) -> None:
    html = render_comparison(diff_scores(base, head))
    assert html.startswith("<!doctype html>")
    assert "<script" not in html
    assert "test_refund_flow" in html
    assert "test_no_deletes" not in html  # unchanged, so not shown
    # Only the policy check moved: one removed and one added row, the other four line up.
    assert html.count('<tr class="same">') == 4
    assert html.count('<tr class="added">') == 1
    assert html.count('<tr class="removed">') == 1
    # The head step that breaks the order is highlighted on the head side only.
    assert '<td class="split offending"><code class="step-name">issue_refund' in html
    assert '<span class="state fail">worse</span>' in html


def test_every_test_on_request(base: ScoreFile, head: ScoreFile) -> None:
    html = render_comparison(diff_scores(base, head), every_test=True)
    assert "test_no_deletes" in html
    assert '<span class="state ok">same</span>' in html


def test_without_kept_steps_the_page_says_how_to_get_them() -> None:
    base = _score("support_refund.trajectory.json", "1", keep=False)
    head = _score("support_refund_skips_policy.trajectory.json", "2", keep=False)
    html = render_comparison(diff_scores(base, head))
    assert "--trail-trajectories" in html
    assert "<tbody>" not in html


def test_no_change(base: ScoreFile) -> None:
    html = render_comparison(diff_scores(base, base))
    assert "No test changed between the two score files." in html


def test_kept_steps_are_redacted() -> None:
    score = _score("support_refund.trajectory.json", "1", redactor=Redactor.compile([r"A-\d+"]))
    trajectory = score.tests[0].runs[0].trajectory
    assert trajectory is not None
    assert trajectory.steps[1].arguments["order_id"] == MASK
    assert "A-1042" not in score.model_dump_json()


def test_cli_report(
    tmp_path: Path, base: ScoreFile, head: ScoreFile, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "base.json").write_text(base.model_dump_json(), encoding="utf-8")
    (tmp_path / "head.json").write_text(head.model_dump_json(), encoding="utf-8")
    out = tmp_path / "out" / "compare.html"
    args = ["report", str(tmp_path / "base.json"), str(tmp_path / "head.json"), "-o", str(out)]
    assert main(args) == 0
    assert "comparison of 1 changed test(s) written to" in capsys.readouterr().out
    assert 'class="added"' in out.read_text(encoding="utf-8")
    assert main([*args, "--all"]) == 0
    assert "test_no_deletes" in out.read_text(encoding="utf-8")
    assert (
        main(
            ["report", str(tmp_path / "missing.json"), str(tmp_path / "head.json"), "-o", str(out)]
        )
        == 2
    )
