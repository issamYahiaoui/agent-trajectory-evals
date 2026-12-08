"""Collect what each test asserted, then turn it into a score file.

The pytest plugin drives this: one `TestRecorder` per test, filled by the `agent_run`
fixture, and a `SuiteRecorder` that keeps every finished test for the reports.

Under pytest-xdist each worker has its own `SuiteRecorder`; `dump` turns it into JSON the
worker hands back, and the controller's recorder `merge`s every worker's dump, so the score
file and the HTML report cover the whole session.

With a `Redactor` (`pytest --trail-redact`), every chain is masked as it is recorded, so the
score file, the HTML report, the events and a worker's dump never hold the unmasked text.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from trajassert.application.ports import Judge
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.checks import CheckResult
from trajassert.domain.redaction import Redactor
from trajassert.domain.score import CheckRecord, Outcome, RunRecord, ScoreFile, TestRecord
from trajassert.domain.trajectory import Trajectory


@dataclass(slots=True)
class TestRecorder:
    """The assertion chains one test opened, in order."""

    __test__ = False

    nodeid: str
    chains: list[TrajectoryAssertions] = field(default_factory=list[TrajectoryAssertions])

    def open(
        self, trajectory: Trajectory, *, judge: Judge | None, source: str | None = None
    ) -> TrajectoryAssertions:
        chain = TrajectoryAssertions(trajectory, judge=judge, soft=True, source=source)
        self.chains.append(chain)
        return chain

    def redacted(self, redactor: Redactor) -> list[TrajectoryAssertions]:
        """The chains with trajectories and check messages masked by `redactor`."""
        return [redact_chain(chain, redactor) for chain in self.chains]


def redact_chain(chain: TrajectoryAssertions, redactor: Redactor) -> TrajectoryAssertions:
    """A copy of `chain` whose trajectory and results carry the mask, not the matches."""
    if not redactor:
        return chain
    source = None if chain.source is None else redactor.text(chain.source)
    masked = TrajectoryAssertions(redactor.trajectory(chain.trajectory), soft=True, source=source)
    masked.results = [redactor.result(result) for result in chain.results]
    return masked


def _test_record(
    nodeid: str, outcome: Outcome, duration_s: float, chains: list[TrajectoryAssertions]
) -> TestRecord:
    return TestRecord(
        nodeid=nodeid,
        outcome=outcome,
        duration_s=max(duration_s, 0),
        runs=[_run_record(chain) for chain in chains],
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
    order: int = 0


class _Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _WireCheck(_Wire):
    name: str
    passed: bool
    message: str
    offending_step: int | None
    related_steps: tuple[int, ...]


class _WireChain(_Wire):
    trajectory: Trajectory
    results: list[_WireCheck]


class _WireTest(_Wire):
    record: TestRecord
    chains: list[_WireChain]
    order: int


class _WorkerDump(_Wire):
    tests: list[_WireTest]


def _to_wire(test: FinishedTest) -> _WireTest:
    return _WireTest(
        record=test.record,
        order=test.order,
        chains=[
            _WireChain(
                trajectory=chain.trajectory,
                results=[
                    _WireCheck(
                        name=r.name,
                        passed=r.passed,
                        message=r.message,
                        offending_step=r.offending_step,
                        related_steps=r.related_steps,
                    )
                    for r in chain.results
                ],
            )
            for chain in test.chains
        ],
    )


def _from_wire(test: _WireTest) -> FinishedTest:
    chains: list[TrajectoryAssertions] = []
    for wire in test.chains:
        chain = TrajectoryAssertions(wire.trajectory, soft=True)
        chain.results = [CheckResult(**check.model_dump()) for check in wire.results]
        chains.append(chain)
    return FinishedTest(test.record, chains, test.order)


@dataclass(slots=True)
class SuiteRecorder:
    """Every finished test of the session, with the trajectories for the HTML report."""

    commit: str | None = None
    redactor: Redactor = field(default_factory=Redactor)
    finished: list[FinishedTest] = field(default_factory=list[FinishedTest])

    def add(
        self, recorder: TestRecorder, outcome: Outcome, duration_s: float, *, order: int = 0
    ) -> TestRecord:
        """Record a finished test; `order` is its collection index, which sorts the reports."""
        chains = recorder.redacted(self.redactor)
        record = _test_record(recorder.nodeid, outcome, duration_s, chains)
        self.finished.append(FinishedTest(record, chains, order))
        return record

    def dump(self) -> str:
        """Everything recorded so far as JSON, for an xdist worker to hand to the controller."""
        return _WorkerDump(tests=[_to_wire(test) for test in self.finished]).model_dump_json()

    def merge(self, dumped: str) -> None:
        """Add a worker's `dump`, keeping the tests in collection order."""
        tests = _WorkerDump.model_validate_json(dumped).tests
        self.finished.extend(_from_wire(test) for test in tests)
        self.finished.sort(key=lambda test: test.order)

    def score_file(self, now: datetime | None = None) -> ScoreFile:
        return ScoreFile(
            commit=self.commit,
            created_at=now or datetime.now(UTC),
            tests=[test.record for test in self.finished],
        )
