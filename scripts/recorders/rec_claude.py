import json
import sys
from typing import Any

import anyio
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, create_sdk_mcp_server, tool


@tool("lookup_order", "Look up an order", {"order_id": str})
async def lookup_order(args: dict[str, Any]):
    return {
        "content": [{"type": "text", "text": json.dumps({"status": "delivered", "total": 59.0})}]
    }


@tool("check_refund_policy", "Check refund policy", {"order_id": str, "reason": str})
async def check_refund_policy(args):
    return {"content": [{"type": "text", "text": "eligible"}]}


@tool("issue_refund", "Issue a refund", {"order_id": str, "amount": float})
async def issue_refund(args):
    return {"content": [{"type": "text", "text": json.dumps({"refund_id": "R-77"})}]}


server = create_sdk_mcp_server("support", tools=[lookup_order, check_refund_policy, issue_refund])
raw: list[dict] = []
import claude_agent_sdk._internal.message_parser as _c

_orig = _c.parse_message


def _rec(data):
    raw.append(data)
    return _orig(data)


_c.parse_message = _rec


async def main():
    opts = ClaudeAgentOptions(
        mcp_servers={"support": server},
        allowed_tools=[
            "mcp__support__lookup_order",
            "mcp__support__check_refund_policy",
            "mcp__support__issue_refund",
        ],
        tools=[],
        model="claude-sonnet-4-5",
        system_prompt="You are a support agent.",
        setting_sources=[],
        env={
            "ANTHROPIC_BASE_URL": sys.argv[1],
            "ANTHROPIC_API_KEY": "sk-fake",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        },
        stderr=lambda l: sys.stderr.write(l + "\n"),
    )
    async with ClaudeSDKClient(opts) as c:
        await c.query("My order A-1042 arrived damaged, please refund it.")
        async for m in c.receive_response():
            sys.stderr.write(type(m).__name__ + "\n")


anyio.run(main)
open(sys.argv[2], "w").write("\n".join(json.dumps(d) for d in raw) + "\n")
