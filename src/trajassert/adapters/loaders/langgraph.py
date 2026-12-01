"""LangGraph runs: the `messages` channel of the final state.

Pass `messages_to_dict(state["messages"])` (from `langchain_core.messages`), its JSON, or the
message objects themselves. Each AI message becomes an `llm_call` step followed by its tool
calls; tool messages fill in results, and `status="error"` marks a failed call.
"""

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
    read_json,
)
from trajassert.adapters.loaders._json import as_dict, as_list, is_list
from trajassert.domain.trajectory import Trajectory

FORMAT = "langgraph"


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _ToolCall(_Loose):
    name: str
    args: Any = None
    id: str | None = None


class _InvalidToolCall(_Loose):
    name: str | None = None
    args: Any = None
    id: str | None = None
    error: str | None = None


class _Usage(_Loose):
    input_tokens: int = 0
    output_tokens: int = 0
    input_token_details: dict[str, int] = Field(default_factory=dict[str, int])


class _Message(_Loose):
    type: str
    content: Any = ""
    name: str | None = None
    id: str | None = None
    tool_calls: list[_ToolCall] = Field(default_factory=list[_ToolCall])
    invalid_tool_calls: list[_InvalidToolCall] = Field(default_factory=list[_InvalidToolCall])
    tool_call_id: str | None = None
    status: str | None = None
    usage_metadata: _Usage | None = None
    response_metadata: dict[str, Any] = Field(default_factory=dict[str, Any])


def _as_dict(item: Any) -> Any:
    """Accept `{"type", "data"}` dicts, plain message dicts, or message objects."""
    dump = getattr(item, "model_dump", None)
    if callable(dump):
        return dump()
    wrapped = as_dict(item)
    data = as_dict(wrapped.get("data")) if wrapped is not None else None
    return data if data is not None else item


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if is_list(content):
        parts: list[str] = []
        for block in as_list(content):
            item = as_dict(block)
            parts.append(str(item.get("text", "")) if item is not None else str(block))
        return "".join(parts)
    return str(content)


def _messages(source: Source) -> list[_Message]:
    document: Any = read_json(source, fmt=FORMAT)
    state = as_dict(document)
    if state is not None and "messages" in state:
        document = state["messages"]
    if not is_list(document):
        raise LoaderError(f"{FORMAT}: expected a list of messages or a state with 'messages'")
    try:
        return [_Message.model_validate(_as_dict(item)) for item in as_list(document)]
    except ValidationError as error:
        raise LoaderError(f"{FORMAT}: not a LangChain message list\n{error}") from error


def load_langgraph(
    source: Source,
    *,
    task_id: str = "unknown",
    run_id: str | None = None,
    cost_usd: float | None = None,
) -> Trajectory:
    """A trajectory from the messages of a LangGraph (or LangChain agent) run."""
    messages = _messages(source)
    info = RunInfo(task_id=task_id, run_id=run_id, cost_usd=cost_usd)
    steps: list[StepDraft] = []
    pending: dict[str, StepDraft] = {}
    usage = UsageTotals()
    model = "unknown"
    final: str | None = None
    for message in messages:
        if message.type in ("ai", "AIMessageChunk"):
            name = str(message.response_metadata.get("model_name") or "unknown")
            model = name if name != "unknown" else model
            steps.append(StepDraft("llm_call", name))
            if message.usage_metadata:
                usage.add(
                    input_tokens=message.usage_metadata.input_tokens,
                    output_tokens=message.usage_metadata.output_tokens,
                    cached_tokens=message.usage_metadata.input_token_details.get("cache_read", 0),
                )
            for call in message.tool_calls:
                draft = StepDraft(
                    "tool_call",
                    call.name,
                    arguments=parse_arguments(call.args, fmt=FORMAT, tool=call.name),
                )
                steps.append(draft)
                pending[call.id or call.name] = draft
            for bad in message.invalid_tool_calls:
                steps.append(
                    StepDraft(
                        "tool_call",
                        bad.name or "unknown",
                        error=bad.error or f"invalid tool call: {bad.args!r}",
                    )
                )
            if not message.tool_calls and not message.invalid_tool_calls:
                final = _text(message.content)
        elif message.type == "tool":
            draft = pending.get(message.tool_call_id or message.name or "")
            if draft is not None:
                draft.result = parse_jsonish(message.content)
                if message.status == "error":
                    draft.error = _text(message.content)
    return build_trajectory(
        steps=steps,
        info=info,
        run_id=next((m.id for m in messages if m.id), "langgraph-run"),
        harness="langgraph",
        model=model,
        final_answer=final,
        stop_reason="completed" if final is not None else "error",
        usage=usage,
        duration_ms=0,
    )
