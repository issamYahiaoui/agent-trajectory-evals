"""The span loader reads each GenAI semantic conventions release through one mapping table.

Fixtures: `otel.otlp.json` was recorded from Pydantic AI (JSON text content, no schema URL);
`otel.v0.1.0.otlp.json` and `otel.v0.2.0.otlp.json` carry the schema URL and value types of
those releases (scripts/recorders/rec_otel_semconv.py). All describe the same refund run.
"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from trajassert import expect, load, load_otel, otel_semconv_versions
from trajassert.adapters.loaders import detect_format
from trajassert.adapters.loaders.semconv import (
    MAPPINGS,
    PINNED,
    mapping,
    version_from_attributes,
    version_from_schema_url,
)

FIXTURES = Path(__file__).parent / "fixtures"
BY_VERSION = {
    "1.41.0": "otel.otlp.json",
    "0.1.0": "otel.v0.1.0.otlp.json",
    "0.2.0": "otel.v0.2.0.otlp.json",
}
TOOLS = ["lookup_order", "check_refund_policy", "issue_refund"]
_ROOT = "gen_ai.agent.invocation.root"
_MODEL = "gen_ai.response.model"
ANSWER = "Your refund R-77 of $59.00 for order A-1042 has been issued."


def _export(version: str) -> dict[str, Any]:
    return json.loads((FIXTURES / BY_VERSION[version]).read_text(encoding="utf-8"))


def _spans(export: dict[str, Any]) -> list[dict[str, Any]]:
    return export["resourceSpans"][0]["scopeSpans"][0]["spans"]


def _attr(span: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next((a for a in span["attributes"] if a["key"] == key), None)


@pytest.mark.parametrize("version", sorted(BY_VERSION))
def test_each_release_loads_to_the_same_run(version: str) -> None:
    path = FIXTURES / BY_VERSION[version]
    assert detect_format(json.loads(path.read_text(encoding="utf-8"))) == "otel"
    run = load(path)
    assert [s.name for s in run.tool_calls] == TOOLS
    assert [s.type for s in run.steps] == ["llm_call", "tool_call"] * 3 + ["llm_call"]
    assert run.steps[0].name == "fake-support-model"
    assert run.steps[1].arguments == {"order_id": "A-1042"}
    assert run.steps[1].result == {"status": "delivered", "total": 59.0}
    assert run.steps[3].result == "eligible"
    assert run.steps[5].arguments == {"order_id": "A-1042", "amount": 59.0}
    assert run.final_answer == ANSWER
    assert (run.usage.input_tokens, run.usage.output_tokens) == (1900, 160)
    assert run.usage.cached_tokens == 1024
    expect(run).called_in_order(TOOLS).max_steps(7)


@pytest.mark.parametrize("version", sorted(BY_VERSION))
def test_version_is_read_from_the_export(version: str) -> None:
    export = _export(version)
    assert set(otel_semconv_versions(export).values()) == {version}


@pytest.mark.parametrize(
    ("url", "version"),
    [
        ("https://opentelemetry.io/schemas/semconv-genai-dev/0.1.0-dev", "0.1.0"),
        ("https://opentelemetry.io/schemas/semconv-genai-dev/0.2.0-unreleased", "0.2.0"),
        ("https://opentelemetry.io/schemas/semconv-genai/0.2.0", "0.2.0"),
        ("https://opentelemetry.io/schemas/semconv-genai-dev/0.2.3-dev/", "0.2.0"),
        ("https://opentelemetry.io/schemas/semconv-genai-dev/0.9.0-dev", "0.2.0"),
        ("https://opentelemetry.io/schemas/semconv-genai-dev/0.0.1-dev", "0.1.0"),
        ("https://opentelemetry.io/schemas/1.26.0", "1.26.0"),
        ("https://opentelemetry.io/schemas/1.27.0", "1.41.0"),
        ("https://opentelemetry.io/schemas/1.37.0", "1.41.0"),
        ("https://opentelemetry.io/schemas/1.45.0", "1.41.0"),
        ("https://example.com/my-schema", None),
        ("", None),
        (None, None),
    ],
)
def test_version_from_schema_url(url: str | None, version: str | None) -> None:
    assert version_from_schema_url(url) == version


def test_version_from_attributes() -> None:
    assert version_from_attributes([{"gen_ai.usage.prompt_tokens": 3}]) == "1.26.0"
    assert version_from_attributes([{"gen_ai.tool.call.arguments": "{}"}]) == "1.41.0"
    assert version_from_attributes([{"gen_ai.tool.call.arguments": {}}]) == PINNED
    assert version_from_attributes([]) == PINNED


def test_every_mapping_names_its_version() -> None:
    assert all(mapping(name).version == name for name in MAPPINGS)
    known = r"unknown GenAI semconv version '9\.9\.9'; known: 0\.1\.0, 0\.2\.0"
    with pytest.raises(ValueError, match=known):
        mapping("9.9.9")


def test_prompt_and_completion_tokens_before_1_27() -> None:
    export = _export("1.41.0")
    renamed = {
        "gen_ai.usage.input_tokens": "gen_ai.usage.prompt_tokens",
        "gen_ai.usage.output_tokens": "gen_ai.usage.completion_tokens",
    }
    for span in _spans(export):
        for attribute in span["attributes"]:
            attribute["key"] = renamed.get(attribute["key"], attribute["key"])
    assert set(otel_semconv_versions(export).values()) == {"1.26.0"}
    run = load_otel(export)
    assert (run.usage.input_tokens, run.usage.output_tokens) == (1900, 160)

    export["resourceSpans"][0]["schemaUrl"] = "https://opentelemetry.io/schemas/1.26.0"
    assert load_otel(export).usage.output_tokens == 160


def test_scope_schema_url_wins_over_resource() -> None:
    export = _export("0.2.0")
    export["resourceSpans"][0]["schemaUrl"] = "https://opentelemetry.io/schemas/1.37.0"
    assert set(otel_semconv_versions(export).values()) == {"0.2.0"}
    del export["resourceSpans"][0]["scopeSpans"][0]["schemaUrl"]
    assert set(otel_semconv_versions(export).values()) == {"1.41.0"}


def test_forced_version_applies_to_spans_without_a_schema_url() -> None:
    export = _export("1.41.0")
    assert load_otel(export, semconv="0.1.0").usage.output_tokens == 160
    with pytest.raises(ValueError, match="unknown GenAI semconv version"):
        load_otel(export, semconv="2.0.0")


def test_root_agent_flag_picks_the_outermost_invocation() -> None:
    export = _export("0.2.0")
    spans = _spans(export)
    root = next(s for s in spans if s["name"].startswith("invoke_agent"))
    early = copy.deepcopy(root)
    early["spanId"] = "early"
    early["name"] = "invoke_agent warmup"
    early["attributes"] = [a for a in early["attributes"] if a["key"] != _ROOT]
    early["startTimeUnixNano"] = str(int(root["startTimeUnixNano"]) - 5_000_000_000)
    early["endTimeUnixNano"] = str(int(root["startTimeUnixNano"]) - 4_000_000_000)
    spans.append(early)
    run = load_otel(export)
    expected = (int(root["endTimeUnixNano"]) - int(root["startTimeUnixNano"])) / 1e6
    assert run.duration_ms == pytest.approx(expected)

    # The same export read as v0.1.0, which has no such flag, takes the first agent span.
    export["resourceSpans"][0]["scopeSpans"][0]["schemaUrl"] = (
        "https://opentelemetry.io/schemas/semconv-genai-dev/0.1.0-dev"
    )
    assert load_otel(export).duration_ms == pytest.approx(1000.0)


def test_failed_tool_keeps_its_result_in_0_2_0() -> None:
    export = _export("0.2.0")
    tool = next(s for s in _spans(export) if s["name"] == "execute_tool issue_refund")
    tool["status"] = {"code": "STATUS_CODE_ERROR"}
    tool["attributes"].append({"key": "error.type", "value": {"stringValue": "RefundDenied"}})
    result = _attr(tool, "gen_ai.tool.call.result")
    assert result is not None
    result["value"] = {
        "kvlistValue": {"values": [{"key": "error", "value": {"stringValue": "over limit"}}]}
    }
    run = load_otel(export)
    step = run.calls_to("issue_refund")[0]
    assert step.error == "RefundDenied"
    assert step.result == {"error": "over limit"}


def test_structured_values_of_every_kind() -> None:
    export = _export("0.1.0")
    tool = next(s for s in _spans(export) if s["name"] == "execute_tool lookup_order")
    result = _attr(tool, "gen_ai.tool.call.result")
    assert result is not None
    result["value"] = {"bytesValue": "AAE="}
    chat = next(s for s in _spans(export) if s["name"].startswith("chat"))
    chat["name"] = "chat"
    chat["attributes"] = [
        a for a in chat["attributes"] if a["key"] not in {"gen_ai.request.model", _MODEL}
    ]
    run = load_otel(export)
    assert run.steps[1].result == "AAE="
    assert run.steps[0].name == "unknown"
    assert run.model == "unknown"


def test_tool_span_without_a_name() -> None:
    export = _export("0.1.0")
    tool = next(s for s in _spans(export) if s["name"] == "execute_tool lookup_order")
    tool["name"] = "execute_tool"
    tool["attributes"] = [a for a in tool["attributes"] if a["key"] != "gen_ai.tool.name"]
    assert load_otel(export).steps[1].name == "unknown"
