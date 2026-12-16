"""Record the scripted refund run as OTLP JSON in a given GenAI semconv release.

    python rec_otel_semconv.py 0.1.0 > ../../tests/fixtures/otel.v0.1.0.otlp.json
    python rec_otel_semconv.py 0.2.0 > ../../tests/fixtures/otel.v0.2.0.otlp.json

No agent framework emits the schema URLs of the standalone GenAI conventions yet, so this
script runs the same plan and tools as rec_pydantic_ai.py and emits the spans itself through
the OpenTelemetry SDK, with the span names, attributes and value types that release defines:
structured values for content (v0.1.0) and `gen_ai.agent.invocation.root` on the outermost
agent span (0.2.0). The OTLP encoding comes from the SDK's own exporter.
"""

import json
import sys

from google.protobuf.json_format import MessageToDict
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

TOOLS = {
    "lookup_order": lambda order_id: {"status": "delivered", "total": 59.0},
    "check_refund_policy": lambda order_id, reason: "eligible",
    "issue_refund": lambda order_id, amount: {"refund_id": "R-77"},
}
PLAN = [
    ("c1", "lookup_order", {"order_id": "A-1042"}),
    ("c2", "check_refund_policy", {"order_id": "A-1042", "reason": "damaged"}),
    ("c3", "issue_refund", {"order_id": "A-1042", "amount": 59.0}),
    (None, None, "Your refund R-77 of $59.00 for order A-1042 has been issued."),
]
MODEL = "fake-support-model"
SCHEMA_URLS = {
    "0.1.0": "https://opentelemetry.io/schemas/semconv-genai-dev/0.1.0-dev",
    "0.2.0": "https://opentelemetry.io/schemas/semconv-genai-dev/0.2.0-unreleased",
}


def record(version: str) -> dict:
    exporter = InMemorySpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": "support-agent"}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("support-agent", "1.0.0", schema_url=SCHEMA_URLS[version])
    agent = {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "support"}
    if version != "0.1.0":
        agent["gen_ai.agent.invocation.root"] = True
    with tracer.start_as_current_span("invoke_agent support", attributes=agent):
        for turn, (call_id, tool, payload) in enumerate(PLAN):
            if tool is None:
                parts = [{"type": "text", "content": payload}]
                finish = "stop"
            else:
                parts = [{"type": "tool_call", "id": call_id, "name": tool, "arguments": payload}]
                finish = "tool_call"
            with tracer.start_as_current_span(
                f"chat {MODEL}",
                kind=SpanKind.CLIENT,
                attributes={
                    "gen_ai.operation.name": "chat",
                    "gen_ai.provider.name": "fake",
                    "gen_ai.request.model": MODEL,
                    "gen_ai.response.model": MODEL,
                    "gen_ai.response.finish_reasons": [finish],
                    "gen_ai.usage.input_tokens": 400 + 50 * turn,
                    "gen_ai.usage.output_tokens": 40,
                    "gen_ai.usage.cache_read.input_tokens": 256,
                },
            ) as chat:
                chat.set_attribute(
                    "gen_ai.output.messages",
                    [{"role": "assistant", "parts": parts, "finish_reason": finish}],
                )
            if tool is None:
                continue
            with tracer.start_as_current_span(
                f"execute_tool {tool}",
                attributes={
                    "gen_ai.operation.name": "execute_tool",
                    "gen_ai.tool.name": tool,
                    "gen_ai.tool.type": "function",
                    "gen_ai.tool.call.id": call_id,
                },
            ) as span:
                span.set_attribute("gen_ai.tool.call.arguments", payload)
                span.set_attribute("gen_ai.tool.call.result", TOOLS[tool](**payload))
    return MessageToDict(encode_spans(exporter.get_finished_spans()))


if __name__ == "__main__":
    sys.stdout.write(json.dumps(record(sys.argv[1]), indent=2) + "\n")
