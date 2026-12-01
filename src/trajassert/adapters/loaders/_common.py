"""Shared plumbing for loaders: reading input, step drafts, and the final Trajectory build."""

import json
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from trajassert.adapters.loaders._json import as_dict, as_list, is_list
from trajassert.domain.trajectory import (
    SCHEMA_VERSION,
    JsonValue,
    Step,
    StepType,
    StopReason,
    Trajectory,
    Usage,
)

type Source = str | bytes | os.PathLike[str] | Any


class LoaderError(ValueError):
    """The input could not be read as the requested format. The message says why."""


def read_json(source: Source, *, fmt: str) -> Any:
    """Parse a path, JSON text, or an already-parsed object.

    A `Path` is read from disk; `str` and `bytes` are JSON text; anything else is returned as
    is, so callers can pass the parsed output of an SDK directly.
    """
    if isinstance(source, os.PathLike):
        source = Path(cast(os.PathLike[str], source)).read_bytes()
    if isinstance(source, str | bytes):
        try:
            return json.loads(source)
        except json.JSONDecodeError as error:
            raise LoaderError(f"{fmt}: input is not valid JSON ({error})") from error
    return source


def read_json_lines(source: Source, *, fmt: str) -> list[Any]:
    """Like `read_json`, for formats written one JSON document per line."""
    if isinstance(source, os.PathLike):
        source = Path(cast(os.PathLike[str], source)).read_bytes()
    if isinstance(source, bytes):
        source = source.decode("utf-8")
    if isinstance(source, str):
        try:
            whole: Any = json.loads(source)
        except json.JSONDecodeError:
            whole = None
        if is_list(whole):
            return as_list(whole)
        if whole is not None:
            return [whole]
        stripped = source.strip()
        lines: list[Any] = []
        for number, line in enumerate(stripped.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                lines.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise LoaderError(f"{fmt}: line {number} is not valid JSON ({error})") from error
        return lines
    if isinstance(source, dict):
        return [source]
    return list(cast(Iterable[Any], source))


def parse_jsonish(value: Any) -> JsonValue:
    """Tool results often arrive as JSON text; decode it when it is, keep the text otherwise."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in ("{", "["):
            try:
                decoded: JsonValue = json.loads(text)
            except json.JSONDecodeError:
                return value
            return decoded
        return value
    return value


def parse_arguments(value: Any, *, fmt: str, tool: str) -> dict[str, Any]:
    """Tool arguments as a dict, from a dict or a JSON object string."""
    if value is None or value == "":
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as error:
            raise LoaderError(
                f"{fmt}: arguments of tool {tool!r} are not valid JSON ({error})"
            ) from error
    arguments = as_dict(value)
    if arguments is None:
        raise LoaderError(f"{fmt}: arguments of tool {tool!r} are not a JSON object")
    return arguments


@dataclass(slots=True)
class StepDraft:
    """A step under construction. Results arrive after calls, so drafts stay mutable."""

    type: StepType
    name: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])
    result: JsonValue = None
    error: str | None = None
    duration_ms: float = 0


@dataclass(slots=True)
class UsageTotals:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, *, input_tokens: int = 0, output_tokens: int = 0, cached_tokens: int = 0) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cached_tokens += cached_tokens


@dataclass(frozen=True, slots=True)
class RunInfo:
    """Metadata a caller can supply when the source format does not carry it."""

    task_id: str = "unknown"
    run_id: str | None = None
    model: str | None = None
    cost_usd: float | None = None


def build_trajectory(  # noqa: PLR0913 - keyword-only, one per C1 field
    *,
    steps: Iterable[StepDraft],
    info: RunInfo,
    run_id: str,
    harness: str,
    model: str,
    final_answer: str | None,
    stop_reason: StopReason,
    usage: UsageTotals,
    duration_ms: float,
) -> Trajectory:
    cost = info.cost_usd if info.cost_usd is not None else usage.cost_usd
    return Trajectory(
        schema_version=SCHEMA_VERSION,
        run_id=info.run_id or run_id,
        task_id=info.task_id,
        harness=harness,
        model=info.model or model,
        steps=[
            Step(
                index=index,
                type=draft.type,
                name=draft.name,
                arguments=draft.arguments,
                result=draft.result,
                error=draft.error,
                duration_ms=max(draft.duration_ms, 0),
            )
            for index, draft in enumerate(steps)
        ],
        final_answer=final_answer,
        stop_reason=stop_reason,
        usage=Usage(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_tokens=usage.cached_tokens,
            cost_usd=cost,
        ),
        duration_ms=max(duration_ms, 0),
    )
