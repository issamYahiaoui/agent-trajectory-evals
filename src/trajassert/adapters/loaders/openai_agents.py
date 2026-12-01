"""OpenAI Agents SDK runs.

Preferred input: `result.to_state().to_json()`, which keeps every model response and the run's
usage. `result.to_input_list()` also works, but carries no token counts or model calls, so
one `llm_call` step is inferred before each run of model output items.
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
from trajassert.adapters.loaders._json import as_dict, as_list, is_list, texts_of
from trajassert.domain.trajectory import Trajectory

FORMAT = "openai_agents"
_MODEL_OUTPUT_TYPES = {"function_call", "message", "reasoning"}


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Item(_Loose):
    """A Responses API item: a function call, its output, or a message."""

    type: str | None = None
    role: str | None = None
    name: str | None = None
    call_id: str | None = None
    arguments: Any = None
    output: Any = None
    content: Any = None


class _GeneratedItem(_Loose):
    type: str
    raw_item: _Item
    output: Any = None


class _Usage(_Loose):
    input_tokens: int = 0
    output_tokens: int = 0
    input_tokens_details: Any = None


class _ModelResponse(_Loose):
    output: list[_Item] = Field(default_factory=list[_Item])
    usage: _Usage | None = None
    response_id: str | None = None


class _Context(_Loose):
    usage: _Usage | None = None


class _State(_Loose):
    model_responses: list[_ModelResponse]
    generated_items: list[_GeneratedItem] = Field(default_factory=list[_GeneratedItem])
    context: _Context = Field(default_factory=_Context)
    current_turn: int = 0
    max_turns: int | None = None


def _cached(usage: _Usage) -> int:
    details: Any = usage.input_tokens_details
    if is_list(details):
        details = next(iter(as_list(details)), None)
    found = as_dict(details)
    cached = found.get("cached_tokens", 0) if found is not None else 0
    return cached if isinstance(cached, int) else 0


def _message_text(item: _Item) -> str:
    if isinstance(item.content, str):
        return item.content
    return "".join(texts_of(item.content, types=("output_text", "text")))


class _Assembler:
    def __init__(self) -> None:
        self.steps: list[StepDraft] = []
        self.pending: dict[str, StepDraft] = {}
        self.final: str | None = None

    def model_output(self, item: _Item) -> None:
        if item.type == "function_call" and item.name:
            draft = StepDraft(
                "tool_call",
                item.name,
                arguments=parse_arguments(item.arguments, fmt=FORMAT, tool=item.name),
            )
            self.steps.append(draft)
            self.pending[item.call_id or item.name] = draft
        elif item.type == "message" and item.role in (None, "assistant"):
            self.final = _message_text(item)

    def tool_output(self, call_id: str | None, output: Any) -> None:
        draft = self.pending.get(call_id or "")
        if draft is not None:
            draft.result = parse_jsonish(output)


def _from_state(state: _State, info: RunInfo) -> Trajectory:
    assembler = _Assembler()
    usage = UsageTotals()
    for response in state.model_responses:
        assembler.steps.append(StepDraft("llm_call", info.model or "unknown"))
        for item in response.output:
            assembler.model_output(item)
    for generated in state.generated_items:
        if generated.type == "tool_call_output_item":
            output = generated.output if generated.output is not None else generated.raw_item.output
            assembler.tool_output(generated.raw_item.call_id, output)
    if state.context.usage:
        usage.add(
            input_tokens=state.context.usage.input_tokens,
            output_tokens=state.context.usage.output_tokens,
            cached_tokens=_cached(state.context.usage),
        )
    hit_limit = state.max_turns is not None and state.current_turn > state.max_turns
    return build_trajectory(
        steps=assembler.steps,
        info=info,
        run_id=next(
            (r.response_id for r in state.model_responses if r.response_id), "openai-agents-run"
        ),
        harness="openai-agents",
        model="unknown",
        final_answer=assembler.final,
        stop_reason="step_limit" if hit_limit else ("completed" if assembler.final else "error"),
        usage=usage,
        duration_ms=0,
    )


def _from_items(items: list[_Item], info: RunInfo) -> Trajectory:
    assembler = _Assembler()
    in_model_turn = False
    for item in items:
        if item.type in _MODEL_OUTPUT_TYPES and (item.type != "message" or item.role != "user"):
            if not in_model_turn:
                assembler.steps.append(StepDraft("llm_call", info.model or "unknown"))
                in_model_turn = True
            assembler.model_output(item)
        else:
            in_model_turn = False
            if item.type == "function_call_output":
                assembler.tool_output(item.call_id, item.output)
    return build_trajectory(
        steps=assembler.steps,
        info=info,
        run_id="openai-agents-run",
        harness="openai-agents",
        model="unknown",
        final_answer=assembler.final,
        stop_reason="completed" if assembler.final else "error",
        usage=UsageTotals(),
        duration_ms=0,
    )


def load_openai_agents(
    source: Source,
    *,
    task_id: str = "unknown",
    run_id: str | None = None,
    model: str | None = None,
    cost_usd: float | None = None,
) -> Trajectory:
    """A trajectory from a serialized `RunState` or a `to_input_list()` item list.

    The SDK does not record the model name in either, so pass `model=` to name it.
    """
    document = read_json(source, fmt=FORMAT)
    info = RunInfo(task_id=task_id, run_id=run_id, model=model, cost_usd=cost_usd)
    try:
        if isinstance(document, dict):
            return _from_state(_State.model_validate(document), info)
        if is_list(document):
            return _from_items([_Item.model_validate(i) for i in as_list(document)], info)
    except ValidationError as error:
        raise LoaderError(f"{FORMAT}: not an OpenAI Agents SDK run state\n{error}") from error
    raise LoaderError(f"{FORMAT}: expected a RunState JSON object or an input item list")
