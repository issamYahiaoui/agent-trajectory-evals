# 5. Results as gen_ai.evaluation.result events, GenAI semconv v0.1.0

Status: accepted (M4)

## Context

Contract C5 asks every repo to emit eval results as `gen_ai.evaluation.result` events with
the git commit attached, on the OpenTelemetry GenAI semantic conventions pinned to release
v0.1.0 of `open-telemetry/semantic-conventions-genai`. Those conventions are experimental.

## Decision

- Pinned version: **GenAI semantic conventions v0.1.0** (`SEMCONV_VERSION` in
  `trajassert.adapters.telemetry`). The span loader reads `chat`, `execute_tool` and
  `invoke_agent` operations and the `gen_ai.*` attributes of that release. The attribute
  names were taken from the `opentelemetry-semantic-conventions` 0.66b3 package
  (`gen_ai_attributes.py`), because the conventions repository could not be read from the
  build environment.
- `pytest --trail-otel` emits one event per check (`gen_ai.evaluation.name`,
  `gen_ai.evaluation.score.value` 1 or 0, `gen_ai.evaluation.score.label` pass or fail) and
  one suite event, each with `vcs.ref.head.revision`. Export is OTLP/HTTP configured by the
  standard `OTEL_EXPORTER_OTLP_*` variables, from the optional `otel` extra.
- Telemetry is **off by default**. Check messages can quote tool arguments and final answers,
  so `gen_ai.evaluation.explanation` is only sent with `--trail-otel-content`.

## Consequences

- Grafana (the `obs` compose profile) shows the score per commit beside latency and cost.
- When the conventions move past v0.1.0, the loader and the event attributes change together,
  in one place each, with a new ADR.
