"""Claude Agent SDK runs.

Accepts the message stream as the SDK receives it from the Claude Code CLI: JSON Lines of
`{"type": "assistant" | "user" | "result" | ...}` (what `claude -p --output-format
stream-json --verbose` writes), a list of those dicts, or the SDK's own message objects
(`AssistantMessage`, `UserMessage`, `ResultMessage`) collected from `receive_response()`.

Tools served from an SDK MCP server are named `mcp__<server>__<tool>`; the prefix is removed
by default so assertions read `called("lookup_order")`. Pass `strip_mcp_prefix=False` to keep it.
"""

import dataclasses
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trajassert.adapters.loaders._common import (
    LoaderError,
    RunInfo,
    Source,
    StepDraft,
    UsageTotals,
    build_trajectory,
    parse_arguments,
    parse_jsonish,
    read_json_lines,
)
from trajassert.adapters.loaders._json import as_list, is_list, texts_of
from trajassert.domain.trajectory import StopReason, Trajectory

FORMAT = "claude_agent_sdk"
_STOP_REASONS: dict[str, StopReason] = {
    "success": "completed",
    "error_max_turns": "step_limit",
    "error_max_budget_usd": "step_limit",
}


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Block(_Loose):
    type: str
    text: str | None = None
    id: str | None = None
    name: str | None = None
    input: Any = None
    tool_use_id: str | None = None
    content: Any = None
    is_error: bool | None = None


class _Usage(_Loose):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0


class _ApiMessage(_Loose):
    id: str | None = None
    model: str | None = None
    content: list[_Block] | str = Field(default_factory=list[_Block])
    usage: _Usage | None = None


class _Line(_Loose):
    type: str
    subtype: str | None = None
    message: _ApiMessage | None = None
    model: str | None = None
    session_id: str | None = None
    total_cost_usd: float | None = None
    usage: _Usage | None = None
    duration_ms: float | None = None
    result: str | None = None
    is_error: bool | None = None


def _from_sdk_object(item: Any) -> Any:
    """Map the SDK's message dataclasses onto the stream-json shape the CLI emits."""
    if not dataclasses.is_dataclass(item) or isinstance(item, type):
        return item
    kind = type(item).__name__
    fields: dict[str, Any] = {f.name: getattr(item, f.name) for f in dataclasses.fields(item)}
    blocks = [
        {"type": _block_type(block), **dataclasses.asdict(block)}
        for block in as_list(fields.get("content"))
        if dataclasses.is_dataclass(block) and not isinstance(block, type)
    ]
    if kind == "AssistantMessage":
        message = {"id": fields.get("message_id"), "model": fields.get("model"), "content": blocks}
        return {"type": "assistant", "message": message | {"usage": fields.get("usage")}}
    if kind == "UserMessage":
        return {"type": "user", "message": {"content": blocks or fields.get("content")}}
    if kind == "ResultMessage":
        return {"type": "result", **fields}
    return {"type": "other"}


def _block_type(block: object) -> str:
    return {
        "TextBlock": "text",
        "ToolUseBlock": "tool_use",
        "ToolResultBlock": "tool_result",
        "ThinkingBlock": "thinking",
    }.get(type(block).__name__, "other")


def _result_text(content: Any) -> Any:
    return "".join(texts_of(content)) if is_list(content) else content


def _tool_name(name: str, *, strip_mcp_prefix: bool) -> str:
    if strip_mcp_prefix and name.startswith("mcp__"):
        return name.split("__", 2)[-1]
    return name


def _lines(source: Source) -> list[_Line]:
    try:
        return [
            _Line.model_validate(_from_sdk_object(item))
            for item in read_json_lines(source, fmt=FORMAT)
        ]
    except ValidationError as error:
        raise LoaderError(f"{FORMAT}: not a Claude Agent SDK message stream\n{error}") from error


def load_claude_agent_sdk(  # noqa: PLR0912 - one branch per message kind keeps the mapping readable
    source: Source,
    *,
    task_id: str = "unknown",
    run_id: str | None = None,
    strip_mcp_prefix: bool = True,
) -> Trajectory:
    """A trajectory from a Claude Agent SDK message stream."""
    lines = _lines(source)
    info = RunInfo(task_id=task_id, run_id=run_id)
    steps: list[StepDraft] = []
    pending: dict[str, StepDraft] = {}
    seen_messages: set[str] = set()
    usage = UsageTotals()
    model = next((line.model for line in lines if line.model), None)
    final: str | None = None
    result: _Line | None = None
    for line in lines:
        if line.type == "assistant" and line.message is not None:
            message = line.message
            model = model or message.model
            if message.id is None or message.id not in seen_messages:
                seen_messages.add(message.id or str(len(steps)))
                steps.append(StepDraft("llm_call", message.model or model or "unknown"))
                if message.usage:
                    usage.add(
                        input_tokens=message.usage.input_tokens,
                        output_tokens=message.usage.output_tokens,
                        cached_tokens=message.usage.cache_read_input_tokens,
                    )
            for block in message.content if isinstance(message.content, list) else []:
                if block.type == "text" and block.text:
                    final = block.text
                elif block.type == "tool_use" and block.name:
                    name = _tool_name(block.name, strip_mcp_prefix=strip_mcp_prefix)
                    draft = StepDraft(
                        "tool_call",
                        name,
                        arguments=parse_arguments(block.input, fmt=FORMAT, tool=name),
                    )
                    steps.append(draft)
                    pending[block.id or name] = draft
        elif line.type == "user" and line.message is not None:
            content = line.message.content
            for block in content if isinstance(content, list) else []:
                draft = pending.get(block.tool_use_id or "")
                if block.type == "tool_result" and draft is not None:
                    draft.result = parse_jsonish(_result_text(block.content))
                    if block.is_error:
                        draft.error = str(_result_text(block.content))
        elif line.type == "result":
            result = line
    if result is not None and result.usage is not None:
        usage = UsageTotals(
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            cached_tokens=result.usage.cache_read_input_tokens,
        )
    if result is not None:
        usage.cost_usd = result.total_cost_usd or 0.0
    stop: StopReason = "error"
    if result is not None:
        stop = "error" if result.is_error else _STOP_REASONS.get(result.subtype or "", "error")
        final = result.result if result.result is not None else final
    elif final is not None:
        stop = "completed"
    return build_trajectory(
        steps=steps,
        info=info,
        run_id=next((line.session_id for line in lines if line.session_id), "claude-run"),
        harness="claude-agent-sdk",
        model=model or "unknown",
        final_answer=final,
        stop_reason=stop,
        usage=usage,
        duration_ms=(result.duration_ms or 0) if result else 0,
    )
