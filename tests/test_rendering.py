from typing import Any

from trajassert import Trajectory
from trajassert.domain.checks import CheckResult, never_called
from trajassert.domain.rendering import render_failure


def _long_run(steps: int, error_at: int | None = None) -> Trajectory:
    data: dict[str, Any] = {
        "schema_version": "1",
        "run_id": "long",
        "task_id": "t",
        "harness": "h",
        "model": "m",
        "stop_reason": "step_limit",
        "steps": [
            {
                "index": i,
                "type": "tool_call",
                "name": "danger" if i == error_at else "search",
                "arguments": {"q": i},
                "error": "boom" if i == error_at else None,
            }
            for i in range(steps)
        ],
    }
    return Trajectory.model_validate(data)


def test_short_runs_list_every_step(refund_run: Trajectory) -> None:
    message = render_failure(refund_run, never_called(refund_run, "issue_refund"))
    assert "[  0] model example-model" in message
    assert "[  4] model example-model" in message
    assert "earlier step(s)" not in message


def test_long_runs_show_a_window_around_the_offending_step() -> None:
    run = _long_run(50, error_at=30)
    message = render_failure(run, never_called(run, "danger"))
    assert "... 27 earlier step(s)" in message
    assert "> [ 30] danger(q=30)  !! boom" in message
    assert "... 16 later step(s)" in message
    assert "[ 26]" not in message


def test_long_runs_without_an_offending_step_show_the_start() -> None:
    run = _long_run(50)
    result = CheckResult(name="cost_under(0)", passed=False, message="too expensive")
    message = render_failure(run, result)
    assert "[ 19]" in message
    assert "... 30 later step(s)" in message


def test_related_steps_are_marked(refund_run: Trajectory) -> None:
    result = CheckResult(
        name="x", passed=False, message="m", offending_step=3, related_steps=(1, 3)
    )
    lines = render_failure(refund_run, result).splitlines()
    assert any(line.startswith("  * [  1]") for line in lines)
    assert any(line.startswith("  > [  3]") for line in lines)


def test_long_arguments_are_truncated() -> None:
    data = _long_run(1).model_dump()
    data["steps"][0]["arguments"] = {"q": "y" * 300}
    run = Trajectory.model_validate(data)
    message = render_failure(run, never_called(run, "search"))
    assert "..." in message
    assert "y" * 150 not in message


def test_empty_run_has_no_listing() -> None:
    run = _long_run(0)
    message = render_failure(run, CheckResult(name="c", passed=False, message="m"))
    assert "steps:" not in message
