"""trajassert: pytest assertions for what an agent did, not just what it said."""

from trajassert.assertions import TrajectoryAssertionError, TrajectoryAssertions, expect
from trajassert.domain.checks import CheckResult
from trajassert.domain.trajectory import SCHEMA_VERSION, Step, Trajectory, Usage

__all__ = [
    "SCHEMA_VERSION",
    "CheckResult",
    "Step",
    "Trajectory",
    "TrajectoryAssertionError",
    "TrajectoryAssertions",
    "Usage",
    "expect",
]
