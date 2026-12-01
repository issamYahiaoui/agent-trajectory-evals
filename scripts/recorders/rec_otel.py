import json
import os

os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
from google.protobuf.json_format import MessageToDict
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai.models.instrumented import InstrumentationSettings

exp = InMemorySpanExporter()
tp = TracerProvider()
tp.add_span_processor(SimpleSpanProcessor(exp))
import rec_pydantic_ai as m

m.agent.instrument = InstrumentationSettings(tracer_provider=tp, include_content=True)
m.agent.run_sync("My order A-1042 arrived damaged, please refund it.")
print(json.dumps(MessageToDict(encode_spans(exp.get_finished_spans())), indent=2))
