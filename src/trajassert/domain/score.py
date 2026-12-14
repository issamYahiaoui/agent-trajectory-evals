"""The score file and the comparison of two of them.

A score file is what one pytest session wrote: every test, every run it asserted on, and
every check with its outcome. The suite score is the share of checks that passed. The GitHub
Action compares the base branch's file with the pull request's and fails beyond a threshold.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trajassert.domain.trajectory import Trajectory

type Outcome = Literal["passed", "failed", "skipped", "error"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CheckRecord(_Model):
    name: str
    passed: bool
    message: str
    offending_step: int | None = None


class RunRecord(_Model):
    run_id: str
    task_id: str
    harness: str
    model: str
    steps: int = Field(ge=0)
    cost_usd: float = Field(ge=0)
    checks: list[CheckRecord] = Field(default_factory=list[CheckRecord])
    # Kept only with `pytest --trail-trajectories`; left out of the JSON otherwise, so score
    # files without it read the same in older versions.
    trajectory: Trajectory | None = Field(default=None, exclude_if=lambda value: value is None)


class TestRecord(_Model):
    __test__ = False  # not a pytest test class

    nodeid: str
    outcome: Outcome
    duration_s: float = Field(ge=0)
    runs: list[RunRecord] = Field(default_factory=list[RunRecord])

    @property
    def checks(self) -> list[CheckRecord]:
        return [check for run in self.runs for check in run.checks]

    @property
    def counts(self) -> tuple[int, int]:
        """(passed, total) checks. A failed test with no checks counts as one failed check."""
        checks = self.checks
        if not checks and self.outcome in ("failed", "error"):
            return 0, 1
        return sum(c.passed for c in checks), len(checks)

    @property
    def score(self) -> float | None:
        passed, total = self.counts
        return passed / total if total else None


class ScoreFile(_Model):
    schema_version: Literal["1"] = "1"
    commit: str | None = None
    created_at: datetime
    tests: list[TestRecord] = Field(default_factory=list[TestRecord])

    @property
    def counts(self) -> tuple[int, int]:
        pairs = [test.counts for test in self.tests]
        return sum(p for p, _ in pairs), sum(t for _, t in pairs)

    @property
    def score(self) -> float:
        """Share of checks passed across the suite; 1.0 when nothing was checked."""
        passed, total = self.counts
        return passed / total if total else 1.0


@dataclass(frozen=True, slots=True)
class TestDelta:
    __test__ = False

    nodeid: str
    base: float | None
    head: float | None
    newly_failed: tuple[str, ...]

    @property
    def change(self) -> float:
        return (self.head or 0.0) - (self.base or 0.0)


@dataclass(frozen=True, slots=True)
class ScoreDiff:
    base: ScoreFile
    head: ScoreFile
    threshold: float
    changed: tuple[TestDelta, ...]

    @property
    def change(self) -> float:
        return self.head.score - self.base.score

    @property
    def has_base(self) -> bool:
        """False when the base branch produced no score (first run, or no tests there yet)."""
        return bool(self.base.tests)

    @property
    def failed(self) -> bool:
        """The suite score dropped by more than the threshold. Never fails without a base."""
        return self.has_base and self.change < -self.threshold - 1e-12


def _check_names(test: TestRecord | None, *, passed: bool) -> set[str]:
    if test is None:
        return set()
    return {
        f"{run.run_id}: {c.name}" for run in test.runs for c in run.checks if c.passed == passed
    }


def diff_scores(base: ScoreFile, head: ScoreFile, *, threshold: float = 0.0) -> ScoreDiff:
    """Compare two score files test by test. `threshold` is the allowed drop in suite score."""
    base_tests = {test.nodeid: test for test in base.tests}
    head_tests = {test.nodeid: test for test in head.tests}
    changed: list[TestDelta] = []
    for nodeid in sorted(base_tests.keys() | head_tests.keys()):
        before, after = base_tests.get(nodeid), head_tests.get(nodeid)
        before_score = before.score if before else None
        after_score = after.score if after else None
        newly_failed = _check_names(after, passed=False) - _check_names(before, passed=False)
        if before_score != after_score or newly_failed:
            changed.append(
                TestDelta(nodeid, before_score, after_score, tuple(sorted(newly_failed)))
            )
    return ScoreDiff(base=base, head=head, threshold=threshold, changed=tuple(changed))
