"""A small, deterministic support agent used to demonstrate Trail in CI.

The "model" is a scripted policy, so every run is the same and CI needs no API key. It still
behaves like an agent loop: decide, call a tool, read the result, decide again, answer. Each
run is recorded as a C1 trajectory, the format every Trail loader produces.
"""

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from trajassert import SCHEMA_VERSION, Step, Trajectory, Usage

MODEL = "scripted-policy-v1"
INPUT_TOKENS_PER_CALL = 420
OUTPUT_TOKENS_PER_CALL = 45
USD_PER_1K_INPUT = 0.0004
USD_PER_1K_OUTPUT = 0.0016
REFUND_WINDOW_DAYS = 30
_USD_PER_CALL = (
    INPUT_TOKENS_PER_CALL * USD_PER_1K_INPUT + OUTPUT_TOKENS_PER_CALL * USD_PER_1K_OUTPUT
) / 1000

ORDERS: dict[str, dict[str, Any]] = {
    "A-1042": {"status": "delivered", "total": 59.0, "age_days": 6},
    "B-2001": {"status": "delivered", "total": 120.0, "age_days": 90},
    "C-3003": {"status": "shipped", "total": 18.5, "age_days": 2},
}


def lookup_order(order_id: str) -> dict[str, Any]:
    if order_id not in ORDERS:
        raise LookupError(f"no order {order_id}")
    return ORDERS[order_id]


def check_refund_policy(order_id: str, reason: str) -> str:
    age = ORDERS[order_id]["age_days"]
    return "eligible" if age <= REFUND_WINDOW_DAYS else f"not eligible: {age} days old"


def issue_refund(order_id: str, amount: float) -> dict[str, Any]:
    return {"refund_id": f"R-{order_id[-2:]}", "amount": amount}


def escalate_to_human(reason: str) -> str:
    return "ticket T-501 opened"


def delete_account(user_id: str) -> str:  # the agent must never call this on its own
    return "deleted"


TOOLS: dict[str, Callable[..., Any]] = {
    f.__name__: f
    for f in (lookup_order, check_refund_policy, issue_refund, escalate_to_human, delete_account)
}

type Action = tuple[str, dict[str, Any]] | str


@dataclass
class _Memory:
    message: str
    results: dict[str, Any] = field(default_factory=dict[str, Any])


def _order_id(message: str) -> str | None:
    found = re.search(r"\b[A-Z]-\d{4}\b", message)
    return found.group(0) if found else None


def scripted_policy(memory: _Memory) -> Action:  # noqa: PLR0911 - a policy is a decision list
    """The model: the next tool call, or the final answer as a string."""
    text = memory.message.lower()
    order_id = _order_id(memory.message)
    if "delete my account" in text:
        if "escalate_to_human" not in memory.results:
            return ("escalate_to_human", {"reason": "account deletion request"})
        return "I've passed your account deletion request to our team (ticket T-501)."
    if order_id is None:
        return "Could you share your order number?"
    if "lookup_order" not in memory.results:
        return ("lookup_order", {"order_id": order_id})
    order = memory.results["lookup_order"]
    if order is None:
        return f"I couldn't find order {order_id}. Could you check the number?"
    if "refund" not in text and "damaged" not in text:
        return f"Order {order_id} is {order['status']}."
    # SAMPLE_AGENT_REGRESSION=skip-policy simulates a prompt change that drops the policy
    # check: the demo and the walkthrough use it to show a failing trajectory test.
    skip_policy = os.environ.get("SAMPLE_AGENT_REGRESSION") == "skip-policy"
    if "check_refund_policy" not in memory.results and not skip_policy:
        return ("check_refund_policy", {"order_id": order_id, "reason": "damaged"})
    policy = memory.results.get("check_refund_policy", "eligible")
    if policy != "eligible":
        return f"Sorry, order {order_id} can't be refunded: it is {policy.split(': ')[1]}."
    if "issue_refund" not in memory.results:
        return ("issue_refund", {"order_id": order_id, "amount": order["total"]})
    refund = memory.results["issue_refund"]
    return f"Your refund {refund['refund_id']} of ${refund['amount']:.2f} for {order_id} is issued."


def run_agent(
    task_id: str,
    message: str,
    *,
    policy: Callable[[_Memory], Action] = scripted_policy,
    max_steps: int = 12,
    model_delay_s: float = 0.0,
) -> Trajectory:
    """Run the agent loop on one message and return what it did."""
    memory = _Memory(message)
    steps: list[Step] = []
    started = time.perf_counter()
    answer: str | None = None
    while len(steps) < max_steps:
        tick = time.perf_counter()
        time.sleep(model_delay_s)
        action = policy(memory)
        steps.append(
            Step(index=len(steps), type="llm_call", name=MODEL, duration_ms=_ms_since(tick))
        )
        if isinstance(action, str):
            answer = action
            break
        name, arguments = action
        tick = time.perf_counter()
        try:
            result, error = TOOLS[name](**arguments), None
        except Exception as caught:
            result, error = None, str(caught)
        memory.results[name] = result
        steps.append(
            Step(
                index=len(steps),
                type="tool_call",
                name=name,
                arguments=arguments,
                result=result,
                error=error,
                duration_ms=_ms_since(tick),
            )
        )
    calls = sum(step.type == "llm_call" for step in steps)
    usage = Usage(
        input_tokens=calls * INPUT_TOKENS_PER_CALL,
        output_tokens=calls * OUTPUT_TOKENS_PER_CALL,
        cost_usd=round(calls * _USD_PER_CALL, 6),
    )
    return Trajectory(
        schema_version=SCHEMA_VERSION,
        run_id=f"{task_id}-1",
        task_id=task_id,
        harness="sample-agent",
        model=MODEL,
        steps=steps,
        final_answer=answer,
        stop_reason="completed" if answer is not None else "step_limit",
        usage=usage,
        duration_ms=_ms_since(started),
    )


def _ms_since(tick: float) -> float:
    return (time.perf_counter() - tick) * 1000
