"""Ports: the interfaces adapters implement."""

from collections.abc import Sequence
from typing import Protocol

from trajassert.domain.artifacts import Artifact
from trajassert.domain.facts import Fact, Question
from trajassert.domain.trajectory import Trajectory


class Judge(Protocol):
    """Extracts facts from a trajectory. Implementations: `FakeJudge`, `OpenAICompatibleJudge`.

    A judge must answer every question it is asked, by key. It does not score.
    """

    def extract(self, trajectory: Trajectory, questions: Sequence[Question]) -> list[Fact]: ...


class ArtifactStore(Protocol):
    """Where CI keeps workflow artifacts. Implementation: `GitHubArtifacts`.

    Both methods raise `ArtifactStoreError` when the store cannot be reached or answers
    with something unusable.
    """

    def named(self, name: str) -> list[Artifact]:
        """Every artifact with this name, in any order."""
        ...

    def files(self, artifact: Artifact) -> dict[str, bytes]:
        """The files inside the artifact, by path."""
        ...


class ArtifactStoreError(RuntimeError):
    """The artifact store failed or returned something that is not a valid answer."""
