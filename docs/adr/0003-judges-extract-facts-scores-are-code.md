# 3. A judge extracts facts; the score is computed in code

Status: accepted (M3)

## Context

Some expectations cannot be checked structurally ("did the agent give the customer a ticket
number?"). LLM judges that return a score are hard to trust: the number moves with the
prompt, and a failure does not say what was wrong.

## Decision

- `Judge` is a **port** (`trajassert.application.ports`) with one method,
  `extract(trajectory, questions) -> list[Fact]`. A `Fact` is a yes/no answer with the step
  that supports it and a short quote. Judges never return scores.
- `expect(run, judge=...).fact(key, question, expected=True)` turns the fact into a pass or
  fail in `domain.checks.fact`, with the judge's evidence step as the offending step.
- Two **adapters**: `FakeJudge` (fixed answers or functions of the trajectory, used in CI and
  the sample agent) and `OpenAICompatibleJudge`, which calls any `/chat/completions` endpoint
  with structured output and validates the answer with Pydantic. Its base URL, key and model
  come from `TRAIL_JUDGE_*` settings (contract C4), and it uses the standard library for HTTP.
- No library of built-in judges ships (out of scope in the spec).

## Consequences

- CI never needs an API key: the fake judge is the default in tests.
- A judge failure reads like any other assertion: question, expected answer, actual answer,
  and the step it points at.
- Pointing the judge at `llm-replay-proxy` or a gateway is a configuration change.
