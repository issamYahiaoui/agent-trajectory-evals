# 1. The Pydantic model is the source of truth for contract C1

Status: accepted (M1)

## Context

`trajassert` owns contract C1, the Trajectory JSON that sibling repos produce. The contract has
to exist in two forms: a Python type the assertions run against, and a JSON Schema other
languages can validate against. Kept by hand, the two drift.

The standards keep frameworks out of `domain`. Pydantic is a validation library, not a
framework: it does no I/O and pulls in no SDK.

## Decision

- `trajassert.domain.trajectory.Trajectory` (Pydantic v2) defines C1.
- `schema/trajectory.v1.schema.json` (JSON Schema draft 2020-12) is generated from it with
  `make schema`, and a test fails when the committed file is stale.
- The schema is strict: `additionalProperties: false`, `schema_version` fixed to `"1"`,
  step indexes numbered from 0 in order. A producer that adds a field gets an error, not a
  silently ignored value. Any new field means a new schema version.
- Step `type` is `tool_call` or `llm_call`. These map one to one to the GenAI spans
  `execute_tool {tool}` and `chat {model}`; `invoke_agent` spans bound the run itself.
- `final_answer` may be `null` (a run that timed out has none). C1 in `STANDARDS.md` shows a
  string; null is the only widening.
- Checks are pure functions returning a `CheckResult`; the fluent `expect(...)` API raises
  on top of them. Scoring (M4) reuses the same results without re-running anything.

## Consequences

- One edit updates both the Python type and the schema; CI catches a forgotten `make schema`.
- Pydantic is the library's only runtime dependency.
- Strictness makes producers fix typos early, at the cost of a version bump for any new field.
