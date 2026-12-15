"""The same checks over repeated runs of one task, judged by pass rate.

    def test_refund_mostly_right(agent_run):
        agent_run.many("runs/refund-*.json", min_pass_rate=0.8).called("lookup_order")

Each method applies its check to every run. Every run is recorded on its own, so the score
file and the HTML report show each of them. The test fails only when the share of runs whose
checks all passed is below `min_pass_rate`, and the failure lists the failing runs.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Self

from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.checks import ArgsPredicate
from trajassert.domain.pass_rate import PassRate, pass_rate, validate_minimum


class RepeatedRuns:
    """Chainable assertions applied to each of several runs of the same task."""

    def __init__(self, chains: Sequence[TrajectoryAssertions], *, min_pass_rate: float) -> None:
        if not chains:
            raise ValueError("many() needs at least one run")
        self.chains = list(chains)
        self.min_pass_rate = validate_minimum(min_pass_rate)

    @property
    def pass_rate(self) -> PassRate:
        """The pass rate of the checks applied so far."""
        return pass_rate([not chain.failures for chain in self.chains], self.min_pass_rate)

    def _each(self, check: Callable[[TrajectoryAssertions], object]) -> Self:
        for chain in self.chains:
            check(chain)
        return self

    def called(self, tool: str, *, times: int | None = None, at_least: int = 1) -> Self:
        """Each run called the tool (see `TrajectoryAssertions.called`)."""
        return self._each(lambda run: run.called(tool, times=times, at_least=at_least))

    def never_called(self, tool: str) -> Self:
        """Each run never called the tool."""
        return self._each(lambda run: run.never_called(tool))

    def called_before(self, first: str, then: str) -> Self:
        """In each run, every call to `then` came after a call to `first`."""
        return self._each(lambda run: run.called_before(first, then))

    def called_in_order(self, tools: Sequence[str]) -> Self:
        """Each run called the tools in this order; other calls may come between them."""
        return self._each(lambda run: run.called_in_order(tools))

    def max_steps(self, limit: int) -> Self:
        """Each run took at most `limit` steps."""
        return self._each(lambda run: run.max_steps(limit))

    def tool_args(
        self, tool: str, *, where: Mapping[str, Any] | ArgsPredicate, every: bool = False
    ) -> Self:
        """In each run, a call to `tool` (every call, with `every=True`) matched `where`."""
        return self._each(lambda run: run.tool_args(tool, where=where, every=every))

    def final_answer(self, *, contains: str | Sequence[str], case_sensitive: bool = False) -> Self:
        """Each run's final answer contains every given substring."""
        return self._each(
            lambda run: run.final_answer(contains=contains, case_sensitive=case_sensitive)
        )

    def cost_under(self, usd: float) -> Self:
        """Each run cost less than `usd` dollars."""
        return self._each(lambda run: run.cost_under(usd))

    def tokens_under(self, *, input: int | None = None, output: int | None = None) -> Self:
        """Each run used fewer than `input` input tokens and `output` output tokens."""
        return self._each(lambda run: run.tokens_under(input=input, output=output))

    def step_duration_under(self, ms: float, *, tool: str | None = None) -> Self:
        """In each run, every step (every call to `tool`) took less than `ms` milliseconds."""
        return self._each(lambda run: run.step_duration_under(ms, tool=tool))

    def fact(self, key: str, question: str, *, expected: bool = True) -> Self:
        """The judge answers `question` with `expected` for each run."""
        return self._each(lambda run: run.fact(key, question, expected=expected))


__all__ = ["RepeatedRuns"]
