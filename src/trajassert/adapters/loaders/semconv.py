"""Which GenAI semantic conventions an OTLP export follows, and the attribute names of each.

The GenAI conventions are experimental and move between releases. Until v1.41.0 they lived in
the core `semantic-conventions` repository; from v0.1.0 they are released on their own, with a
schema URL of the form `https://opentelemetry.io/schemas/semconv-genai-dev/0.1.0-dev`.

The span loader reads the version from the `schemaUrl` of each scope (or of its resource) and
looks up the attribute names in `MAPPINGS`. Exports without a schema URL are classified by the
attributes they carry. Supporting a new release is one new row in `MAPPINGS`.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

PINNED = "0.1.0"
"""The release the rest of this package is written against (events, docs)."""

_GENAI_URL = re.compile(r"/schemas/semconv-genai(?:-dev)?/(\d+)\.(\d+)\.(\d+)(?:-[a-z]+)?/?$")
_CORE_URL = re.compile(r"/schemas/(\d+)\.(\d+)\.(\d+)/?$")
_LEGACY_TOKENS = "gen_ai.usage.prompt_tokens"


@dataclass(frozen=True, slots=True)
class SemconvMapping:
    """Attribute names the loader reads, for one release of the conventions.

    Each field lists candidate keys, first match wins.
    """

    version: str
    source: str
    input_tokens: tuple[str, ...] = ("gen_ai.usage.input_tokens",)
    output_tokens: tuple[str, ...] = ("gen_ai.usage.output_tokens",)
    cached_tokens: tuple[str, ...] = ("gen_ai.usage.cache_read.input_tokens",)
    model: tuple[str, ...] = ("gen_ai.request.model", "gen_ai.response.model")
    tool_name: tuple[str, ...] = ("gen_ai.tool.name",)
    tool_arguments: tuple[str, ...] = ("gen_ai.tool.call.arguments",)
    tool_result: tuple[str, ...] = ("gen_ai.tool.call.result",)
    output_messages: tuple[str, ...] = ("gen_ai.output.messages",)
    root_agent: tuple[str, ...] = ()
    """A boolean attribute that marks the outermost `invoke_agent` span, when defined."""

    def first(self, attrs: Mapping[str, Any], field: tuple[str, ...]) -> Any:
        for key in field:
            value = attrs.get(key)
            if value is not None and value != "":
                return value
        return None


MAPPINGS: dict[str, SemconvMapping] = {
    "1.26.0": SemconvMapping(
        version="1.26.0",
        source="semantic-conventions 1.26.0 and earlier (prompt and completion tokens)",
        input_tokens=("gen_ai.usage.prompt_tokens", "gen_ai.usage.input_tokens"),
        output_tokens=("gen_ai.usage.completion_tokens", "gen_ai.usage.output_tokens"),
    ),
    "1.41.0": SemconvMapping(
        version="1.41.0",
        source="semantic-conventions 1.27.0 to 1.41.0 (content as JSON text)",
    ),
    "0.1.0": SemconvMapping(
        version="0.1.0",
        source="semantic-conventions-genai v0.1.0 (content as structured values)",
    ),
    "0.2.0": SemconvMapping(
        version="0.2.0",
        source="semantic-conventions-genai 0.2.0, unreleased (adds the root agent flag)",
        root_agent=("gen_ai.agent.invocation.root",),
    ),
}

_CORE_TOKENS_RENAMED = (1, 27)


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _genai(major: int, minor: int, patch: int) -> str:
    """The newest known release at or below the given one; older ones read as v0.1.0."""
    wanted = (major, minor, patch)
    known = sorted((v for v in MAPPINGS if _key(v)[0] == 0), key=_key)
    eligible = [v for v in known if _key(v) <= wanted]
    return eligible[-1] if eligible else known[0]


def version_from_schema_url(url: str | None) -> str | None:
    """The mapping version for a schema URL, or `None` when the URL names no GenAI release."""
    if not url:
        return None
    match = _GENAI_URL.search(url)
    if match:
        major, minor, patch = (int(group) for group in match.groups())
        return _genai(major, minor, patch)
    match = _CORE_URL.search(url)
    if match:
        # Core releases after 1.41.0 no longer define GenAI attributes; an instrumentation that
        # still names one in its schema URL uses the attribute names of 1.41.0.
        core = (int(match.group(1)), int(match.group(2)))
        return "1.26.0" if core < _CORE_TOKENS_RENAMED else "1.41.0"
    return None


def version_from_attributes(attribute_sets: Iterable[Mapping[str, Any]]) -> str:
    """Classify an export without a schema URL by the attributes it carries."""
    content_as_text = False
    for attrs in attribute_sets:
        if _LEGACY_TOKENS in attrs:
            return "1.26.0"
        content = attrs.get("gen_ai.output.messages", attrs.get("gen_ai.tool.call.arguments"))
        if isinstance(content, str):
            content_as_text = True
    return "1.41.0" if content_as_text else PINNED


def mapping(version: str) -> SemconvMapping:
    """The mapping for a version name (`"0.1.0"`, `"0.2.0"`, `"1.41.0"`, `"1.26.0"`)."""
    try:
        return MAPPINGS[version]
    except KeyError:
        known = ", ".join(sorted(MAPPINGS, key=_key))
        raise ValueError(f"unknown GenAI semconv version {version!r}; known: {known}") from None
