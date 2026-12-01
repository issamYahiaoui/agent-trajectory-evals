import json
from typing import Any

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, messages_to_dict
from langchain_core.tools import tool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition


def ai(calls=None, text=""):
    return AIMessage(
        content=text,
        tool_calls=calls or [],
        response_metadata={"model_name": "fake-support-model"},
        usage_metadata={
            "input_tokens": 400,
            "output_tokens": 40,
            "total_tokens": 440,
            "input_token_details": {"cache_read": 256},
        },
    )


RESPONSES = [
    ai([{"name": "lookup_order", "args": {"order_id": "A-1042"}, "id": "call_1"}]),
    ai(
        [
            {
                "name": "check_refund_policy",
                "args": {"order_id": "A-1042", "reason": "damaged"},
                "id": "call_2",
            }
        ]
    ),
    ai([{"name": "issue_refund", "args": {"order_id": "A-1042", "amount": 59.0}, "id": "call_3"}]),
    ai(text="Your refund R-77 of $59.00 for order A-1042 has been issued."),
]


class Fake(FakeMessagesListChatModel):
    def bind_tools(self, tools: Any, **kw: Any):
        return self


@tool
def lookup_order(order_id: str) -> dict:
    """Look up an order."""
    return {"status": "delivered", "total": 59.0}


@tool
def check_refund_policy(order_id: str, reason: str) -> str:
    """Check the refund policy."""
    return "eligible"


@tool
def issue_refund(order_id: str, amount: float) -> dict:
    """Issue a refund."""
    return {"refund_id": "R-77"}


tools = [lookup_order, check_refund_policy, issue_refund]
model = Fake(responses=RESPONSES).bind_tools(tools)


def call_model(state: MessagesState):
    return {"messages": [model.invoke(state["messages"])]}


g = StateGraph(MessagesState)
g.add_node("agent", call_model)
g.add_node("tools", ToolNode(tools))
g.add_edge(START, "agent")
g.add_conditional_edges("agent", tools_condition)
g.add_edge("tools", "agent")
out = g.compile().invoke(
    {"messages": [("user", "My order A-1042 arrived damaged, please refund it.")]}
)
print(json.dumps(messages_to_dict(out["messages"]), indent=2))
