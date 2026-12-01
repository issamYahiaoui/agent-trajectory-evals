from pathlib import Path

import pytest

from trajassert import Trajectory

EXAMPLE = Path(__file__).parent.parent / "examples" / "support_refund.trajectory.json"


@pytest.fixture
def refund_run() -> Trajectory:
    """A five-step support agent run that looks up an order, checks policy, and refunds."""
    return Trajectory.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))


pytest_plugins = ["pytester"]
