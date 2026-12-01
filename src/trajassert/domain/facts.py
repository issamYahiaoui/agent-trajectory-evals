"""Facts a judge extracts from a trajectory.

A judge answers yes/no questions about a run and points at the step that shows it. It never
produces a score: whether an answer passes is decided by `checks.fact`, in code.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Question:
    """A yes/no question about a run, under a short stable key."""

    key: str
    text: str


@dataclass(frozen=True, slots=True)
class Fact:
    """A judge's answer to one question, with the step that supports it."""

    key: str
    value: bool
    evidence_step: int | None = None
    quote: str | None = None
