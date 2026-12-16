# Fixture recorders

The loader fixtures in `tests/fixtures/` were recorded by running each real SDK with a scripted
fake model, so they are the exact output format of that SDK version. They are not part of the
package and need the SDKs installed:

```sh
uv venv .rec && uv pip install -p .rec pydantic-ai-slim langgraph langchain-core openai-agents \
    claude-agent-sdk opentelemetry-sdk opentelemetry-exporter-otlp-proto-common
.rec/bin/python rec_pydantic_ai.py   > ../../tests/fixtures/pydantic_ai.messages.json
.rec/bin/python rec_otel.py          > ../../tests/fixtures/otel.otlp.json
.rec/bin/python rec_otel_semconv.py 0.1.0 > ../../tests/fixtures/otel.v0.1.0.otlp.json
.rec/bin/python rec_otel_semconv.py 0.2.0 > ../../tests/fixtures/otel.v0.2.0.otlp.json
.rec/bin/python rec_langgraph.py     > ../../tests/fixtures/langgraph.messages.json
.rec/bin/python rec_openai_agents.py state > ../../tests/fixtures/openai_agents.state.json
# Claude Agent SDK: run its bundled CLI against a local fake Messages API
.rec/bin/python fake_anthropic.py 8765 server.log &
.rec/bin/python rec_claude.py http://127.0.0.1:8765 ../../tests/fixtures/claude_agent_sdk.stream.jsonl
```

Versions used for the committed fixtures: pydantic-ai-slim 2.77.0, langgraph 1.2.24,
langchain-core 1.8.5, openai-agents 0.26.1, claude-agent-sdk 0.2.189, opentelemetry-sdk 1.45.3.
The Claude fixture's `cwd` was replaced with `/work`.

The GenAI semconv fixtures: `otel.otlp.json` is Pydantic AI's own output (no schema URL,
content as JSON text, the core 1.x names). No framework emits the schema URL of the standalone
conventions yet, so `rec_otel_semconv.py` runs the same plan and tools and emits the spans
through the OpenTelemetry SDK with the names and value types of v0.1.0 or of the unreleased
0.2.0 (opentelemetry-sdk 1.46.1). Replace them with framework recordings once one exists.
