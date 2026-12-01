"""Ports: the interfaces adapters implement."""

from collections.abc import Sequence
from typing import Protocol

from trajassert.domain.facts import Fact, Question
from trajassert.domain.trajectory import Trajectory


class Judge(Protocol):
    """Extracts facts from a trajectory. Implementations: `FakeJudge`, `OpenAICompatibleJudge`.

    A judge must answer every question it is asked, by key. It does not score.
    """

    def extract(self, trajectory: Trajectory, questions: Sequence[Question]) -> list[Fact]: ...
