"""Pass rate over repeated runs: the domain rule and the fluent group."""

from pathlib import Path

import pytest

from trajassert import RepeatedRuns, Trajectory, TrajectoryAssertions, load
from trajassert.adapters.judges import FakeJudge
from trajassert.domain.pass_rate import InvalidPassRateError, pass_rate

EXAMPLES = Path(__file__).parent.parent / "examples"
REFUND = load(EXAMPLES / "support_refund.trajectory.json")
SKIPS_POLICY = load(EXAMPLES / "support_refund_skips_policy.trajectory.json")


def test_four_of_five_meets_eighty_percent() -> None:
    rate = pass_rate([True, True, False, True, True], 0.8)
    assert (rate.passed, rate.total, rate.failing) == (4, 5, (2,))
    assert rate.met
    assert rate.describe() == "pass rate 4/5 (80%) meets the required 80%"


def test_three_of_five_is_below_eighty_percent() -> None:
    rate = pass_rate([True, False, True, False, True], 0.8)
    assert not rate.met
    assert rate.failing == (1, 3)
    assert rate.describe() == "pass rate 3/5 (60%) is below the required 80%"


def test_a_minimum_of_one_needs_every_run() -> None:
    assert pass_rate([True, True], 1).met
    assert not pass_rate([True, False], 1).met


def test_no_runs_never_meets_the_minimum() -> None:
    assert not pass_rate([], 0.5).met


@pytest.mark.parametrize("minimum", [0, -0.1, 1.01])
def test_the_minimum_is_a_fraction(minimum: float) -> None:
    with pytest.raises(InvalidPassRateError, match="min_pass_rate must be greater than 0"):
        pass_rate([True], minimum)


def _group(*runs: Trajectory, minimum: float = 0.5) -> RepeatedRuns:
    chains = [TrajectoryAssertions(run, soft=True) for run in runs]
    return RepeatedRuns(chains, min_pass_rate=minimum)


def test_each_check_applies_to_every_run() -> None:
    group = _group(REFUND, SKIPS_POLICY, REFUND)
    group.called("lookup_order").called_before("check_refund_policy", "issue_refund")
    assert [len(chain.results) for chain in group.chains] == [2, 2, 2]
    rate = group.pass_rate
    assert (rate.passed, rate.total, rate.failing) == (2, 3, (1,))
    assert rate.met


def test_every_fluent_check_is_available() -> None:
    group = _group(REFUND, minimum=1)
    (
        group.called("lookup_order")
        .never_called("delete_account")
        .called_before("lookup_order", "issue_refund")
        .called_in_order(["lookup_order", "issue_refund"])
        .max_steps(50)
        .tool_args("lookup_order", where={"order_id": "A-1042"})
        .final_answer(contains=[])
        .cost_under(10)
        .tokens_under(input=10_000, output=10_000)
        .step_duration_under(60_000, tool="lookup_order")
    )
    assert len(group.chains[0].results) == 10
    assert group.pass_rate.met


def test_a_group_needs_at_least_one_run() -> None:
    with pytest.raises(ValueError, match="at least one run"):
        RepeatedRuns([], min_pass_rate=0.5)


def test_a_fact_is_asked_about_every_run() -> None:
    judge = FakeJudge({"refunded": lambda run: any(s.name == "issue_refund" for s in run.steps)})
    chains = [TrajectoryAssertions(run, judge=judge, soft=True) for run in (REFUND, REFUND)]
    group = RepeatedRuns(chains, min_pass_rate=1).fact("refunded", "Did it refund?")
    assert [chain.results[0].passed for chain in group.chains] == [True, True]
