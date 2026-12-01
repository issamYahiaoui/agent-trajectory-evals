import json
import sys

from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

PLAN = [
    [ToolCallPart("lookup_order", {"order_id": "A-1042"}, tool_call_id="c1")],
    [
        ToolCallPart(
            "check_refund_policy", {"order_id": "A-1042", "reason": "damaged"}, tool_call_id="c2"
        )
    ],
    [ToolCallPart("issue_refund", {"order_id": "A-1042", "amount": 59.0}, tool_call_id="c3")],
    [TextPart("Your refund R-77 of $59.00 for order A-1042 has been issued.")],
]


def model_fn(messages, info: AgentInfo):
    turn = sum(1 for m in messages if isinstance(m, ModelResponse))
    return ModelResponse(
        parts=PLAN[turn],
        usage=RequestUsage(input_tokens=400 + 50 * turn, output_tokens=40, cache_read_tokens=256),
    )


agent = Agent(
    FunctionModel(model_fn, model_name="fake-support-model"),
    instructions="You are a support agent.",
)


@agent.tool_plain
def lookup_order(order_id: str) -> dict:
    return {"status": "delivered", "total": 59.0}


@agent.tool_plain
def check_refund_policy(order_id: str, reason: str) -> str:
    return "eligible"


@agent.tool_plain
def issue_refund(order_id: str, amount: float) -> dict:
    return {"refund_id": "R-77"}


if __name__ == "__main__":
    r = agent.run_sync("My order A-1042 arrived damaged, please refund it.")
    sys.stdout.write(json.dumps(json.loads(r.all_messages_json()), indent=2) + "\n")
