"""Line up a base run and a head run step by step, for the side-by-side comparison.

Steps are matched on what they are (type and name) with a longest-matching-block diff, so a
step inserted early in the head run shows as one added row instead of shifting every later
step. Matched steps whose arguments, result or error differ are marked changed.

Runs of one test are paired by run id first, then the rest by position, so a suite whose
run ids change between commits still lines up.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import zip_longest
from typing import Literal

from trajassert.domain.score import RunRecord
from trajassert.domain.trajectory import Step

type RowKind = Literal["same", "changed", "added", "removed"]


@dataclass(frozen=True, slots=True)
class AlignedStep:
    """One row of the comparison: a base step, a head step, or both."""

    base: Step | None
    head: Step | None

    @property
    def kind(self) -> RowKind:
        if self.base is None:
            return "added"
        if self.head is None:
            return "removed"
        return "same" if _same(self.base, self.head) else "changed"


def _key(step: Step) -> tuple[str, str]:
    return step.type, step.name


def _same(base: Step, head: Step) -> bool:
    return (
        _key(base) == _key(head)
        and base.arguments == head.arguments
        and base.result == head.result
        and base.error == head.error
    )


def align_steps(base: Sequence[Step], head: Sequence[Step]) -> list[AlignedStep]:
    """Every step of both runs, in order, paired where they match."""
    matcher = SequenceMatcher(None, [_key(s) for s in base], [_key(s) for s in head], False)
    rows: list[AlignedStep] = []
    for tag, b0, b1, h0, h1 in matcher.get_opcodes():
        if tag in ("equal", "replace"):
            pairs = zip_longest(base[b0:b1], head[h0:h1])
            rows.extend(AlignedStep(b, h) for b, h in pairs)
        elif tag == "delete":
            rows.extend(AlignedStep(step, None) for step in base[b0:b1])
        else:
            rows.extend(AlignedStep(None, step) for step in head[h0:h1])
    return rows


@dataclass(frozen=True, slots=True)
class RunPair:
    """The base and head records of one run of a test; either side may be missing."""

    base: RunRecord | None
    head: RunRecord | None


def pair_runs(base: Sequence[RunRecord], head: Sequence[RunRecord]) -> list[RunPair]:
    """Head runs in order, each with the base run of the same id, else the next unpaired one
    by position; base runs left over come last."""
    head_ids = {run.run_id for run in head}
    by_id = {run.run_id: run for run in base}
    unpaired = [run for run in base if run.run_id not in head_ids]
    pairs: list[RunPair] = []
    for run in head:
        partner = by_id.get(run.run_id) or (unpaired.pop(0) if unpaired else None)
        pairs.append(RunPair(partner, run))
    pairs.extend(RunPair(run, None) for run in unpaired)
    return pairs
