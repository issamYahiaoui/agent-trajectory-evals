"""OpenTelemetry GenAI spans (semantic conventions v0.1.0) in OTLP JSON.

Accepts an OTLP `ExportTraceServiceRequest` as JSON (what the collector's file exporter and
`MessageToDict(encode_spans(...))` produce), or JSON Lines of several. Spans map to steps by
operation: `chat {model}` -> `llm_call`, `execute_tool {tool}` -> `tool_call`; the
`invoke_agent {agent}` span bounds the run. Each trace becomes one trajectory.
"""

import json
from collections import defaultdict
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
from trajassert.adapters.loaders._json import as_dict, as_list, texts_of
from trajassert.domain.trajectory import Trajectory

FORMAT = "otel"
_STATUS_ERROR = {"STATUS_CODE_ERROR", 2, "2"}


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class _AnyValue(_Loose):
    string_value: str | None = Field(default=None, alias="stringValue")
    int_value: int | str | None = Field(default=None, alias="intValue")
    double_value: float | None = Field(default=None, alias="doubleValue")
    bool_value: bool | None = Field(default=None, alias="boolValue")
    array_value: dict[str, list["_AnyValue"]] | None = Field(default=None, alias="arrayValue")

    def unwrap(self) -> Any:
        if self.string_value is not None:
            return self.string_value
        if self.int_value is not None:
            return int(self.int_value)
        if self.double_value is not None:
            return self.double_value
        if self.bool_value is not None:
            return self.bool_value
        if self.array_value is not None:
            return [value.unwrap() for value in self.array_value.get("values", [])]
        return None


class _KeyValue(_Loose):
    key: str
    value: _AnyValue = Field(default_factory=_AnyValue)


class _Status(_Loose):
    code: str | int | None = None
    message: str | None = None


class _Span(_Loose):
    trace_id: str = Field(alias="traceId")
    span_id: str = Field(alias="spanId")
    parent_span_id: str | None = Field(default=None, alias="parentSpanId")
    name: str
    start: int = Field(alias="startTimeUnixNano")
    end: int = Field(alias="endTimeUnixNano")
    attributes: list[_KeyValue] = Field(default_factory=list[_KeyValue])
    status: _Status = Field(default_factory=_Status)

    def attrs(self) -> dict[str, Any]:
        return {item.key: item.value.unwrap() for item in self.attributes}


class _Scope(_Loose):
    name: str = ""


class _ScopeSpans(_Loose):
    scope: _Scope = Field(default_factory=_Scope)
    spans: list[_Span] = Field(default_factory=list[_Span])


class _ResourceSpans(_Loose):
    scope_spans: list[_ScopeSpans] = Field(default_factory=list[_ScopeSpans], alias="scopeSpans")


class _Export(_Loose):
    resource_spans: list[_ResourceSpans] = Field(alias="resourceSpans")


class _ScopedSpan:
    __slots__ = ("attrs", "scope", "span")

    def __init__(self, span: _Span, scope: str) -> None:
        self.span = span
        self.scope = scope
        self.attrs = span.attrs()

    @property
    def operation(self) -> str:
        declared = self.attrs.get("gen_ai.operation.name")
        if isinstance(declared, str):
            return declared
        return self.span.name.split(" ", 1)[0]

    @property
    def duration_ms(self) -> float:
        return (self.span.end - self.span.start) / 1e6

    @property
    def failed(self) -> bool:
        return self.span.status.code in _STATUS_ERROR or "error.type" in self.attrs

    @property
    def error_message(self) -> str:
        return self.span.status.message or str(self.attrs.get("error.type", "error"))


def _spans(source: Source) -> list[_ScopedSpan]:
    spans: list[_ScopedSpan] = []
    for number, document in enumerate(read_json_lines(source, fmt=FORMAT), start=1):
        try:
            export = _Export.model_validate(document)
        except ValidationError as error:
            raise LoaderError(
                f"{FORMAT}: document {number} is not an OTLP JSON trace export\n{error}"
            ) from error
        for resource in export.resource_spans:
            for scoped in resource.scope_spans:
                spans.extend(_ScopedSpan(span, scoped.scope.name) for span in scoped.spans)
    return spans


def _final_answer(chat: _ScopedSpan) -> str | None:
    raw = chat.attrs.get("gen_ai.output.messages")
    if not isinstance(raw, str):
        return None
    try:
        messages: Any = json.loads(raw)
    except json.JSONDecodeError:
        return None
    texts: list[str] = []
    for message in as_list(messages):
        item = as_dict(message)
        if item is not None:
            texts.extend(texts_of(item.get("parts"), key="content"))
    return "\n".join(texts) if texts else None


def _int(attrs: dict[str, Any], key: str) -> int:
    value = attrs.get(key, 0)
    return int(value) if isinstance(value, int | float | str) and str(value).isdigit() else 0


def _trajectory(trace_id: str, spans: list[_ScopedSpan], info: RunInfo) -> Trajectory:
    ordered = sorted(spans, key=lambda item: item.span.start)
    root = next((item for item in ordered if item.operation == "invoke_agent"), None)
    steps: list[StepDraft] = []
    usage = UsageTotals()
    model = ""
    final: str | None = None
    for item in ordered:
        if item.operation == "chat":
            name = str(
                item.attrs.get("gen_ai.request.model")
                or item.attrs.get("gen_ai.response.model")
                or item.span.name.removeprefix("chat ").strip()
                or "unknown"
            )
            model = model or name
            usage.add(
                input_tokens=_int(item.attrs, "gen_ai.usage.input_tokens"),
                output_tokens=_int(item.attrs, "gen_ai.usage.output_tokens"),
                cached_tokens=_int(item.attrs, "gen_ai.usage.cache_read.input_tokens"),
            )
            final = _final_answer(item) or final
            steps.append(StepDraft("llm_call", name, duration_ms=item.duration_ms))
        elif item.operation == "execute_tool":
            tool = str(
                item.attrs.get("gen_ai.tool.name") or item.span.name.removeprefix("execute_tool ")
            )
            steps.append(
                StepDraft(
                    "tool_call",
                    tool,
                    arguments=parse_arguments(
                        item.attrs.get("gen_ai.tool.call.arguments"), fmt=FORMAT, tool=tool
                    ),
                    result=parse_jsonish(item.attrs.get("gen_ai.tool.call.result")),
                    error=item.error_message if item.failed else None,
                    duration_ms=item.duration_ms,
                )
            )
    bounds = [root] if root else ordered
    start = min(item.span.start for item in bounds)
    end = max(item.span.end for item in bounds)
    failed = root.failed if root else any(item.failed for item in ordered)
    return build_trajectory(
        steps=steps,
        info=info,
        run_id=trace_id,
        harness=(root or ordered[0]).scope or "opentelemetry",
        model=model or "unknown",
        final_answer=final,
        stop_reason="error" if failed else "completed",
        usage=usage,
        duration_ms=(end - start) / 1e6,
    )


def _by_trace(source: Source) -> dict[str, list[_ScopedSpan]]:
    by_trace: dict[str, list[_ScopedSpan]] = defaultdict(list)
    for item in _spans(source):
        by_trace[item.span.trace_id].append(item)
    if not by_trace:
        raise LoaderError(f"{FORMAT}: the export contains no spans")
    return by_trace


def load_otel_all(source: Source, *, task_id: str = "unknown") -> list[Trajectory]:
    """One trajectory per trace found in the export, in order of first span."""
    by_trace = _by_trace(source)
    info = RunInfo(task_id=task_id)
    return [_trajectory(trace_id, spans, info) for trace_id, spans in by_trace.items()]


def load_otel(
    source: Source,
    *,
    trace_id: str | None = None,
    task_id: str = "unknown",
    run_id: str | None = None,
    cost_usd: float | None = None,
) -> Trajectory:
    """The trajectory of one trace. With several traces in the export, pass `trace_id`."""
    info = RunInfo(task_id=task_id, run_id=run_id, cost_usd=cost_usd)
    by_trace = _by_trace(source)
    if trace_id is None:
        if len(by_trace) > 1:
            raise LoaderError(
                f"{FORMAT}: the export has {len(by_trace)} traces ({', '.join(by_trace)}); "
                "pass trace_id=... or use load_otel_all"
            )
        trace_id = next(iter(by_trace))
    if trace_id not in by_trace:
        raise LoaderError(f"{FORMAT}: trace {trace_id!r} is not in the export")
    return _trajectory(trace_id, by_trace[trace_id], info)
