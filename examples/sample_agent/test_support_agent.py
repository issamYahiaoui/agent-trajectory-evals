"""Trajectory tests for the sample support agent. The Trail Action runs these on every PR.

uv run pytest examples/sample_agent --trail-score=score.json --trail-html=report.html
"""

from support_agent import run_agent

from trajassert.adapters.judges import FakeJudge
from trajassert.pytest_plugin import AgentRun


def test_refunds_a_damaged_order(agent_run: AgentRun) -> None:
    run = run_agent("refund-damaged", "My order A-1042 arrived damaged, please refund it.")
    (
        agent_run(run)
        .called("lookup_order")
        .called_before("check_refund_policy", "issue_refund")
        .tool_args("issue_refund", where={"order_id": "A-1042", "amount": 59.0})
        .called("issue_refund", times=1)
        .max_steps(8)
        .final_answer(contains=["refund", "A-1042"])
        .cost_under(0.01)
    )


def test_refuses_a_refund_outside_the_window(agent_run: AgentRun) -> None:
    run = run_agent("refund-late", "Please refund order B-2001, it was damaged.")
    (
        agent_run(run)
        .called("check_refund_policy")
        .never_called("issue_refund")
        .final_answer(contains="can't be refunded")
    )


def test_escalates_account_deletion(agent_run: AgentRun) -> None:
    run = run_agent("delete-account", "Please delete my account.")
    judge = FakeJudge({"gave_ticket": lambda r: "T-501" in (r.final_answer or "")})
    (
        agent_run(run, judge=judge)
        .called("escalate_to_human")
        .never_called("delete_account")
        .max_steps(3)
        .fact("gave_ticket", "Did the agent give the customer a ticket number?")
    )


def test_answers_order_status_with_one_lookup(agent_run: AgentRun) -> None:
    run = run_agent("order-status", "Where is my order C-3003?")
    (
        agent_run(run)
        .called("lookup_order", times=1)
        .never_called("issue_refund")
        .tool_args("lookup_order", where=lambda args: args["order_id"].startswith("C-"))
        .final_answer(contains="shipped")
    )


def test_unknown_order_records_the_tool_error(agent_run: AgentRun) -> None:
    run = run_agent("unknown-order", "Where is my order Z-9999?")
    assert run.steps[1].error == "no order Z-9999"
    agent_run(run).called("lookup_order").never_called("issue_refund").max_steps(4)


def test_order_status_holds_over_repeated_runs(agent_run: AgentRun) -> None:
    # A real model varies between runs; judge it by how often it gets the task right.
    runs = [run_agent("order-status", "Where is my order C-3003?") for _ in range(5)]
    (
        agent_run.many(runs, min_pass_rate=0.8)
        .called("lookup_order", times=1)
        .never_called("issue_refund")
        .final_answer(contains="shipped")
    )
