"""Turn a failed check into a message a person can read in a pytest failure."""

from collections.abc import Sequence

from trajassert.domain.checks import CheckResult
from trajassert.domain.pass_rate import PassRate
from trajassert.domain.trajectory import Step, Trajectory

_MAX_LISTED_STEPS = 20
_CONTEXT = 3


def render_failure(
    trajectory: Trajectory, result: CheckResult, *, source: str | None = None
) -> str:
    """A header naming the run (and the file it came from, when known) and the broken
    expectation, then the steps around it with the offending step marked."""
    origin = f", file {source!r}" if source else ""
    header = (
        f"{result.name} failed for run {trajectory.run_id!r} "
        f"(task {trajectory.task_id!r}, harness {trajectory.harness!r}{origin})"
    )
    lines = [header, f"  {result.message}"]
    listing = _step_listing(trajectory, result)
    if listing:
        lines.append("  steps:")
        lines.extend(listing)
    return "\n".join(lines)


def _visible_indexes(trajectory: Trajectory, result: CheckResult) -> list[int]:
    count = len(trajectory.steps)
    if count <= _MAX_LISTED_STEPS or result.offending_step is None:
        return list(range(min(count, _MAX_LISTED_STEPS)))
    start = max(0, result.offending_step - _CONTEXT)
    end = min(count, result.offending_step + _CONTEXT + 1)
    return list(range(start, end))


def _step_listing(trajectory: Trajectory, result: CheckResult) -> list[str]:
    indexes = _visible_indexes(trajectory, result)
    lines: list[str] = []
    if indexes and indexes[0] > 0:
        lines.append(f"      ... {indexes[0]} earlier step(s)")
    for index in indexes:
        step = trajectory.steps[index]
        if index == result.offending_step:
            marker = ">"
        elif index in result.related_steps:
            marker = "*"
        else:
            marker = " "
        lines.append(f"  {marker} {_describe_step(step)}")
    hidden_after = len(trajectory.steps) - (indexes[-1] + 1) if indexes else 0
    if hidden_after > 0:
        lines.append(f"      ... {hidden_after} later step(s)")
    return lines


def _describe_step(step: Step) -> str:
    if step.type == "llm_call":
        body = f"model {step.name}"
    else:
        args = ", ".join(f"{key}={value!r}" for key, value in step.arguments.items())
        body = f"{step.name}({args})"
        if len(body) > 100:
            body = body[:97] + "..."
    error = f"  !! {step.error}" if step.error else ""
    return f"[{step.index:>3}] {body}{error}"


def render_pass_rate(
    rate: PassRate, failing: Sequence[tuple[Trajectory, str | None, Sequence[str]]]
) -> str:
    """A header with the pass rate, one line per failing run (its position among the runs,
    its id, its file when known and how many checks failed), then each failure in full.

    `failing` holds, for each run in `rate.failing`, the run, its source and its failures.
    """
    lines = [f"{rate.describe()} over {rate.total} repeated run(s)", "  failing runs:"]
    for position, (trajectory, source, failures) in zip(rate.failing, failing, strict=True):
        origin = f", file {source!r}" if source else ""
        lines.append(
            f"    #{position + 1} run {trajectory.run_id!r}{origin}: "
            f"{len(failures)} check(s) failed"
        )
    details = [failure for _, _, failures in failing for failure in failures]
    return "\n\n".join(["\n".join(lines), *details])
