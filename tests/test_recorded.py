"""`trajassert.runs`: one pytest test per recorded run, with failures naming the file."""

import json
import shutil
from pathlib import Path

import pytest

import trajassert
from trajassert import LoaderError, RecordedRun

EXAMPLES = Path(__file__).parent.parent / "examples"
REFUND = EXAMPLES / "support_refund.trajectory.json"
SKIPS_POLICY = EXAMPLES / "support_refund_skips_policy.trajectory.json"

SUITE = """
import pytest
import trajassert


@pytest.mark.parametrize("run", trajassert.runs("runs/**/*.json"))
def test_checks_policy_first(agent_run, run):
    agent_run(run).called_before("check_refund_policy", "issue_refund")
"""


@pytest.fixture
def recorded(pytester: pytest.Pytester) -> pytest.Pytester:
    runs = pytester.path / "runs"
    (runs / "nested").mkdir(parents=True)
    shutil.copy(REFUND, runs / "a_refund.json")
    shutil.copy(SKIPS_POLICY, runs / "nested" / "b_skips.json")
    pytester.makepyfile(test_runs=SUITE)
    return pytester


def test_each_run_is_a_test_named_by_its_run_id(recorded: pytest.Pytester) -> None:
    result = recorded.runpytest("-p", "no:cacheprovider", "-v", "--trail-score", "score.json")
    result.assert_outcomes(passed=1, failed=1)
    result.stdout.fnmatch_lines(
        [
            "*test_checks_policy_first[[]run-0001[]] PASSED*",
            "*test_checks_policy_first[[]run-0002[]] FAILED*",
        ]
    )
    score = json.loads((recorded.path / "score.json").read_text())
    assert [test["nodeid"] for test in score["tests"]] == [
        "test_runs.py::test_checks_policy_first[run-0001]",
        "test_runs.py::test_checks_policy_first[run-0002]",
    ]
    assert [test["runs"][0]["run_id"] for test in score["tests"]] == ["run-0001", "run-0002"]


def test_a_failure_names_the_file(recorded: pytest.Pytester) -> None:
    result = recorded.runpytest("-p", "no:cacheprovider")
    result.stdout.fnmatch_lines(
        [
            "*called_before('check_refund_policy', 'issue_refund') failed for run 'run-0002' "
            "(task *, harness *, file 'runs/nested/b_skips.json')"
        ]
    )
    assert "a_refund.json" not in result.stdout.str()


def test_a_broken_file_fails_its_own_test_only(recorded: pytest.Pytester) -> None:
    (recorded.path / "runs" / "c_broken.json").write_text("{not json", encoding="utf-8")
    result = recorded.runpytest("-p", "no:cacheprovider", "-v")
    result.assert_outcomes(passed=1, failed=2)
    result.stdout.fnmatch_lines(
        [
            "*test_checks_policy_first[[]c_broken[]] FAILED*",
            "*LoaderError: runs/c_broken.json: not JSON or JSON Lines*",
        ]
    )


def test_files_sharing_a_run_id_get_distinct_test_ids(tmp_path: Path) -> None:
    shutil.copy(REFUND, tmp_path / "one.json")
    shutil.copy(REFUND, tmp_path / "two.json")
    shutil.copy(SKIPS_POLICY, tmp_path / "three.json")
    params = trajassert.runs(tmp_path / "*.json")
    assert [param.id for param in params] == [
        f"run-0001@{(tmp_path / 'one.json').as_posix()}",
        "run-0002",
        f"run-0001@{(tmp_path / 'two.json').as_posix()}",
    ]


def test_params_carry_the_loaded_run(tmp_path: Path) -> None:
    shutil.copy(REFUND, tmp_path / "run.json")
    (param,) = trajassert.runs(tmp_path / "*.json", format="c1")
    (run,) = param.values
    assert isinstance(run, RecordedRun)
    assert run.path == tmp_path / "run.json"
    assert run.format == "c1"
    assert run.load().run_id == "run-0001"
    assert str(run) == str(tmp_path / "run.json")


def test_no_match_raises_naming_the_pattern(tmp_path: Path) -> None:
    with pytest.raises(LoaderError, match=r"no recorded runs match .*nothing-here"):
        trajassert.runs(tmp_path / "nothing-here" / "*.json")


def test_directories_are_not_runs(tmp_path: Path) -> None:
    (tmp_path / "folder.json").mkdir()
    shutil.copy(REFUND, tmp_path / "run.json")
    assert [param.id for param in trajassert.runs(tmp_path / "*.json")] == ["run-0001"]


def test_agent_run_names_a_path_it_loaded(pytester: pytest.Pytester) -> None:
    shutil.copy(SKIPS_POLICY, pytester.path / "run.json")
    pytester.makepyfile(
        test_path="""
def test_path(agent_run):
    agent_run("run.json").called_before("check_refund_policy", "issue_refund")
"""
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.stdout.fnmatch_lines(["*failed for run 'run-0002' (task *, harness *, file 'run.json')"])
