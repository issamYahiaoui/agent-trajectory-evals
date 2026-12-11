# 4. Soft checks in agent_run, and what the score means

Status: accepted (M4, M5; repeated runs and stored base scores added later)

## Context

The GitHub Action compares a pull request's score with its base branch's. If checks stopped
at the first failure, as plain assertions do, the score would depend on the order checks are
written in, and one early failure would hide every later regression.

## Decision

- `expect(...)` keeps hard assertions: the first failure raises. The `agent_run` fixture
  opens chains in **soft mode**: every check runs and is recorded, and the plugin fails the
  test at the end with every failed check, each with its own step listing.
- The **suite score** is the share of checks that passed. A test that fails or errors before
  running any check counts as one failed check, so a crash cannot raise the score. Skipped
  tests do not count.
- The score file (`--trail-score`) keeps each test, each run's metadata and each check's
  outcome, not the trajectories, so it stays small enough to diff and to keep as an artifact.
  The HTML report (`--trail-html`) is the place for full trajectories.
- By default the Action **re-runs the suite on the base branch** (a detached worktree), so
  it needs nothing stored. With `base-from-artifact: true` it first takes the score file
  from the newest `trail-score` artifact a run on the base branch uploaded, and re-runs the
  base only when there is none, it has expired, or it is not a valid score file. Only
  artifacts from this repository's own runs count: a fork's pull request runs its own
  workflow and could upload a file under the same name and branch. A `base-score-file`
  input covers any other source. With no base score, the comment reports the head score and
  never fails.
- One comment per pull request, found by a hidden marker and edited in place.
- **Repeated runs** (`agent_run.many(..., min_pass_rate=...)`) are one group per call. Each
  run is recorded like any other, so the score counts every check of every run. Only the
  test's outcome changes: a run that fails does not fail the test while the share of runs
  passing all their checks is at least the minimum. The score file format does not change,
  so an older Action can still read a newer file.

## Consequences

- Reordering or adding passing checks never changes whether a regression is caught.
- Running the base branch doubles suite time; suites that call real models should store the
  score on the base branch and set `base-from-artifact`.
- A stored base score is the base branch as of its last run, not as of the pull request's
  merge base. The comment names the base commit, so a stale base is visible.
- The threshold is in score fractions (0.02 = 2 percentage points), and the default is 0.
