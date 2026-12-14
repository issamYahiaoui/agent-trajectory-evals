"""The pytest plugin, run in a fresh pytest session per test with `pytester`."""

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor

from trajassert.adapters import telemetry
from trajassert.domain.score import ScoreFile

EXAMPLE = Path(__file__).parent.parent / "examples" / "support_refund.trajectory.json"
OTEL = Path(__file__).parent / "fixtures" / "otel.otlp.json"

SUITE = """
import pytest
from trajassert import load_c1
from trajassert.adapters.judges import FakeJudge


@pytest.fixture
def trail_judge():
    return FakeJudge({"told_id": lambda run: "R-77" in run.final_answer})


def test_passes(agent_run):
    agent_run("run.json").called("lookup_order").fact("told_id", "Did it give the refund id?")


def test_fails_twice(agent_run):
    run = agent_run(load_c1(open("run.json").read()))
    run.never_called("issue_refund").called("lookup_order").max_steps(2)


def test_two_runs(agent_run):
    agent_run("run.json").called("issue_refund")
    agent_run("spans.json", format="otel").called("escalate")


@pytest.fixture
def broken():
    raise RuntimeError("no agent")


def test_setup_error(broken, agent_run):
    pass


def test_skipped(agent_run):
    pytest.skip("not today")


def test_raises_before_checks(agent_run):
    raise ValueError("crashed")


def test_without_agent_run():
    assert True
"""


@pytest.fixture
def suite(pytester: pytest.Pytester) -> pytest.Pytester:
    shutil.copy(EXAMPLE, pytester.path / "run.json")
    shutil.copy(OTEL, pytester.path / "spans.json")
    pytester.makepyfile(test_suite=SUITE)
    return pytester


def test_outcomes_and_failure_messages(suite: pytest.Pytester) -> None:
    result = suite.runpytest("-p", "no:cacheprovider", "--trail-commit", "abc123")
    result.assert_outcomes(passed=2, failed=3, skipped=1, errors=1)
    out = result.stdout.str()
    for expected in [
        "TrailChecksFailedError: 2 trajectory check(s) failed",
        "never_called('issue_refund') failed for run 'run-0001'",
        "> [  3] issue_refund(order_id='A-1042', amount=59.0)",
        "max_steps(2) failed",
        "score 44.4%: 4/9 checks passed across 4 run(s) in 6 test(s)",
        "test_fails_twice · run-0001 · never_called('issue_refund') [step 3]",
    ]:
        assert expected in out, expected


def test_score_file_html_and_junit(suite: pytest.Pytester) -> None:
    suite.runpytest(
        "--trail-score=out/score.json",
        "--trail-html=out/report.html",
        "--junitxml=out/junit.xml",
        "--trail-commit=abc123",
    )
    score = ScoreFile.model_validate_json((suite.path / "out/score.json").read_text())
    assert score.commit == "abc123"
    assert score.counts == (4, 9)
    by_id = {t.nodeid.split("::")[1]: t for t in score.tests}
    assert set(by_id) == {
        "test_passes",
        "test_fails_twice",
        "test_two_runs",
        "test_setup_error",
        "test_skipped",
        "test_raises_before_checks",
    }
    assert by_id["test_passes"].score == 1.0
    assert all(0 <= test.duration_s < 60 for test in score.tests)
    assert by_id["test_fails_twice"].counts == (1, 3)
    assert by_id["test_two_runs"].counts == (1, 2)
    assert by_id["test_setup_error"].outcome == "error"
    assert by_id["test_setup_error"].counts == (0, 1)
    assert by_id["test_skipped"].score is None
    assert by_id["test_raises_before_checks"].counts == (0, 1)

    html = (suite.path / "out/report.html").read_text()
    assert html.startswith("<!doctype html>")
    assert '<tr class="offending"><td>3</td>' in html
    assert "44.4%" in html
    assert "<script" not in html

    junit = ET.parse(suite.path / "out/junit.xml")
    props = {
        (case.get("name"), p.get("name")): p.get("value")
        for case in junit.iter("testcase")
        for p in case.iter("property")
    }
    assert props[("test_fails_twice", "trail.checks_passed")] == "1"
    assert props[("test_fails_twice", "trail.checks_total")] == "3"
    assert props[("test_passes", "trail.run_id")] == "run-0001"


def test_commit_from_github_env(suite: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_SHA", "fromenv")
    suite.runpytest("--trail-score=score.json")
    assert json.loads((suite.path / "score.json").read_text())["commit"] == "fromenv"


def test_commit_from_git_or_none(suite: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    monkeypatch.delenv("TRAIL_COMMIT", raising=False)
    suite.runpytest("--trail-score=score.json")
    assert json.loads((suite.path / "score.json").read_text())["commit"] is None
    monkeypatch.setenv("PATH", "")
    suite.runpytest("--trail-score=score.json")
    assert json.loads((suite.path / "score.json").read_text())["commit"] is None


def test_quiet_without_agent_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_plain():\n    assert True\n")
    result = pytester.runpytest()
    result.assert_outcomes(passed=1)
    assert "= trail =" not in result.stdout.str()


def test_otel_events(suite: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    exporter = InMemoryLogRecordExporter()
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    monkeypatch.setattr(telemetry, "otlp_logger_provider", lambda: provider)
    suite.runpytest("--trail-otel", "--trail-commit=abc123")
    records = [log.log_record for log in exporter.get_finished_logs()]
    assert len(records) == 8  # seven checks and the suite score
    assert {r.event_name for r in records} == {"gen_ai.evaluation.result"}
    first = dict(records[0].attributes or {})
    assert first["vcs.ref.head.revision"] == "abc123"
    assert first["gen_ai.evaluation.score.label"] == "pass"
    assert "gen_ai.evaluation.explanation" not in first
    assert dict(records[-1].attributes or {})["gen_ai.evaluation.score.value"] == pytest.approx(
        4 / 9
    )


def test_otel_content_is_opt_in(suite: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    exporter = InMemoryLogRecordExporter()
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    monkeypatch.setattr(telemetry, "otlp_logger_provider", lambda: provider)
    suite.runpytest("--trail-otel", "--trail-otel-content")
    failed = [
        dict(log.log_record.attributes or {})
        for log in exporter.get_finished_logs()
        if (log.log_record.attributes or {}).get("gen_ai.evaluation.score.label") == "fail"
    ]
    assert str(failed[0]["gen_ai.evaluation.explanation"]).startswith(
        "expected 'issue_refund' never"
    )
    assert failed[0]["trail.offending_step"] == 3


def test_otlp_provider_builds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")
    provider = telemetry.otlp_logger_provider()
    provider.shutdown()


def _comparable(score: ScoreFile) -> list[tuple[str, str, list[tuple[str, str, bool, int | None]]]]:
    """What must match between serial and xdist runs: tests, outcomes and every check."""
    return [
        (
            test.nodeid,
            test.outcome,
            [
                (run.run_id, c.name, c.passed, c.offending_step)
                for run in test.runs
                for c in run.checks
            ],
        )
        for test in score.tests
    ]


def test_xdist_merges_workers_into_one_score_file(suite: pytest.Pytester) -> None:
    suite.makepyfile(test_more=SUITE.replace("def test_", "def test_more_"))
    serial = suite.runpytest("-n", "0", "--trail-score=serial.json", "--trail-commit=abc123")
    serial.assert_outcomes(passed=4, failed=6, skipped=2, errors=2)
    parallel = suite.runpytest(
        "-n", "2", "--trail-score=xdist.json", "--trail-html=xdist.html", "--trail-commit=abc123"
    )
    parallel.assert_outcomes(passed=4, failed=6, skipped=2, errors=2)
    one = ScoreFile.model_validate_json((suite.path / "serial.json").read_text())
    two = ScoreFile.model_validate_json((suite.path / "xdist.json").read_text())
    assert len(two.tests) == 12
    assert _comparable(two) == _comparable(one)
    assert two.counts == one.counts == (8, 18)
    assert "score 44.4%: 8/18 checks passed across 8 run(s) in 12 test(s)" in parallel.stdout.str()
    html = (suite.path / "xdist.html").read_text()
    assert html.count('<tr class="offending"><td>3</td>') == 2
    assert html.count("<details") == 12


def test_suite_recorder_dump_and_merge_round_trip(suite: pytest.Pytester) -> None:
    from trajassert.adapters.loaders import load  # noqa: PLC0415
    from trajassert.application.recording import SuiteRecorder, TestRecorder  # noqa: PLC0415

    worker = SuiteRecorder()
    late, early = TestRecorder("t::late"), TestRecorder("t::early")
    late.open(load(suite.path / "run.json"), judge=None).never_called("issue_refund")
    worker.add(late, "failed", 0.1, order=1)
    worker.add(early, "passed", 0.2, order=0)
    controller = SuiteRecorder(commit="abc")
    controller.merge(worker.dump())
    assert [t.record.nodeid for t in controller.finished] == ["t::early", "t::late"]
    restored = controller.finished[1].chains[0]
    assert restored.results == late.chains[0].results
    assert restored.trajectory == late.chains[0].trajectory


def test_trajectories_kept_only_on_request(suite: pytest.Pytester) -> None:
    suite.runpytest("--trail-score=plain.json")
    plain = ScoreFile.model_validate_json((suite.path / "plain.json").read_text())
    assert all(run.trajectory is None for test in plain.tests for run in test.runs)

    suite.runpytest("--trail-score=kept.json", "--trail-trajectories")
    kept = ScoreFile.model_validate_json((suite.path / "kept.json").read_text())
    runs = [run for test in kept.tests for run in test.runs]
    assert runs
    assert all(run.trajectory is not None for run in runs)
    first = runs[0].trajectory
    assert first is not None
    assert [s.name for s in first.steps][1:4] == [
        "lookup_order",
        "check_refund_policy",
        "issue_refund",
    ]
    assert kept.counts == plain.counts
