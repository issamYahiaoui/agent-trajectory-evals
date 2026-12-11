"""Find the base branch's score file among the artifacts CI stored.

The GitHub Action calls this (through `trajassert base-score`) before it would run the suite
on the base branch. Anything short of one valid score file in the newest artifact raises
`NoBaseScore`, and the Action falls back to running the base.
"""

from dataclasses import dataclass

from pydantic import ValidationError

from trajassert.application.ports import ArtifactStore
from trajassert.domain.artifacts import Artifact, newest_for_branch
from trajassert.domain.score import ScoreFile


class NoBaseScore(LookupError):  # noqa: N818 - reads as the outcome, like StopIteration
    """No usable score file was found; the message says why."""


@dataclass(frozen=True, slots=True)
class StoredBaseScore:
    artifact: Artifact
    score: ScoreFile


def stored_base_score(store: ArtifactStore, *, name: str, branch: str) -> StoredBaseScore:
    """The score file in the newest artifact called `name` from a run on `branch`."""
    artifact = newest_for_branch(store.named(name), branch)
    if artifact is None:
        raise NoBaseScore(f"no unexpired '{name}' artifact from branch '{branch}'")
    files = store.files(artifact)
    found = [path for path in files if path.endswith(".json")]
    if len(found) != 1:
        raise NoBaseScore(
            f"artifact {artifact.id} holds {len(found)} JSON files; expected one score file"
        )
    try:
        score = ScoreFile.model_validate_json(files[found[0]])
    except ValidationError as error:
        raise NoBaseScore(f"artifact {artifact.id} is not a Trail score file: {error}") from error
    if score.commit is None and artifact.commit is not None:
        score = score.model_copy(update={"commit": artifact.commit})
    return StoredBaseScore(artifact=artifact, score=score)
