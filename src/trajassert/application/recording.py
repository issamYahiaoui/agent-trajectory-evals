"""Collect what each test asserted, then turn it into a score file.

The pytest plugin drives this: one `TestRecorder` per test, filled by the `agent_run`
fixture, and a `SuiteRecorder` that keeps every finished test for the reports. Runs opened
together with `agent_run.many` form a group that fails the test only when its pass rate is
below the minimum; each of its runs is still recorded on its own.

Under pytest-xdist each worker has its own `SuiteRecorder`; `dump` turns it into JSON the
worker hands back, and the controller's recorder `merge`s every worker's dump, so the score
file and the HTML report cover the whole session.

With a `Redactor` (`pytest --trail-redact`), every chain is masked as it is recorded, so the
score file (and the trajectories it keeps with `--trail-trajectories`), the HTML report, the
events and a worker's dump never hold the unmasked text.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from trajassert.application.ports import Judge
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.checks import CheckResult
from trajassert.domain.pass_rate import PassRate, pass_rate
from trajassert.domain.redaction import Redactor
from trajassert.domain.rendering import render_pass_rate
from trajassert.domain.score import CheckRecord, Outcome, RunRecord, ScoreFile, TestRecord
from trajassert.domain.trajectory import Trajectory
from trajassert.repeated import RepeatedRuns


@dataclass(frozen=True, slots=True)
class _Group:
    """Chains `start` to `stop` (exclusive) were opened together by `open_many`."""

    start: int
    stop: int
    min_pass_rate: float


@dataclass(slots=True)
class TestRecorder:
    """The assertion chains one test opened, in order, and which of them form a group of
    repeated runs judged by pass rate."""

    __test__ = False

    nodeid: str
    chains: list[TrajectoryAssertions] = field(default_factory=list[TrajectoryAssertions])
    groups: list[_Group] = field(default_factory=list[_Group])

    def open(
        self, trajectory: Trajectory, *, judge: Judge | None, source: str | None = None
    ) -> TrajectoryAssertions:
        chain = TrajectoryAssertions(trajectory, judge=judge, soft=True, source=source)
        self.chains.append(chain)
        return chain

    def open_many(
        self,
        runs: Sequence[tuple[Trajectory, str | None]],
        *,
        judge: Judge | None,
        min_pass_rate: float,
    ) -> RepeatedRuns:
        """One chain per `(trajectory, source)`, judged together by `min_pass_rate`."""
        chains = [
            TrajectoryAssertions(run, judge=judge, soft=True, source=src) for run, src in runs
        ]
        group = RepeatedRuns(chains, min_pass_rate=min_pass_rate)
        start = len(self.chains)
        self.chains.extend(chains)
        self.groups.append(_Group(start, len(self.chains), group.min_pass_rate))
        return group

    def redacted(self, redactor: Redactor) -> list[TrajectoryAssertions]:
        """The chains with trajectories and check messages masked by `redactor`."""
        return [redact_chain(chain, redactor) for chain in self.chains]

    def pass_rates(self) -> list[PassRate]:
        """The pass rate of each group, in the order the groups were opened."""
        return [self._rate(self.chains, group) for group in self.groups]

    @staticmethod
    def _rate(chains: list[TrajectoryAssertions], group: _Group) -> PassRate:
        members = chains[group.start : group.stop]
        return pass_rate([not chain.failures for chain in members], group.min_pass_rate)

    def failure_messages(self, redactor: Redactor) -> list[str]:
        """Why the test fails, masked: each failed check of a chain outside any group, and
        one message per group whose pass rate is below its minimum."""
        chains = self.redacted(redactor)
        grouped = {i for group in self.groups for i in range(group.start, group.stop)}
        messages = [
            str(failure)
            for i, chain in enumerate(chains)
            if i not in grouped
            for failure in chain.failures
        ]
        for group in self.groups:
            rate = self._rate(chains, group)
            if rate.met:
                continue
            failing = [chains[group.start + position] for position in rate.failing]
            messages.append(
                render_pass_rate(
                    rate,
                    [
                        (chain.trajectory, chain.source, [str(f) for f in chain.failures])
                        for chain in failing
                    ],
                )
            )
        return messages


def redact_chain(chain: TrajectoryAssertions, redactor: Redactor) -> TrajectoryAssertions:
    """A copy of `chain` whose trajectory and results carry the mask, not the matches."""
    if not redactor:
        return chain
    source = None if chain.source is None else redactor.text(chain.source)
    masked = TrajectoryAssertions(redactor.trajectory(chain.trajectory), soft=True, source=source)
    masked.results = [redactor.result(result) for result in chain.results]
    return masked


def _test_record(
    nodeid: str,
    outcome: Outcome,
    duration_s: float,
    chains: list[TrajectoryAssertions],
    *,
    keep_trajectories: bool,
) -> TestRecord:
    return TestRecord(
        nodeid=nodeid,
        outcome=outcome,
        duration_s=max(duration_s, 0),
        runs=[_run_record(chain, keep_trajectory=keep_trajectories) for chain in chains],
    )


def _run_record(chain: TrajectoryAssertions, *, keep_trajectory: bool) -> RunRecord:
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
        trajectory=run if keep_trajectory else None,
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
    """Every finished test of the session, with the trajectories for the HTML report.

    With `keep_trajectories`, the score file carries each run's (masked) trajectory too, so
    `trajassert report` can line up a base run and a head run step by step.
    """

    commit: str | None = None
    redactor: Redactor = field(default_factory=Redactor)
    keep_trajectories: bool = False
    finished: list[FinishedTest] = field(default_factory=list[FinishedTest])

    def add(
        self, recorder: TestRecorder, outcome: Outcome, duration_s: float, *, order: int = 0
    ) -> TestRecord:
        """Record a finished test; `order` is its collection index, which sorts the reports."""
        chains = recorder.redacted(self.redactor)
        record = _test_record(
            recorder.nodeid, outcome, duration_s, chains, keep_trajectories=self.keep_trajectories
        )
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
