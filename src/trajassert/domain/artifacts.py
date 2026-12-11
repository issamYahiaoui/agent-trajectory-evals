"""Which stored score file stands for the base branch.

CI uploads the score file of each run on the base branch as a workflow artifact. A pull
request can compare against the newest one instead of running the suite on the base again.
Only an artifact from a run of this repository counts: a fork's pull request runs its own
workflow file and could upload anything under the same name and branch.
"""

from collections.abc import Iterable
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class Artifact(BaseModel):
    """A stored workflow artifact, as far as choosing a base score needs it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: int
    name: str
    created_at: datetime
    expired: bool
    branch: str | None
    commit: str | None
    from_fork: bool
    download_url: str


def newest_for_branch(artifacts: Iterable[Artifact], branch: str) -> Artifact | None:
    """The newest unexpired artifact uploaded by this repository's runs on `branch`."""
    usable = [a for a in artifacts if a.branch == branch and not a.expired and not a.from_fork]
    return max(usable, key=lambda a: (a.created_at, a.id), default=None)
