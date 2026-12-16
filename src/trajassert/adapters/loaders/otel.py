"""OpenTelemetry GenAI spans in OTLP JSON.

Accepts an OTLP `ExportTraceServiceRequest` as JSON (what the collector's file exporter and
`MessageToDict(encode_spans(...))` produce), or JSON Lines of several. Spans map to steps by
operation: `chat {model}` -> `llm_call`, `execute_tool {tool}` -> `tool_call`; the
`invoke_agent {agent}` span bounds the run. Each trace becomes one trajectory.

The conventions version is read per scope from its schema URL (see `semconv`), so attribute
names that moved between releases resolve to the same steps. Content attributes are read both
as JSON text (before v0.1.0) and as structured values (v0.1.0 and later).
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
from trajassert.adapters.loaders.semconv import (
    SemconvMapping,
    mapping,
    version_from_attributes,
    version_from_schema_url,
)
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
    bytes_value: str | None = Field(default=None, alias="bytesValue")
    array_value: dict[str, list["_AnyValue"]] | None = Field(default=None, alias="arrayValue")
    kvlist_value: dict[str, list["_KeyValue"]] | None = Field(default=None, alias="kvlistValue")

    def unwrap(self) -> Any:  # noqa: PLR0911 - one return per OTLP value kind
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
        if self.kvlist_value is not None:
            return {item.key: item.value.unwrap() for item in self.kvlist_value.get("values", [])}
        return self.bytes_value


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


_AnyValue.model_rebuild()


class _Scope(_Loose):
    name: str = ""


class _ScopeSpans(_Loose):
    scope: _Scope = Field(default_factory=_Scope)
    spans: list[_Span] = Field(default_factory=list[_Span])
    schema_url: str = Field(default="", alias="schemaUrl")


class _ResourceSpans(_Loose):
    scope_spans: list[_ScopeSpans] = Field(default_factory=list[_ScopeSpans], alias="scopeSpans")
    schema_url: str = Field(default="", alias="schemaUrl")


class _Export(_Loose):
    resource_spans: list[_ResourceSpans] = Field(alias="resourceSpans")


class _ScopedSpan:
    __slots__ = ("attrs", "scope", "semconv", "span")

    def __init__(self, span: _Span, scope: str, semconv: str | None) -> None:
        self.span = span
        self.scope = scope
        self.semconv = semconv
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
                semconv = version_from_schema_url(scoped.schema_url or resource.schema_url)
                spans.extend(_ScopedSpan(span, scoped.scope.name, semconv) for span in scoped.spans)
    return spans


def _final_answer(chat: _ScopedSpan, names: SemconvMapping) -> str | None:
    messages: Any = names.first(chat.attrs, names.output_messages)
    if isinstance(messages, str):
        try:
            messages = json.loads(messages)
        except json.JSONDecodeError:
            return None
    texts: list[str] = []
    for message in as_list(messages):
        item = as_dict(message)
        if item is not None:
            texts.extend(texts_of(item.get("parts"), key="content"))
    return "\n".join(texts) if texts else None


def _int(attrs: dict[str, Any], names: SemconvMapping, keys: tuple[str, ...]) -> int:
    value = names.first(attrs, keys)
    return int(value) if isinstance(value, int | float | str) and str(value).isdigit() else 0


def _trace_semconv(spans: list[_ScopedSpan], forced: str | None) -> str:
    """The version a trace follows: forced, else from a schema URL, else from its attributes."""
    if forced is not None:
        return mapping(forced).version
    declared = next((item.semconv for item in spans if item.semconv), None)
    return declared or version_from_attributes(item.attrs for item in spans)


def _root(ordered: list[_ScopedSpan], names: SemconvMapping) -> _ScopedSpan | None:
    agents = [item for item in ordered if item.operation == "invoke_agent"]
    flagged = [item for item in agents if names.first(item.attrs, names.root_agent) is True]
    return (flagged or agents or [None])[0]


def _trajectory(
    trace_id: str, spans: list[_ScopedSpan], info: RunInfo, semconv: str | None
) -> Trajectory:
    ordered = sorted(spans, key=lambda item: item.span.start)
    version = _trace_semconv(ordered, semconv)
    root = _root(ordered, mapping(version))
    steps: list[StepDraft] = []
    usage = UsageTotals()
    model = ""
    final: str | None = None
    for item in ordered:
        names = mapping(item.semconv or version)
        if item.operation == "chat":
            name = str(
                names.first(item.attrs, names.model)
                or item.span.name.partition(" ")[2].strip()
                or "unknown"
            )
            model = model or name
            usage.add(
                input_tokens=_int(item.attrs, names, names.input_tokens),
                output_tokens=_int(item.attrs, names, names.output_tokens),
                cached_tokens=_int(item.attrs, names, names.cached_tokens),
            )
            final = _final_answer(item, names) or final
            steps.append(StepDraft("llm_call", name, duration_ms=item.duration_ms))
        elif item.operation == "execute_tool":
            tool = str(
                names.first(item.attrs, names.tool_name)
                or item.span.name.partition(" ")[2].strip()
                or "unknown"
            )
            steps.append(
                StepDraft(
                    "tool_call",
                    tool,
                    arguments=parse_arguments(
                        names.first(item.attrs, names.tool_arguments), fmt=FORMAT, tool=tool
                    ),
                    result=parse_jsonish(names.first(item.attrs, names.tool_result)),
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


def load_otel_all(
    source: Source, *, task_id: str = "unknown", semconv: str | None = None
) -> list[Trajectory]:
    """One trajectory per trace found in the export, in order of first span."""
    by_trace = _by_trace(source)
    info = RunInfo(task_id=task_id)
    return [_trajectory(trace_id, spans, info, semconv) for trace_id, spans in by_trace.items()]


def otel_semconv_versions(source: Source) -> dict[str, str]:
    """The GenAI semconv version each trace in the export is read with, by trace id."""
    return {trace_id: _trace_semconv(spans, None) for trace_id, spans in _by_trace(source).items()}


def _pick_trace(by_trace: dict[str, list[_ScopedSpan]], trace_id: str | None) -> str:
    if trace_id is None:
        if len(by_trace) > 1:
            raise LoaderError(
                f"{FORMAT}: the export has {len(by_trace)} traces ({', '.join(by_trace)}); "
                "pass trace_id=... or use load_otel_all"
            )
        trace_id = next(iter(by_trace))
    if trace_id not in by_trace:
        raise LoaderError(f"{FORMAT}: trace {trace_id!r} is not in the export")
    return trace_id


def load_otel(  # noqa: PLR0913 - keyword-only options
    source: Source,
    *,
    trace_id: str | None = None,
    task_id: str = "unknown",
    run_id: str | None = None,
    cost_usd: float | None = None,
    semconv: str | None = None,
) -> Trajectory:
    """The trajectory of one trace. With several traces in the export, pass `trace_id`.

    The GenAI semconv version is detected from schema URLs, then attributes; pass `semconv`
    (for example `"0.1.0"`) to override the detection for spans that carry no schema URL.
    """
    info = RunInfo(task_id=task_id, run_id=run_id, cost_usd=cost_usd)
    by_trace = _by_trace(source)
    chosen = _pick_trace(by_trace, trace_id)
    return _trajectory(chosen, by_trace[chosen], info, semconv)
