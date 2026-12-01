import asyncio
import json
import sys

from agents import Agent, Model, ModelResponse, Runner, Usage, function_tool, set_tracing_disabled
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)
from openai.types.responses.response_usage import InputTokensDetails, OutputTokensDetails

set_tracing_disabled(True)
PLAN = [
    ("lookup_order", {"order_id": "A-1042"}),
    ("check_refund_policy", {"order_id": "A-1042", "reason": "damaged"}),
    ("issue_refund", {"order_id": "A-1042", "amount": 59.0}),
    None,
]


class FakeModel(Model):
    def __init__(self):
        self.turn = 0

    async def get_response(self, *a, **k):
        step = PLAN[self.turn]
        self.turn += 1
        if step:
            out = [
                ResponseFunctionToolCall(
                    type="function_call",
                    id=f"fc_{self.turn}",
                    call_id=f"call_{self.turn}",
                    name=step[0],
                    arguments=json.dumps(step[1]),
                    status="completed",
                )
            ]
        else:
            out = [
                ResponseOutputMessage(
                    type="message",
                    id="msg_1",
                    role="assistant",
                    status="completed",
                    content=[
                        ResponseOutputText(
                            type="output_text",
                            text="Your refund R-77 of $59.00 for order A-1042 has been issued.",
                            annotations=[],
                        )
                    ],
                )
            ]
        u = Usage(
            requests=1,
            input_tokens=400,
            output_tokens=40,
            total_tokens=440,
            input_tokens_details=InputTokensDetails(cached_tokens=256, cache_write_tokens=0),
            output_tokens_details=OutputTokensDetails(reasoning_tokens=0),
        )
        return ModelResponse(output=out, usage=u, response_id=f"resp_{self.turn}")

    def stream_response(self, *a, **k):
        raise NotImplementedError


@function_tool
def lookup_order(order_id: str) -> dict:
    return {"status": "delivered", "total": 59.0}


@function_tool
def check_refund_policy(order_id: str, reason: str) -> str:
    return "eligible"


@function_tool
def issue_refund(order_id: str, amount: float) -> dict:
    return {"refund_id": "R-77"}


agent = Agent(
    name="support",
    instructions="You are a support agent.",
    model=FakeModel(),
    tools=[lookup_order, check_refund_policy, issue_refund],
)


async def main():
    r = await Runner.run(agent, "My order A-1042 arrived damaged, please refund it.")
    which = sys.argv[1]
    if which == "items":
        print(json.dumps(r.to_input_list(), indent=2, default=str))
    else:
        print(json.dumps(r.to_state().to_json(), indent=2, default=str))


asyncio.run(main())
