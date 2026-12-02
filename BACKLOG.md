# Backlog

Ranked, top first. One item per session, delivered completely with tests and docs, then
ticked. New ideas go at the bottom.

- [x] **Merge results under pytest-xdist.** Why: the score file and HTML report are written per
  worker today, which the README lists as a limit. Done when: `pytest -n 2` on the sample suite
  writes the same score file (tests, checks, outcomes) as `-n 0`, covered by a pytester test.
- [ ] **Moving `v0` tag for the Action.** Why: users have to pin `@main`, which moves with every
  merge. Done when: the release workflow force-updates `v0` to each `v0.x.y` release, and the
  README and `trail.yml` example use `@v0`.
- [ ] **Redaction before anything leaves the test.** Why: failure messages, the HTML report and
  events can quote tool arguments and answers. Done when: `--trail-redact=REGEX` (repeatable)
  masks matches in messages, the score file, the HTML report and event explanations, with a
  test per output.
- [ ] **One test per recorded run.** Why: suites over many recorded runs need a loop or custom
  parametrization today. Done when: `trajassert.runs("runs/*.json")` returns pytest params with
  run ids as test ids, documented in the README, and a test shows a failure names the file.
- [ ] **Ordered subsequence assertion.** Why: `called_before` handles pairs; real flows have
  three or more ordered tools. Done when: `called_in_order(["a", "b", "c"])` passes on a
  subsequence and its failure names the first step that breaks the order, with passing and
  failing tests.
- [ ] **Pass rate over repeated runs.** Why: nondeterministic agents need "passes in 4 of 5
  runs", which the README says Trail does not do. Done when: `agent_run.many(sources,
  min_pass_rate=0.8)` applies a chain to each run, records each in the score file, and fails
  with the failing runs listed.
- [ ] **Base score from the last main run.** Why: re-running the base branch doubles CI time for
  slow or paid suites. Done when: the Action accepts `base-from-artifact: true`, downloads the
  newest `trail-score` artifact from the base branch, falls back to running the base, and the
  Trail workflow uses it.
- [ ] **Side-by-side view in the HTML report.** Why: reviewing a regression means comparing the
  base run with the head run step by step. Done when: `trajassert report base.json head.json
  --trajectories` (or equivalent) renders both runs of a changed test aligned by step, with a
  snapshot test of the HTML.
- [ ] **Token and latency assertions.** Why: `cost_under` covers money only; teams budget
  tokens and step latency too. Done when: `tokens_under(input=..., output=...)` and
  `step_duration_under(ms, tool=...)` exist with failures naming the slowest offending step.
- [ ] **GenAI semconv version handling in the span loader.** Why: the conventions are
  experimental and attribute names will move past v0.1.0. Done when: the loader reads the
  semconv version from the schema URL or attributes, supports v0.1.0 and the next release via a
  mapping table, and a recorded fixture per version passes; ADR 5 is updated.
