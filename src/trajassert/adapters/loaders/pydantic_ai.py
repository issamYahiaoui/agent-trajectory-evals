"""Pydantic AI run results: the message history from `result.all_messages_json()`.

Each `ModelResponse` becomes an `llm_call` step followed by its tool calls; `ToolReturnPart`
and `RetryPromptPart` fill in results and errors. The final answer is the text of the last
response, or the arguments of the output tool for structured output.
"""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trajassert.adapters.loaders._common import (
    LoaderError,
    RunInfo,
    Source,
    StepDraft,
    UsageTotals,
    build_trajectory,
    parse_arguments,
    read_json,
)
from trajassert.adapters.loaders._json import as_list, is_list
from trajassert.domain.trajectory import Trajectory

FORMAT = "pydantic_ai"
_OUTPUT_TOOL_PREFIX = "final_result"


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Part(_Loose):
    part_kind: str
    content: Any = None
    tool_name: str | None = None
    tool_call_id: str | None = None
    args: Any = None
    outcome: str | None = None


class _Usage(_Loose):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cost: float | None = None


class _Message(_Loose):
    kind: Literal["request", "response"]
    parts: list[_Part] = Field(default_factory=list[_Part])
    timestamp: datetime | None = None
    model_name: str | None = None
    usage: _Usage | None = None
    run_id: str | None = None
    finish_reason: str | None = None


def _messages(source: Source) -> list[_Message]:
    document = read_json(source, fmt=FORMAT)
    if not is_list(document):
        raise LoaderError(f"{FORMAT}: expected a JSON array of messages")
    try:
        return [_Message.model_validate(item) for item in as_list(document)]
    except ValidationError as error:
        raise LoaderError(f"{FORMAT}: not a Pydantic AI message history\n{error}") from error


def _content_text(content: Any) -> str:
    return content if isinstance(content, str) else json.dumps(content, default=str)


def load_pydantic_ai(
    source: Source,
    *,
    task_id: str = "unknown",
    run_id: str | None = None,
    cost_usd: float | None = None,
) -> Trajectory:
    """A trajectory from a Pydantic AI message history (bytes, text, path or parsed list)."""
    messages = _messages(source)
    info = RunInfo(task_id=task_id, run_id=run_id, cost_usd=cost_usd)
    steps: list[StepDraft] = []
    pending: dict[str, StepDraft] = {}
    usage = UsageTotals()
    model = "unknown"
    final: str | None = None
    for message in messages:
        if message.kind == "response":
            model = message.model_name or model
            steps.append(StepDraft("llm_call", message.model_name or "unknown"))
            if message.usage:
                usage.add(
                    input_tokens=message.usage.input_tokens,
                    output_tokens=message.usage.output_tokens,
                    cached_tokens=message.usage.cache_read_tokens,
                )
                usage.cost_usd += message.usage.cost or 0.0
            texts = [str(p.content) for p in message.parts if p.part_kind == "text"]
            final = "".join(texts) if texts else final
            for part in message.parts:
                if part.part_kind != "tool-call" or not part.tool_name:
                    continue
                if part.tool_name.startswith(_OUTPUT_TOOL_PREFIX):
                    final = json.dumps(parse_arguments(part.args, fmt=FORMAT, tool=part.tool_name))
                    continue
                draft = StepDraft(
                    "tool_call",
                    part.tool_name,
                    arguments=parse_arguments(part.args, fmt=FORMAT, tool=part.tool_name),
                )
                steps.append(draft)
                pending[part.tool_call_id or part.tool_name] = draft
        else:
            for part in message.parts:
                draft = pending.get(part.tool_call_id or part.tool_name or "")
                if draft is None:
                    continue
                if part.part_kind == "tool-return":
                    draft.result = part.content
                    if part.outcome not in (None, "success"):
                        draft.error = f"{part.outcome}: {_content_text(part.content)}"
                elif part.part_kind == "retry-prompt":
                    draft.error = _content_text(part.content)
    stamps = [m.timestamp for m in messages if m.timestamp]
    duration = (max(stamps) - min(stamps)).total_seconds() * 1000 if stamps else 0
    return build_trajectory(
        steps=steps,
        info=info,
        run_id=next((m.run_id for m in messages if m.run_id), "pydantic-ai-run"),
        harness="pydantic-ai",
        model=model,
        final_answer=final,
        stop_reason="completed" if final is not None else "error",
        usage=usage,
        duration_ms=duration,
    )
