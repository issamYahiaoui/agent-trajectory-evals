import json
from typing import Any

import pytest
from pydantic import ValidationError

from tests.conftest import EXAMPLE
from trajassert import Trajectory


def _minimal(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "1",
        "run_id": "r",
        "task_id": "t",
        "harness": "h",
        "model": "m",
        "stop_reason": "completed",
    }
    data.update(overrides)
    return data


def test_example_round_trips_through_json() -> None:
    original = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    trajectory = Trajectory.model_validate(original)
    again = Trajectory.model_validate_json(trajectory.model_dump_json())
    assert again == trajectory


def test_defaults_fill_optional_fields() -> None:
    trajectory = Trajectory.model_validate(_minimal())
    assert trajectory.steps == []
    assert trajectory.final_answer is None
    assert trajectory.usage.cost_usd == 0.0


def test_tool_calls_excludes_model_calls(refund_run: Trajectory) -> None:
    assert [s.name for s in refund_run.tool_calls] == [
        "lookup_order",
        "check_refund_policy",
        "issue_refund",
    ]
    assert [s.index for s in refund_run.calls_to("issue_refund")] == [3]


def test_rejects_unknown_schema_version() -> None:
    with pytest.raises(ValidationError, match="schema_version"):
        Trajectory.model_validate(_minimal(schema_version="2"))


def test_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError, match="surprise"):
        Trajectory.model_validate(_minimal(surprise=True))


def test_rejects_unknown_stop_reason() -> None:
    with pytest.raises(ValidationError, match="stop_reason"):
        Trajectory.model_validate(_minimal(stop_reason="bored"))


def test_rejects_out_of_order_step_indexes() -> None:
    steps = [
        {"index": 0, "type": "tool_call", "name": "a"},
        {"index": 2, "type": "tool_call", "name": "b"},
    ]
    with pytest.raises(ValidationError, match=r"steps\[1\] has index 2"):
        Trajectory.model_validate(_minimal(steps=steps))


def test_rejects_negative_usage() -> None:
    with pytest.raises(ValidationError, match="cost_usd"):
        Trajectory.model_validate(_minimal(usage={"cost_usd": -1}))


def test_step_failed_reflects_error(refund_run: Trajectory) -> None:
    assert not refund_run.steps[1].failed
    errored = refund_run.steps[1].model_copy(update={"error": "timeout"})
    assert errored.failed
