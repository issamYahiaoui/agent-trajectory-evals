# Spec: agent-trajectory-evals

Read `STANDARDS.md` first; it applies to everything here.

## `agent-trajectory-evals` — 👣 Trail

**Pitch.** pytest assertions for what an agent did, not just what it said, with the score change posted on every pull request.

**Why it exists.** Every piece exists separately: trajectory evaluators tied to one vendor, a
span scorer with a CLI, evaluators inside one SDK. Nobody offers a tiny assertion layer over
OpenTelemetry spans with pytest ergonomics and an open pull-request score-diff Action. This
is not another evaluator suite.

**Stack.** Python library (package name `trajassert`), pytest plugin, GitHub Action.

**Scope.**
- Fluent assertions over a `Trajectory` (contract C1, owned and published here as JSON Schema): `called`, `never_called`, `called_before`, `max_steps`, `tool_args(where=...)`, `final_answer(contains=...)`, `cost_under`.
- Loaders: OpenTelemetry GenAI spans (v0.1.0 names), C1 JSON, and native run results from Pydantic AI, LangGraph, OpenAI Agents SDK and Claude Agent SDK.
- Optional judge behind a port. A judge only extracts facts; the score is computed in code.
- pytest plugin: `agent_run` fixture, terminal summary, JUnit, JSON score file, and a self-contained HTML report with each trajectory step by step and the failed assertion highlighted.
- Results also emitted as `gen_ai.evaluation.result` events (C5).
- GitHub Action: runs the suite, compares with the base branch's score file, posts one comment with the diff, fails beyond a threshold.

**Out of scope.** Hosted dashboard, dataset management, a library of built-in LLM judges.

**Acceptance.**
- Each assertion has passing and failing tests whose failure message names the offending step.
- Each loader is tested against a fixture recorded from the real format.
- The Action runs in this repo's CI on a sample agent.
- README compares honestly with `agentevals` (both projects of that name) and `pydantic-evals`.

**Milestones**
- [ ] M1 Trajectory model, JSON Schema, core assertions with readable failures, CI
- [ ] M2 Loaders: C1 JSON and OpenTelemetry GenAI spans, with fixtures
- [ ] M3 Native loaders for four SDKs; judge port with fake
- [ ] M4 pytest plugin, score file, HTML report
- [ ] M5 GitHub Action with pull-request score diff, demonstrated on a sample agent
- [ ] M6 README, logo and banner, ADRs, comparison section
