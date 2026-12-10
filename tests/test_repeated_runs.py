"""`agent_run.many`: repeated runs judged by pass rate, in a real pytest session."""

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).parent.parent / "examples"
REFUND = EXAMPLES / "support_refund.trajectory.json"  # run-0001, checks policy first
SKIPS_POLICY = EXAMPLES / "support_refund_skips_policy.trajectory.json"  # run-0002, does not

SUITE = """
import trajassert
from trajassert import load


def test_four_of_five_is_enough(agent_run):
    runs = ["runs/a.json", "runs/b.json", "runs/c.json", "runs/d.json", "runs/skips.json"]
    agent_run.many(runs, min_pass_rate=0.8).called_before("check_refund_policy", "issue_refund")


def test_three_of_five_is_not(agent_run):
    agent_run.many("runs/*.json", min_pass_rate=0.8).called_before(
        "check_refund_policy", "issue_refund"
    ).called("lookup_order")


def test_mixed_sources(agent_run):
    sources = [load("runs/a.json"), trajassert.runs("runs/b.json")[0].values[0], "runs/c.json"]
    agent_run.many(sources, min_pass_rate=1.0).called("issue_refund")


def test_a_single_run_still_fails_on_its_own(agent_run):
    agent_run.many(["runs/a.json", "runs/skips.json"], min_pass_rate=0.5).called(
        "check_refund_policy"
    )
    agent_run("runs/a.json").never_called("issue_refund")
"""


@pytest.fixture
def repeated(pytester: pytest.Pytester) -> pytest.Pytester:
    runs = pytester.path / "runs"
    runs.mkdir()
    for name in ("a", "b", "c", "d"):
        shutil.copy(REFUND, runs / f"{name}.json")
    shutil.copy(SKIPS_POLICY, runs / "skips.json")
    shutil.copy(SKIPS_POLICY, runs / "skips_again.json")
    pytester.makepyfile(test_repeated=SUITE)
    return pytester


def _run(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return pytester.runpytest("-p", "no:cacheprovider", *args)


def test_outcomes_follow_the_pass_rate(repeated: pytest.Pytester) -> None:
    result = _run(repeated, "-v")
    result.stdout.fnmatch_lines(
        [
            "*test_four_of_five_is_enough PASSED*",
            "*test_three_of_five_is_not FAILED*",
            "*test_mixed_sources PASSED*",
            "*test_a_single_run_still_fails_on_its_own FAILED*",
        ]
    )


def test_the_failure_lists_the_failing_runs(repeated: pytest.Pytester) -> None:
    result = _run(repeated, "-k", "three_of_five")
    result.stdout.fnmatch_lines(
        [
            "*TrailChecksFailedError: 1 trajectory check(s) failed",
            "*pass rate 4/6 (67%) is below the required 80% over 6 repeated run(s)",
            "*failing runs:",
            "*#5 run 'run-0002', file 'runs/skips.json': 1 check(s) failed",
            "*#6 run 'run-0002', file 'runs/skips_again.json': 1 check(s) failed",
            "*called_before('check_refund_policy', 'issue_refund') failed for run 'run-0002' "
            "(task *, harness *, file 'runs/skips.json')",
        ]
    )
    assert "file 'runs/a.json'" not in result.stdout.str()


def test_a_group_does_not_excuse_a_separate_run(repeated: pytest.Pytester) -> None:
    result = _run(repeated, "-k", "single_run")
    out = result.stdout.str()
    assert "1 trajectory check(s) failed" in out
    assert "never_called('issue_refund') failed for run 'run-0001'" in out
    assert "pass rate" not in out


def test_each_run_is_in_the_score_file(repeated: pytest.Pytester) -> None:
    _run(repeated, "--trail-score", "score.json")
    score = json.loads((repeated.path / "score.json").read_text())
    tests = {test["nodeid"].split("::")[1]: test for test in score["tests"]}
    enough = tests["test_four_of_five_is_enough"]
    assert enough["outcome"] == "passed"
    assert [run["run_id"] for run in enough["runs"]] == ["run-0001"] * 4 + ["run-0002"]
    assert [run["checks"][0]["passed"] for run in enough["runs"]] == [True] * 4 + [False]
    assert len(tests["test_three_of_five_is_not"]["runs"]) == 6
    assert tests["test_three_of_five_is_not"]["outcome"] == "failed"


def test_junit_gets_the_pass_rate(repeated: pytest.Pytester) -> None:
    _run(repeated, "--junitxml", "junit.xml")
    root = ET.parse(repeated.path / "junit.xml").getroot()
    rates = {
        case.get("name"): [
            prop.get("value")
            for prop in case.iter("property")
            if prop.get("name") == "trail.pass_rate"
        ]
        for case in root.iter("testcase")
    }
    assert rates["test_four_of_five_is_enough"] == ["4/5"]
    assert rates["test_three_of_five_is_not"] == ["4/6"]


def test_redaction_masks_the_pass_rate_message(repeated: pytest.Pytester) -> None:
    result = _run(repeated, "-k", "three_of_five", "--trail-redact", "skips")
    out = result.stdout.str()
    assert "file 'runs/[redacted].json'" in out
    assert "runs/skips.json" not in out


def test_a_pattern_that_matches_nothing_errors(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_none="""
def test_none(agent_run):
    agent_run.many("runs/*.json", min_pass_rate=0.5).called("x")
"""
    )
    result = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*LoaderError: no recorded runs match 'runs/*.json'*"])


def test_an_invalid_minimum_errors(pytester: pytest.Pytester) -> None:
    shutil.copy(REFUND, pytester.path / "run.json")
    pytester.makepyfile(
        test_bad="""
def test_bad(agent_run):
    agent_run.many(["run.json"], min_pass_rate=80).called("lookup_order")
"""
    )
    result = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*min_pass_rate must be greater than 0 and at most 1, got 80*"])
