"""Loaders turn what an agent SDK or tracer recorded into a C1 `Trajectory`.

Each loader takes a `Path` (read from disk), JSON text (`str` or `bytes`), or the
already-parsed object, and raises `LoaderError` with the reason when the input does not fit.
`load(path)` picks the loader from the file's shape.
"""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from trajassert.adapters.loaders._common import LoaderError
from trajassert.adapters.loaders._json import as_dict, as_list
from trajassert.adapters.loaders.c1 import load_c1, load_c1_lines
from trajassert.adapters.loaders.claude_agent_sdk import load_claude_agent_sdk
from trajassert.adapters.loaders.langgraph import load_langgraph
from trajassert.adapters.loaders.openai_agents import load_openai_agents
from trajassert.adapters.loaders.otel import load_otel, load_otel_all, otel_semconv_versions
from trajassert.adapters.loaders.pydantic_ai import load_pydantic_ai
from trajassert.domain.trajectory import Trajectory

type Format = Literal["c1", "otel", "pydantic_ai", "langgraph", "openai_agents", "claude_agent_sdk"]

LOADERS: dict[str, Callable[[Any], Trajectory]] = {
    "c1": load_c1,
    "otel": load_otel,
    "pydantic_ai": load_pydantic_ai,
    "langgraph": load_langgraph,
    "openai_agents": load_openai_agents,
    "claude_agent_sdk": load_claude_agent_sdk,
}

_CLAUDE_LINE_TYPES = {"system", "assistant", "user", "result", "stream_event", "rate_limit_event"}


def detect_format(document: Any) -> Format:  # noqa: PLR0911 - one return per format
    """Name the format of a parsed document (or the first line of a JSON Lines file)."""
    found = as_dict(document)
    if found is not None:
        keys = set(found)
        if "schema_version" in keys and "steps" in keys:
            return "c1"
        if "resourceSpans" in keys:
            return "otel"
        if "model_responses" in keys:
            return "openai_agents"
        if found.get("type") in _CLAUDE_LINE_TYPES or "session_id" in keys:
            return "claude_agent_sdk"
    items = as_list(document)
    if items:
        first = as_dict(items[0])
        if first is not None:
            if first.get("kind") in ("request", "response") and "parts" in first:
                return "pydantic_ai"
            if "data" in first and first.get("type") in ("human", "ai", "system", "tool"):
                return "langgraph"
            if "role" in first or first.get("type") in ("function_call", "message"):
                return "openai_agents"
        return detect_format(items[0])
    raise LoaderError("could not tell the format of this document; pass format=...")


def _first_document(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        try:
            return json.loads(first_line)
        except json.JSONDecodeError as error:
            raise LoaderError(f"not JSON or JSON Lines ({error})") from error


def detect_text_format(text: str) -> Format:
    """Name the format of JSON or JSON Lines text."""
    return detect_format(_first_document(text))


def load_text(text: str, *, format: Format | None = None) -> Trajectory:
    """Load one trajectory from JSON or JSON Lines text, detecting its format unless given."""
    return LOADERS[format or detect_text_format(text)](text)


def load(path: str | os.PathLike[str], *, format: Format | None = None) -> Trajectory:
    """Load one trajectory from a file, detecting its format unless `format` is given."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        return load_text(text, format=format)
    except LoaderError as error:
        raise LoaderError(f"{path}: {error}") from error


__all__ = [
    "LOADERS",
    "Format",
    "LoaderError",
    "detect_format",
    "detect_text_format",
    "load",
    "load_c1",
    "load_c1_lines",
    "load_claude_agent_sdk",
    "load_langgraph",
    "load_openai_agents",
    "load_otel",
    "load_otel_all",
    "load_pydantic_ai",
    "load_text",
    "otel_semconv_versions",
]
