"""Pass rate over repeated runs of the same task.

A nondeterministic agent is judged on how often it gets a task right, not on one run: "passes
in 4 of 5 runs". A run passes when every check on it passed; the group passes when the share
of passing runs reaches the minimum.
"""

from collections.abc import Sequence
from dataclasses import dataclass


class InvalidPassRateError(ValueError):
    """The required pass rate is not a fraction in (0, 1]."""


def validate_minimum(minimum: float) -> float:
    """`minimum` as a float, or `InvalidPassRateError` when it is not in (0, 1]."""
    if not 0 < minimum <= 1:
        raise InvalidPassRateError(
            f"min_pass_rate must be greater than 0 and at most 1, got {minimum!r}"
        )
    return float(minimum)


@dataclass(frozen=True, slots=True)
class PassRate:
    """How many of a group's runs passed, against the required share."""

    passed: int
    total: int
    minimum: float
    failing: tuple[int, ...]  # positions of the runs that failed, in the order given

    @property
    def rate(self) -> float:
        return self.passed / self.total if self.total else 0.0

    @property
    def met(self) -> bool:
        # The tolerance keeps 4/5 >= 0.8 true despite float rounding.
        return self.total > 0 and self.rate >= self.minimum - 1e-9

    def describe(self) -> str:
        """For example "pass rate 3/5 (60%) is below the required 80%"."""
        verdict = "meets" if self.met else "is below"
        return (
            f"pass rate {self.passed}/{self.total} ({self.rate:.0%}) "
            f"{verdict} the required {self.minimum:.0%}"
        )


def pass_rate(run_passed: Sequence[bool], minimum: float) -> PassRate:
    """The pass rate of runs whose outcomes are `run_passed`, against `minimum`."""
    return PassRate(
        passed=sum(run_passed),
        total=len(run_passed),
        minimum=validate_minimum(minimum),
        failing=tuple(i for i, ok in enumerate(run_passed) if not ok),
    )
