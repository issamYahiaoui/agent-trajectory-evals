# 2. Loaders read what an SDK recorded, not the SDK's live objects

Status: accepted (M2, M3)

## Context

Trail has to turn six formats into a C1 trajectory: C1 itself, OpenTelemetry GenAI spans, and
the run results of Pydantic AI, LangGraph, the OpenAI Agents SDK and the Claude Agent SDK.
Importing those SDKs would make each one a dependency of a small assertion library, and their
Python objects change between minor versions faster than their serialized forms do.

## Decision

- Each format is an **adapter** in `trajassert.adapters.loaders`, reading the serialized
  output the SDK already offers: `all_messages_json()` (Pydantic AI), `messages_to_dict()`
  (LangChain/LangGraph), `RunState.to_json()` or `to_input_list()` (OpenAI Agents SDK), the
  CLI's stream-json lines or the SDK's message dataclasses (Claude Agent SDK), and OTLP JSON.
- Each external shape is described by small Pydantic models with `extra="ignore"`, so unknown
  fields are tolerated and a missing required field is a `LoaderError` that names the format.
- A **registry** (`LOADERS`) maps format names to loaders; `load(path)` detects the format from
  the document's shape. Detection is a convenience; every loader can be called directly.
- Fixtures are **recorded**, never hand-written: `scripts/recorders/` runs each real SDK with a
  scripted fake model (the Claude fixture comes from the bundled CLI talking to a local fake
  Messages API). All six fixtures describe the same run and must load to the same steps.

## Consequences

- No SDK is a runtime dependency; `pydantic`, `pydantic-settings` and `pytest` are the only ones.
- When an SDK changes its format, re-running its recorder shows the break in one test.
- Some SDKs do not record everything C1 has: the OpenAI Agents SDK keeps no model name, and
  only OTel and Claude record durations. Loaders take `model=`, `cost_usd=` and `task_id=`
  for what the source does not carry, and leave the rest at zero rather than invent it.
