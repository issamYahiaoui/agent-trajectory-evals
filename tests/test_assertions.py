"""Every assertion has a passing case and a failing case whose message names the step."""

from collections.abc import Mapping
from typing import Any

import pytest

from trajassert import Trajectory, TrajectoryAssertionError, expect


def _failure(run: Any) -> TrajectoryAssertionError:
    with pytest.raises(TrajectoryAssertionError) as caught:
        run()
    return caught.value


def _marked_line(message: str) -> str:
    """The step listing line marked as offending with '>'."""
    marked = [line for line in message.splitlines() if line.lstrip().startswith("> [")]
    assert len(marked) == 1, message
    return marked[0]


# called -------------------------------------------------------------------------------------


def test_called_passes(refund_run: Trajectory) -> None:
    expect(refund_run).called("lookup_order").called("issue_refund", times=1)


def test_called_fails_and_lists_what_was_called(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called("escalate_to_human"))
    message = str(error)
    assert "called('escalate_to_human') failed for run 'run-0001'" in message
    assert "it never was" in message
    assert "'issue_refund'" in message
    assert "'lookup_order'" in message


def test_called_times_fails_naming_the_extra_call(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called("issue_refund", times=0))
    assert error.result.offending_step == 3
    assert "exactly 0 time(s), but it was called 1 time(s) (at step(s) 3)" in str(error)
    assert "issue_refund(order_id='A-1042'" in _marked_line(str(error))


def test_called_times_too_few_lists_steps(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called("lookup_order", times=2))
    assert "called 1 time(s) (at step(s) 1)" in str(error)


def test_called_at_least_fails_with_steps(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called("lookup_order", at_least=2))
    assert "at least 2 time(s), but it was called 1 time(s) (at step(s) 1)" in str(error)
    assert error.result.related_steps == (1,)


def test_called_times_fails_when_never_called(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called("escalate_to_human", times=1))
    assert "exactly 1 time(s), but it was called 0 time(s)" in str(error)
    assert error.result.offending_step is None


# never_called -------------------------------------------------------------------------------


def test_never_called_passes(refund_run: Trajectory) -> None:
    expect(refund_run).never_called("delete_account")


def test_never_called_fails_naming_the_step(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).never_called("issue_refund"))
    assert "it was called at step 3" in str(error)
    assert error.result.offending_step == 3
    assert "[  3] issue_refund(" in _marked_line(str(error))


def test_never_called_counts_repeats(refund_run: Trajectory) -> None:
    repeated = _with_extra_call(refund_run, "issue_refund", {"order_id": "A-1042"})
    error = _failure(lambda: expect(repeated).never_called("issue_refund"))
    assert "at step 3 (and 1 more time(s))" in str(error)


# called_before ------------------------------------------------------------------------------


def test_called_before_passes(refund_run: Trajectory) -> None:
    expect(refund_run).called_before("check_refund_policy", "issue_refund")


def test_called_before_fails_naming_the_early_step(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called_before("issue_refund", "lookup_order"))
    assert "'lookup_order' was called at step 1 and 'issue_refund' only at step 3" in str(error)
    assert error.result.offending_step == 1
    assert "lookup_order(" in _marked_line(str(error))


def test_called_before_fails_when_first_is_missing(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called_before("verify_identity", "issue_refund"))
    assert "before 'issue_refund' at step 3, but 'verify_identity' was never called" in str(error)
    assert error.result.offending_step == 3


def test_called_before_fails_when_then_is_missing(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called_before("lookup_order", "send_email"))
    assert "expected 'send_email' to be called after 'lookup_order', but it never was" in str(error)


def test_called_before_catches_a_later_repeat_without_a_prior_first(
    refund_run: Trajectory,
) -> None:
    # 'issue_refund' at step 3, then 'lookup_order' again at 5: still fine, since lookup
    # came first at step 1. The reverse order must fail on the first offending call.
    repeated = _with_extra_call(refund_run, "lookup_order", {"order_id": "B-1"})
    expect(repeated).called_before("lookup_order", "issue_refund")
    error = _failure(lambda: expect(repeated).called_before("issue_refund", "lookup_order"))
    assert error.result.offending_step == 1


# called_in_order ----------------------------------------------------------------------------

REFUND_FLOW = ["lookup_order", "check_refund_policy", "issue_refund"]


def test_called_in_order_passes_on_the_full_flow(refund_run: Trajectory) -> None:
    chain = expect(refund_run).called_in_order(REFUND_FLOW)
    assert chain.results[-1].message == (
        "called in order: 'lookup_order' (step 1), 'check_refund_policy' (step 2), "
        "'issue_refund' (step 3)"
    )


def test_called_in_order_passes_on_a_subsequence_with_calls_in_between(
    refund_run: Trajectory,
) -> None:
    longer = _with_extra_call(refund_run, "send_email", {"to": "customer"})
    longer = _with_extra_call(longer, "lookup_order", {"order_id": "B-1"})
    expect(longer).called_in_order(["lookup_order", "issue_refund", "send_email"])
    expect(longer).called_in_order(["lookup_order", "lookup_order"])


def test_called_in_order_fails_naming_the_step_that_breaks_the_order(
    refund_run: Trajectory,
) -> None:
    swapped = _with_steps(refund_run, ["lookup_order", "issue_refund", "check_refund_policy"])
    error = _failure(lambda: expect(swapped).called_in_order(REFUND_FLOW))
    message = str(error)
    assert (
        "called_in_order(['lookup_order', 'check_refund_policy', 'issue_refund']) failed" in message
    )
    assert (
        "expected 'issue_refund' to be called after 'check_refund_policy' at step 3, "
        "but 'issue_refund' was only called before it, at step 2" in message
    )
    assert error.result.offending_step == 2
    assert error.result.related_steps == (1, 3)
    assert "issue_refund(" in _marked_line(message)


def test_called_in_order_marks_the_first_call_made_too_early(refund_run: Trajectory) -> None:
    # c is called at 1 (before a) and at 3 (after a, before b): step 3 is where the order broke.
    run = _with_steps(refund_run, ["c", "a", "c", "b"])
    error = _failure(lambda: expect(run).called_in_order(["a", "b", "c"]))
    assert error.result.offending_step == 3
    assert "was only called before it, at step 1, step 3" in str(error)


def test_called_in_order_fails_when_the_first_tool_is_missing(refund_run: Trajectory) -> None:
    error = _failure(
        lambda: expect(refund_run).called_in_order(["verify_identity", "lookup_order"])
    )
    assert "expected 'verify_identity' to be called first, but it was never called" in str(error)
    assert "'lookup_order'" in str(error)
    assert error.result.offending_step is None


def test_called_in_order_fails_when_a_later_tool_is_missing(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).called_in_order([*REFUND_FLOW, "send_email"]))
    assert (
        "expected 'send_email' to be called after 'issue_refund' at step 3, "
        "but 'send_email' was never called" in str(error)
    )
    assert error.result.related_steps == (1, 2, 3)


def test_called_in_order_fails_when_a_repeated_tool_is_called_once(
    refund_run: Trajectory,
) -> None:
    error = _failure(lambda: expect(refund_run).called_in_order(["lookup_order", "lookup_order"]))
    assert "after 'lookup_order' at step 1, but it was not called again" in str(error)


@pytest.mark.parametrize("tools", [[], "lookup_order"])
def test_called_in_order_needs_a_list_of_names(refund_run: Trajectory, tools: Any) -> None:
    with pytest.raises(ValueError, match="expected a list of tool names"):
        expect(refund_run).called_in_order(tools)


# max_steps ----------------------------------------------------------------------------------


def test_max_steps_passes(refund_run: Trajectory) -> None:
    expect(refund_run).max_steps(5)


def test_max_steps_fails_naming_the_first_step_over(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).max_steps(3))
    assert "at most 3 step(s), but the run took 5; step 3 is the first one over" in str(error)
    assert "[  3] issue_refund(" in _marked_line(str(error))


# tool_args ----------------------------------------------------------------------------------


def test_tool_args_passes_with_mapping(refund_run: Trajectory) -> None:
    expect(refund_run).tool_args("issue_refund", where={"order_id": "A-1042", "amount": 59.0})


def test_tool_args_passes_with_predicate(refund_run: Trajectory) -> None:
    def under_100(args: Mapping[str, Any]) -> bool:
        return float(args["amount"]) < 100

    expect(refund_run).tool_args("issue_refund", where=under_100)


def test_tool_args_fails_showing_each_call(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).tool_args("issue_refund", where={"amount": 10}))
    message = str(error)
    assert "none did (step 3: (order_id='A-1042', amount=59.0))" in message
    assert error.result.offending_step == 3


def test_tool_args_fails_naming_the_predicate(refund_run: Trajectory) -> None:
    def is_small_refund(args: Mapping[str, Any]) -> bool:
        return float(args["amount"]) < 10

    error = _failure(lambda: expect(refund_run).tool_args("issue_refund", where=is_small_refund))
    assert "matching is_small_refund" in str(error)


def test_tool_args_fails_when_tool_missing(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).tool_args("charge_card", where={"x": 1}))
    assert "expected a call to 'charge_card', but it was never called" in str(error)


def test_tool_args_every_fails_on_first_mismatch(refund_run: Trajectory) -> None:
    repeated = _with_extra_call(refund_run, "lookup_order", {"order_id": "B-1"})
    expect(repeated).tool_args("lookup_order", where={"order_id": "B-1"})
    error = _failure(
        lambda: expect(repeated).tool_args("lookup_order", where={"order_id": "B-1"}, every=True)
    )
    assert "but step 1 was called with (order_id='A-1042')" in str(error)
    assert error.result.offending_step == 1
    assert error.result.related_steps == (1, 5)


def test_tool_args_every_passes(refund_run: Trajectory) -> None:
    expect(refund_run).tool_args("lookup_order", where={"order_id": "A-1042"}, every=True)


# final_answer -------------------------------------------------------------------------------


def test_final_answer_passes_case_insensitively(refund_run: Trajectory) -> None:
    expect(refund_run).final_answer(contains=["REFUND R-77", "$59.00"])


def test_final_answer_case_sensitive_fails(refund_run: Trajectory) -> None:
    error = _failure(
        lambda: expect(refund_run).final_answer(contains="REFUND", case_sensitive=True)
    )
    assert "to contain ['REFUND']" in str(error)


def test_final_answer_fails_quoting_the_answer(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).final_answer(contains=["refund", "apology"]))
    message = str(error)
    assert "to contain ['apology'], but it was 'Your refund R-77" in message
    assert error.result.offending_step == 4


def test_final_answer_fails_when_missing(refund_run: Trajectory) -> None:
    silent = refund_run.model_copy(update={"final_answer": None, "stop_reason": "timeout"})
    error = _failure(lambda: expect(silent).final_answer(contains="refund"))
    assert "the run produced none (stop_reason='timeout')" in str(error)


def test_final_answer_truncates_long_answers(refund_run: Trajectory) -> None:
    chatty = refund_run.model_copy(update={"final_answer": "x" * 500})
    error = _failure(lambda: expect(chatty).final_answer(contains="refund"))
    assert "x" * 157 + "..." in str(error)
    assert "x" * 200 not in str(error)


# cost_under ---------------------------------------------------------------------------------


def test_cost_under_passes(refund_run: Trajectory) -> None:
    expect(refund_run).cost_under(0.01)


def test_cost_under_fails_with_both_amounts(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).cost_under(0.004))
    assert "cost under $0.0040, but it cost $0.0041" in str(error)


# tokens_under -------------------------------------------------------------------------------


def test_tokens_under_passes(refund_run: Trajectory) -> None:
    chain = expect(refund_run).tokens_under(input=2000, output=300).tokens_under(output=213)
    assert chain.results[0].message == (
        "the run used 1830 input token(s), under 2000 and 212 output token(s), under 300"
    )


def test_tokens_under_fails_naming_the_total(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).tokens_under(input=1500))
    assert "tokens_under(input=1500) failed for run 'run-0001'" in str(error)
    assert "expected under 1500 input token(s), but the run used 1830" in str(error)


def test_tokens_under_reports_each_limit_broken(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).tokens_under(input=1830, output=100))
    assert "under 1830 input token(s), but the run used 1830" in str(error)
    assert "under 100 output token(s), but the run used 212" in str(error)


def test_tokens_under_needs_a_limit(refund_run: Trajectory) -> None:
    with pytest.raises(ValueError, match="set a token limit"):
        expect(refund_run).tokens_under()
    with pytest.raises(ValueError, match="zero or more"):
        expect(refund_run).tokens_under(output=-1)


# step_duration_under ------------------------------------------------------------------------


def test_step_duration_under_passes(refund_run: Trajectory) -> None:
    chain = (
        expect(refund_run).step_duration_under(500).step_duration_under(100, tool="issue_refund")
    )
    assert chain.results[0].message == "every step took under 500 ms (longest 420 ms)"


def test_step_duration_under_fails_naming_the_slowest_step(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).step_duration_under(50))
    assert error.result.offending_step == 0
    assert error.result.related_steps == (0, 3, 4)
    assert "but step 0 (example-model) took 420 ms (2 more step(s) over the limit)" in str(error)
    assert "model example-model" in _marked_line(str(error))


def test_step_duration_under_scopes_to_one_tool(refund_run: Trajectory) -> None:
    expect(refund_run).step_duration_under(40, tool="lookup_order")
    error = _failure(lambda: expect(refund_run).step_duration_under(30, tool="issue_refund"))
    assert error.result.offending_step == 3
    assert "expected every 'issue_refund' call to take under 30 ms" in str(error)
    assert "issue_refund(order_id='A-1042'" in _marked_line(str(error))


def test_step_duration_under_picks_the_slowest_of_several_calls(refund_run: Trajectory) -> None:
    slower = _with_extra_call(refund_run, "lookup_order", {"order_id": "B-7"}, duration_ms=95)
    error = _failure(lambda: expect(slower).step_duration_under(30, tool="lookup_order"))
    assert error.result.offending_step == 5
    assert error.result.related_steps == (1, 5)
    assert "(1 more 'lookup_order' call(s) over the limit)" in str(error)


def test_step_duration_under_fails_for_a_tool_never_called(refund_run: Trajectory) -> None:
    error = _failure(lambda: expect(refund_run).step_duration_under(100, tool="escalate"))
    assert "expected 'escalate' calls under 100 ms, but it was never called" in str(error)


def test_step_duration_under_rejects_a_non_positive_limit(refund_run: Trajectory) -> None:
    with pytest.raises(ValueError, match="more than 0 ms"):
        expect(refund_run).step_duration_under(0)


# chaining -----------------------------------------------------------------------------------


def test_chain_records_every_result(refund_run: Trajectory) -> None:
    chain = (
        expect(refund_run)
        .called("lookup_order")
        .never_called("delete_account")
        .called_before("lookup_order", "issue_refund")
        .max_steps(10)
        .tool_args("issue_refund", where={"order_id": "A-1042"})
        .final_answer(contains="refund")
        .cost_under(0.05)
    )
    assert len(chain.results) == 7
    assert all(result.passed for result in chain.results)


def test_failure_is_an_assertion_error(refund_run: Trajectory) -> None:
    with pytest.raises(AssertionError):
        expect(refund_run).never_called("lookup_order")


def _with_extra_call(
    trajectory: Trajectory, tool: str, arguments: dict[str, Any], *, duration_ms: float = 0
) -> Trajectory:
    data = trajectory.model_dump()
    data["steps"].append(
        {
            "index": len(data["steps"]),
            "type": "tool_call",
            "name": tool,
            "arguments": arguments,
            "duration_ms": duration_ms,
        }
    )
    return Trajectory.model_validate(data)


def _with_steps(trajectory: Trajectory, tools: list[str]) -> Trajectory:
    """The run with its tool calls replaced by calls to `tools`, in order, from step 1."""
    data = trajectory.model_dump()
    first, last = data["steps"][0], data["steps"][-1]
    calls = [
        {"index": i, "type": "tool_call", "name": tool, "arguments": {"order_id": "A-1042"}}
        for i, tool in enumerate(tools, start=1)
    ]
    last["index"] = len(tools) + 1
    data["steps"] = [first, *calls, last]
    return Trajectory.model_validate(data)
