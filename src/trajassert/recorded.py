"""One pytest test per recorded run.

    @pytest.mark.parametrize("run", trajassert.runs("runs/*.json"))
    def test_refund_flow(agent_run, run):
        agent_run(run).called("lookup_order").never_called("delete_account")

`runs` expands a glob into `pytest.param`s whose test ids are the run ids, so a suite over a
folder of recordings needs no loop and each run passes or fails on its own. A failure names
the file the run came from. A file that does not load still becomes a test (named after the
file) that fails with the loader's reason, so one bad recording does not hide the others.
"""

import glob
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from trajassert.adapters.loaders import Format, LoaderError, load
from trajassert.domain.trajectory import Trajectory

if TYPE_CHECKING:
    from _pytest.mark import ParameterSet


@dataclass(frozen=True, slots=True)
class RecordedRun:
    """A run recorded in a file: what `runs` hands each test, and what `agent_run` accepts."""

    path: Path
    format: Format | None = None
    _trajectory: Trajectory | None = field(default=None, repr=False, compare=False)

    def load(self) -> Trajectory:
        """The trajectory, loaded at collection time or now; raises `LoaderError` naming
        the file when it does not load."""
        if self._trajectory is not None:
            return self._trajectory
        return load(self.path, format=self.format)

    def __str__(self) -> str:
        return str(self.path)


def _collect(path: Path, format: Format | None) -> tuple[RecordedRun, str]:
    try:
        trajectory = load(path, format=format)
    except (LoaderError, OSError, ValueError):
        return RecordedRun(path, format), path.stem
    return RecordedRun(path, format, trajectory), trajectory.run_id


def _unique(ids: list[str], runs: list[RecordedRun]) -> list[str]:
    """Run ids as given, with the file added where two files share a run id."""
    repeated = {run_id for run_id, count in Counter(ids).items() if count > 1}
    return [
        f"{run_id}@{run.path.as_posix()}" if run_id in repeated else run_id
        for run_id, run in zip(ids, runs, strict=True)
    ]


def expand(pattern: str | os.PathLike[str]) -> list[Path]:
    """The files matching `pattern`, sorted (`**` recurses); `LoaderError` when none do, so
    a moved folder fails loudly instead of matching nothing."""
    text: str = os.fspath(pattern)
    paths = sorted(Path(found) for found in glob.glob(text, recursive=True))
    paths = [path for path in paths if path.is_file()]
    if not paths:
        raise LoaderError(f"no recorded runs match {text!r}")
    return paths


def runs(pattern: str | os.PathLike[str], *, format: Format | None = None) -> "list[ParameterSet]":
    """pytest params, one per file matching `pattern` (sorted, `**` recurses), with the run
    id as the test id. The pattern is relative to the working directory, like `agent_run`.

    Raises `LoaderError` when nothing matches, so a moved folder fails loudly instead of
    collecting zero tests.
    """
    import pytest  # noqa: PLC0415 - keeps `import trajassert` free of pytest (the playground)

    paths = expand(pattern)
    collected = [_collect(path, format) for path in paths]
    found = [run for run, _ in collected]
    ids = _unique([run_id for _, run_id in collected], found)
    return [pytest.param(run, id=run_id) for run, run_id in zip(found, ids, strict=True)]


__all__ = ["RecordedRun", "expand", "runs"]
