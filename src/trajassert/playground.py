"""The engine behind the browser playground: one recorded run, a few assertion lines, a verdict.

The site loads this package into Pyodide and calls `run_json(trajectory_text, assertions_text)`,
so what a visitor sees is what the library does in a test. Assertion lines are parsed, never
executed: each line is a chain of calls to the fluent assertions with literal arguments only,

    called("lookup_order")
    called_before("check_refund_policy", "issue_refund").cost_under(0.05)

and every check runs in soft mode, so all of them are reported, passed or failed.
"""

import ast
from collections.abc import Callable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from trajassert.adapters.loaders import LoaderError, detect_text_format, load_text
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.checks import CheckResult
from trajassert.domain.rendering import render_failure
from trajassert.domain.trajectory import Trajectory

MAX_TRAJECTORY_CHARS = 1_000_000
MAX_ASSERTIONS_CHARS = 10_000
MAX_CHECKS = 50
ASSERTIONS: tuple[str, ...] = (
    "called",
    "never_called",
    "called_before",
    "called_in_order",
    "max_steps",
    "tool_args",
    "final_answer",
    "cost_under",
    "tokens_under",
    "step_duration_under",
)


class PlaygroundError(ValueError):
    """The input cannot be checked. The message says why, with a line number when it has one."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


class StepView(_Model):
    index: int
    type: str
    name: str
    arguments: dict[str, Any]
    error: str | None
    duration_ms: float


class RunView(_Model):
    format: str
    run_id: str
    task_id: str
    harness: str
    model: str
    stop_reason: str
    final_answer: str | None
    cost_usd: float
    steps: list[StepView]


class CheckView(_Model):
    line: int
    name: str
    passed: bool
    message: str
    offending_step: int | None
    related_steps: list[int]
    explanation: str


class PlaygroundResult(_Model):
    """What the page renders: the parsed run and one entry per check, or an error."""

    error: str | None = None
    run: RunView | None = None
    checks: list[CheckView] = []


class Call(_Model):
    """One parsed assertion: its method name, literal arguments and source line."""

    line: int
    name: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]


def parse_assertions(text: str) -> list[Call]:
    """Parse assertion lines into calls, in order. Raises `PlaygroundError` on bad input."""
    if len(text) > MAX_ASSERTIONS_CHARS:
        raise PlaygroundError(f"assertions are longer than {MAX_ASSERTIONS_CHARS} characters")
    lines = [_as_chain_link(line) for line in text.splitlines()]
    if not any(line.lstrip().startswith(".") for line in lines):
        raise PlaygroundError('no assertions; try: called("lookup_order")')
    # The opening "(run" sits on line 1 of the source, so user line N is source line N + 1.
    source = "(run\n" + "\n".join(lines) + "\n)"
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as error:
        line = max((error.lineno or 2) - 1, 1)
        raise PlaygroundError(f"line {line}: {error.msg}") from error
    calls = _unchain(tree.body)
    if len(calls) > MAX_CHECKS:
        raise PlaygroundError(f"at most {MAX_CHECKS} assertions at a time")
    return calls


def _as_chain_link(line: str) -> str:
    stripped = line.lstrip()
    if not stripped or stripped.startswith(("#", ".")):
        return line
    return "." + stripped


def _unchain(node: ast.expr) -> list[Call]:
    calls: list[Call] = []
    while not (isinstance(node, ast.Name) and node.id == "run"):
        # A call's own line is where its method name is, not where the chain starts.
        anchor = node.func if isinstance(node, ast.Call) else node
        line = max((anchor.end_lineno or anchor.lineno) - 1, 1)
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            raise PlaygroundError(f'line {line}: write each assertion as a call, like called("x")')
        name = node.func.attr
        if name not in ASSERTIONS:
            raise PlaygroundError(
                f"line {line}: unknown assertion {name!r}; use one of {', '.join(ASSERTIONS)}"
            )
        calls.append(
            Call(
                line=line,
                name=name,
                args=tuple(_literal(arg, line) for arg in node.args),
                kwargs={kw.arg or "": _literal(kw.value, line) for kw in node.keywords},
            )
        )
        node = node.func.value
    return calls[::-1]


def _literal(node: ast.expr, line: int) -> Any:
    try:
        return ast.literal_eval(node)
    except ValueError as error:
        raise PlaygroundError(
            f"line {line}: arguments must be literals (strings, numbers, lists, dicts)"
        ) from error


def load_run(text: str) -> tuple[str, Trajectory]:
    """Detect the format of a recorded run and load it. Raises `PlaygroundError`."""
    if len(text) > MAX_TRAJECTORY_CHARS:
        raise PlaygroundError(f"the run is longer than {MAX_TRAJECTORY_CHARS:,} characters")
    if not text.strip():
        raise PlaygroundError("the run is empty; paste a C1 trajectory or a recorded run")
    try:
        fmt = detect_text_format(text)
        trajectory = load_text(text, format=fmt)
    except (LoaderError, ValueError) as error:
        raise PlaygroundError(str(error)) from error
    return fmt, trajectory


def run_checks(trajectory: Trajectory, calls: Sequence[Call]) -> list[CheckView]:
    """Run every call in soft mode and describe each result."""
    chain = TrajectoryAssertions(trajectory, soft=True)
    views: list[CheckView] = []
    for call in calls:
        method: Callable[..., TrajectoryAssertions] = getattr(chain, call.name)
        try:
            method(*call.args, **call.kwargs)
        except (TypeError, ValueError) as error:
            raise PlaygroundError(f"line {call.line}: {call.name}(): {error}") from error
        views.append(_view(trajectory, call.line, chain.results[-1]))
    return views


def _view(trajectory: Trajectory, line: int, result: CheckResult) -> CheckView:
    return CheckView(
        line=line,
        name=result.name,
        passed=result.passed,
        message=result.message,
        offending_step=result.offending_step,
        related_steps=list(result.related_steps),
        explanation=result.message if result.passed else render_failure(trajectory, result),
    )


def _run_view(fmt: str, trajectory: Trajectory) -> RunView:
    return RunView(
        format=fmt,
        run_id=trajectory.run_id,
        task_id=trajectory.task_id,
        harness=trajectory.harness,
        model=trajectory.model,
        stop_reason=trajectory.stop_reason,
        final_answer=trajectory.final_answer,
        cost_usd=trajectory.usage.cost_usd,
        steps=[
            StepView(
                index=step.index,
                type=step.type,
                name=step.name,
                arguments=dict(step.arguments),
                error=step.error,
                duration_ms=step.duration_ms,
            )
            for step in trajectory.steps
        ],
    )


def evaluate(trajectory_text: str, assertions_text: str) -> PlaygroundResult:
    """Load the run, parse the assertions, run them. Input errors come back as `error`."""
    try:
        fmt, trajectory = load_run(trajectory_text)
    except PlaygroundError as error:
        return PlaygroundResult(error=f"Run: {error}")
    run = _run_view(fmt, trajectory)
    try:
        checks = run_checks(trajectory, parse_assertions(assertions_text))
    except PlaygroundError as error:
        return PlaygroundResult(error=f"Assertions: {error}", run=run)
    return PlaygroundResult(run=run, checks=checks)


def run_json(trajectory_text: str, assertions_text: str) -> str:
    """`evaluate`, as JSON for the page."""
    return evaluate(trajectory_text, assertions_text).model_dump_json()
