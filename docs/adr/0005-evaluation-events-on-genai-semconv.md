# 5. Results as gen_ai.evaluation.result events, GenAI semconv v0.1.0

Status: accepted (M4); updated when the span loader learned to read several releases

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
- When the conventions move past v0.1.0, the event attributes change in one place, with a new
  ADR.

## Update: reading more than one release of the conventions

Recorded traces outlive the release they were written with, and instrumentations adopt new
releases at different times, so the span loader reads several releases while the events stay
pinned to v0.1.0.

- The version comes from the `schemaUrl` of each scope, or of its resource:
  `.../schemas/semconv-genai-dev/X.Y.Z-dev` (and `-unreleased`) names a release of the
  standalone conventions; `.../schemas/1.N.0` names the core conventions they were part of
  until 1.41.0. Without a schema URL the attributes decide: `gen_ai.usage.prompt_tokens` means
  core 1.26 or earlier, content as JSON text means the core era, anything else is read as
  v0.1.0. `load_otel(..., semconv="0.1.0")` overrides the guess.
- One mapping table (`trajassert.adapters.loaders.semconv.MAPPINGS`) lists the attribute names
  per release: core 1.26.0 (prompt and completion tokens), core 1.41.0, v0.1.0 (content as
  structured values, read from OTLP `kvlistValue` and `arrayValue` as well as from JSON text)
  and 0.2.0, the next release, from the conventions' main branch while it is unreleased (the
  `gen_ai.agent.invocation.root` flag picks the outermost agent span; a failed tool keeps its
  result). A release newer than the newest row is read with that row.
- Each row has a fixture in `tests/fixtures/` that loads to the same steps, tokens and answer.
  The core-era fixture is recorded from Pydantic AI. No framework emits the standalone
  conventions' schema URLs yet, so the v0.1.0 and 0.2.0 fixtures are emitted through the
  OpenTelemetry SDK by `scripts/recorders/rec_otel_semconv.py`, with that release's names and
  value types; they should be replaced by framework recordings once one exists.
- Adding a release is a new row, a recorded fixture and an entry in the fixture table of
  `tests/test_semconv.py`. When 0.2.0 is published, its row is checked against the release
  notes.
