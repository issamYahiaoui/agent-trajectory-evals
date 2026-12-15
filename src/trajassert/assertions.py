"""Fluent assertions over a Trajectory, for use in tests.

    expect(trajectory).called("search").never_called("delete_file").cost_under(0.05)

Each method runs one check and raises `TrajectoryAssertionError` (an `AssertionError`) on
failure, so pytest reports it like any other assertion. Every result, passed or failed, is
kept on `.results` for scoring.

In soft mode (what the `agent_run` fixture uses) a failed check does not stop the chain: every
check runs, so the score counts all of them, and the test fails at the end with each failure.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Self

from trajassert.application.ports import Judge
from trajassert.domain import checks
from trajassert.domain.checks import ArgsPredicate, CheckResult
from trajassert.domain.facts import Question
from trajassert.domain.rendering import render_failure
from trajassert.domain.trajectory import Trajectory


class TrajectoryAssertionError(AssertionError):
    """A trajectory did not meet an expectation. The message names the offending step."""

    def __init__(
        self, trajectory: Trajectory, result: CheckResult, *, source: str | None = None
    ) -> None:
        super().__init__(render_failure(trajectory, result, source=source))
        self.trajectory = trajectory
        self.result = result
        self.source = source


class TrajectoryAssertions:
    """Chainable assertions bound to one trajectory."""

    def __init__(
        self,
        trajectory: Trajectory,
        *,
        judge: Judge | None = None,
        soft: bool = False,
        source: str | None = None,
    ) -> None:
        self.trajectory = trajectory
        self.judge = judge
        self.soft = soft
        self.source = source  # the file the run came from, named in failure messages
        self.results: list[CheckResult] = []

    @property
    def failures(self) -> list[TrajectoryAssertionError]:
        """One error per failed check so far, each with its rendered message."""
        return [
            TrajectoryAssertionError(self.trajectory, r, source=self.source)
            for r in self.results
            if not r.passed
        ]

    def _record(self, result: CheckResult) -> Self:
        self.results.append(result)
        if not result.passed and not self.soft:
            raise TrajectoryAssertionError(self.trajectory, result, source=self.source)
        return self

    def called(self, tool: str, *, times: int | None = None, at_least: int = 1) -> Self:
        """The tool was called (at least `at_least` times, or exactly `times` times)."""
        return self._record(checks.called(self.trajectory, tool, times=times, at_least=at_least))

    def never_called(self, tool: str) -> Self:
        """The tool was never called."""
        return self._record(checks.never_called(self.trajectory, tool))

    def called_before(self, first: str, then: str) -> Self:
        """Every call to `then` came after a call to `first`."""
        return self._record(checks.called_before(self.trajectory, first, then))

    def called_in_order(self, tools: Sequence[str]) -> Self:
        """The tools were called in this order; other calls may come between them."""
        return self._record(checks.called_in_order(self.trajectory, tools))

    def max_steps(self, limit: int) -> Self:
        """The run took at most `limit` steps."""
        return self._record(checks.max_steps(self.trajectory, limit))

    def tool_args(
        self, tool: str, *, where: Mapping[str, Any] | ArgsPredicate, every: bool = False
    ) -> Self:
        """A call to `tool` (every call, with `every=True`) had arguments matching `where`."""
        return self._record(checks.tool_args(self.trajectory, tool, where, every=every))

    def final_answer(self, *, contains: str | Sequence[str], case_sensitive: bool = False) -> Self:
        """The final answer contains every given substring."""
        return self._record(
            checks.final_answer(self.trajectory, contains=contains, case_sensitive=case_sensitive)
        )

    def cost_under(self, usd: float) -> Self:
        """The run cost less than `usd` dollars."""
        return self._record(checks.cost_under(self.trajectory, usd))

    def tokens_under(self, *, input: int | None = None, output: int | None = None) -> Self:
        """The run used fewer than `input` input tokens and `output` output tokens."""
        return self._record(checks.tokens_under(self.trajectory, input=input, output=output))

    def step_duration_under(self, ms: float, *, tool: str | None = None) -> Self:
        """Every step (every call to `tool`, when given) took less than `ms` milliseconds."""
        return self._record(checks.step_duration_under(self.trajectory, ms, tool=tool))

    def fact(self, key: str, question: str, *, expected: bool = True) -> Self:
        """The judge answers `question` with `expected`. Needs `expect(..., judge=...)`.

        The judge only extracts the yes/no fact and the step that shows it; pass or fail is
        decided here, in code.
        """
        if self.judge is None:
            raise TypeError("fact() needs a judge: expect(trajectory, judge=FakeJudge({...}))")
        (found,) = self.judge.extract(self.trajectory, [Question(key, question)])
        return self._record(checks.fact(self.trajectory, found, question, expected=expected))


def expect(trajectory: Trajectory, *, judge: Judge | None = None) -> TrajectoryAssertions:
    """Start a chain of assertions about `trajectory`. A `judge` enables `.fact(...)`."""
    return TrajectoryAssertions(trajectory, judge=judge)
