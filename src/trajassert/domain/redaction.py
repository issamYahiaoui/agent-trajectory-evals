"""Mask sensitive text before a result leaves the test.

Check names, check messages and trajectories quote what the agent saw and said: tool
arguments, results, errors and the final answer. A `Redactor` replaces every match of its
patterns with `MASK` in those strings, so the failure message, the score file, the HTML
report and the evaluation events carry the mask instead of the value.

Only string values are masked. Identifiers (run id, task id, tool and model names), numbers
and dictionary keys stay as they are, so the reports still say which run and step failed.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from trajassert.domain.checks import CheckResult
from trajassert.domain.trajectory import Step, Trajectory

MASK = "[redacted]"


class InvalidRedactionPatternError(ValueError):
    """A redaction pattern is not a valid regular expression."""


@dataclass(frozen=True, slots=True)
class Redactor:
    """Masks every match of any of its patterns. With no patterns it changes nothing."""

    patterns: tuple[re.Pattern[str], ...] = ()

    @classmethod
    def compile(cls, sources: Iterable[str]) -> "Redactor":
        patterns: list[re.Pattern[str]] = []
        for source in sources:
            try:
                patterns.append(re.compile(source))
            except re.error as error:
                raise InvalidRedactionPatternError(
                    f"invalid redaction pattern {source!r}: {error}"
                ) from error
        return cls(tuple(patterns))

    def __bool__(self) -> bool:
        return bool(self.patterns)

    def text(self, value: str) -> str:
        for pattern in self.patterns:
            value = pattern.sub(MASK, value)
        return value

    def value(self, value: Any) -> Any:
        """`value` with every string inside it masked; dict keys and non-strings unchanged."""
        # Any: tool arguments and results are arbitrary JSON.
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {key: self.value(item) for key, item in value.items()}  # pyright: ignore[reportUnknownVariableType]
        if isinstance(value, list | tuple):
            return [self.value(item) for item in value]  # pyright: ignore[reportUnknownVariableType]
        return value

    def step(self, step: Step) -> Step:
        return step.model_copy(
            update={
                "arguments": self.value(step.arguments),
                "result": self.value(step.result),
                "error": None if step.error is None else self.text(step.error),
            }
        )

    def trajectory(self, trajectory: Trajectory) -> Trajectory:
        if not self:
            return trajectory
        return trajectory.model_copy(
            update={
                "steps": [self.step(step) for step in trajectory.steps],
                "final_answer": None
                if trajectory.final_answer is None
                else self.text(trajectory.final_answer),
            }
        )

    def result(self, result: CheckResult) -> CheckResult:
        if not self:
            return result
        return replace(result, name=self.text(result.name), message=self.text(result.message))
