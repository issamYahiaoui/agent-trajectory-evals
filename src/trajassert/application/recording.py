"""Collect what each test asserted, then turn it into a score file.

The pytest plugin drives this: one `TestRecorder` per test, filled by the `agent_run`
fixture, and a `SuiteRecorder` that keeps every finished test for the reports.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from trajassert.application.ports import Judge
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.score import CheckRecord, Outcome, RunRecord, ScoreFile, TestRecord
from trajassert.domain.trajectory import Trajectory


@dataclass(slots=True)
class TestRecorder:
    """The assertion chains one test opened, in order."""

    __test__ = False

    nodeid: str
    chains: list[TrajectoryAssertions] = field(default_factory=list[TrajectoryAssertions])

    def open(self, trajectory: Trajectory, *, judge: Judge | None) -> TrajectoryAssertions:
        chain = TrajectoryAssertions(trajectory, judge=judge, soft=True)
        self.chains.append(chain)
        return chain

    def record(self, outcome: Outcome, duration_s: float) -> TestRecord:
        return TestRecord(
            nodeid=self.nodeid,
            outcome=outcome,
            duration_s=max(duration_s, 0),
            runs=[_run_record(chain) for chain in self.chains],
        )


def _run_record(chain: TrajectoryAssertions) -> RunRecord:
    run = chain.trajectory
    return RunRecord(
        run_id=run.run_id,
        task_id=run.task_id,
        harness=run.harness,
        model=run.model,
        steps=len(run.steps),
        cost_usd=run.usage.cost_usd,
        checks=[
            CheckRecord(
                name=r.name, passed=r.passed, message=r.message, offending_step=r.offending_step
            )
            for r in chain.results
        ],
    )


@dataclass(slots=True)
class FinishedTest:
    record: TestRecord
    chains: list[TrajectoryAssertions]


@dataclass(slots=True)
class SuiteRecorder:
    """Every finished test of the session, with the trajectories for the HTML report."""

    commit: str | None = None
    finished: list[FinishedTest] = field(default_factory=list[FinishedTest])

    def add(self, recorder: TestRecorder, outcome: Outcome, duration_s: float) -> TestRecord:
        record = recorder.record(outcome, duration_s)
        self.finished.append(FinishedTest(record, list(recorder.chains)))
        return record

    def score_file(self, now: datetime | None = None) -> ScoreFile:
        return ScoreFile(
            commit=self.commit,
            created_at=now or datetime.now(UTC),
            tests=[test.record for test in self.finished],
        )
