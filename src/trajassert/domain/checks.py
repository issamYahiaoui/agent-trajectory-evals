"""Pure checks over a Trajectory.

Each check returns a `CheckResult` instead of raising, so the same checks can feed a pass or
fail assertion now and a score later. `offending_step` points at the step that broke the
expectation, when there is one.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from trajassert.domain.facts import Fact
from trajassert.domain.trajectory import Step, Trajectory

type ArgsPredicate = Callable[[Mapping[str, Any]], bool]


@dataclass(frozen=True, slots=True)
class CheckResult:
    """The outcome of one check against one trajectory."""

    name: str
    passed: bool
    message: str
    offending_step: int | None = None
    related_steps: tuple[int, ...] = field(default=())


def _pass(name: str, message: str) -> CheckResult:
    return CheckResult(name=name, passed=True, message=message)


def _fail(
    name: str, message: str, offending_step: int | None = None, related: Sequence[int] = ()
) -> CheckResult:
    return CheckResult(
        name=name,
        passed=False,
        message=message,
        offending_step=offending_step,
        related_steps=tuple(related),
    )


def _step_label(step: Step) -> str:
    return f"step {step.index}"


def _describe_calls(trajectory: Trajectory) -> str:
    names = sorted({step.name for step in trajectory.tool_calls})
    return ", ".join(repr(name) for name in names) if names else "no tools"


def called(
    trajectory: Trajectory,
    tool: str,
    *,
    times: int | None = None,
    at_least: int = 1,
) -> CheckResult:
    """The tool was called at least `at_least` times, or exactly `times` times if given."""
    name = f"called({tool!r})"
    calls = trajectory.calls_to(tool)
    indexes = [step.index for step in calls]
    if times is not None:
        if len(calls) == times:
            return _pass(name, f"{tool!r} was called {times} time(s)")
        offending = calls[times].index if len(calls) > times else None
        return _fail(
            name,
            f"expected {tool!r} to be called exactly {times} time(s), "
            f"but it was called {len(calls)} time(s)" + _at_steps(indexes),
            offending_step=offending,
            related=indexes,
        )
    if len(calls) >= at_least:
        return _pass(name, f"{tool!r} was called {len(calls)} time(s)")
    if not calls:
        return _fail(
            name,
            f"expected {tool!r} to be called, but it never was; "
            f"the agent called {_describe_calls(trajectory)}",
        )
    return _fail(
        name,
        f"expected {tool!r} to be called at least {at_least} time(s), "
        f"but it was called {len(calls)} time(s)" + _at_steps(indexes),
        related=indexes,
    )


def never_called(trajectory: Trajectory, tool: str) -> CheckResult:
    """The tool was not called at all."""
    name = f"never_called({tool!r})"
    calls = trajectory.calls_to(tool)
    if not calls:
        return _pass(name, f"{tool!r} was never called")
    first = calls[0]
    return _fail(
        name,
        f"expected {tool!r} never to be called, but it was called at {_step_label(first)}"
        + (f" (and {len(calls) - 1} more time(s))" if len(calls) > 1 else ""),
        offending_step=first.index,
        related=[step.index for step in calls],
    )


def called_before(trajectory: Trajectory, first: str, then: str) -> CheckResult:
    """`first` was called, `then` was called, and every call to `then` came after a call to
    `first`."""
    name = f"called_before({first!r}, {then!r})"
    firsts = trajectory.calls_to(first)
    thens = trajectory.calls_to(then)
    if not thens:
        return _fail(name, f"expected {then!r} to be called after {first!r}, but it never was")
    if not firsts:
        return _fail(
            name,
            f"expected {first!r} to be called before {then!r} at {_step_label(thens[0])}, "
            f"but {first!r} was never called",
            offending_step=thens[0].index,
        )
    earliest_first = firsts[0].index
    early = [step for step in thens if step.index < earliest_first]
    if early:
        return _fail(
            name,
            f"expected {first!r} to be called before {then!r}, but {then!r} was called at "
            f"{_step_label(early[0])} and {first!r} only at step {earliest_first}",
            offending_step=early[0].index,
            related=[earliest_first],
        )
    return _pass(name, f"{first!r} (step {earliest_first}) came before every {then!r} call")


def called_in_order(trajectory: Trajectory, tools: Sequence[str]) -> CheckResult:
    """The tools were called in this order, as a subsequence of the tool calls: other calls
    may come between them, and a tool listed twice needs two calls.

    Each tool is matched to its earliest call after the previous match, so the check passes
    exactly when some ordering exists. On failure, `offending_step` is the first call to the
    missing tool that came too early, when there is one.
    """
    if isinstance(tools, str) or not tools:
        raise ValueError('expected a list of tool names, like ["a", "b"]')
    name = f"called_in_order({list(tools)!r})"
    calls = trajectory.tool_calls
    matched: list[Step] = []
    position = 0
    for tool in tools:
        found = next((i for i in range(position, len(calls)) if calls[i].name == tool), None)
        if found is None:
            return _out_of_order(trajectory, name, tool, matched)
        matched.append(calls[found])
        position = found + 1
    order = ", ".join(f"{step.name!r} (step {step.index})" for step in matched)
    return _pass(name, f"called in order: {order}")


def _out_of_order(
    trajectory: Trajectory, name: str, tool: str, matched: Sequence[Step]
) -> CheckResult:
    related = [step.index for step in matched]
    if not matched:
        return _fail(
            name,
            f"expected {tool!r} to be called first, but it was never called; "
            f"the agent called {_describe_calls(trajectory)}",
        )
    previous = matched[-1]
    expected = f"expected {tool!r} to be called after {previous.name!r} at {_step_label(previous)}"
    every_call = trajectory.calls_to(tool)
    if not every_call:
        return _fail(name, f"{expected}, but {tool!r} was never called", related=related)
    earlier = [step for step in every_call if step.index < previous.index]
    if not earlier:  # the tool is listed twice and its only call is the one already matched
        return _fail(name, f"{expected}, but it was not called again", related=related)
    # The call that broke the order: the first one made while `previous` was still awaited,
    # or, if every call came even earlier, the first call of all.
    floor = matched[-2].index if len(matched) > 1 else -1
    too_early = next((s for s in earlier if s.index > floor), earlier[0])
    return _fail(
        name,
        f"{expected}, but {tool!r} was only called before it, at "
        + ", ".join(f"step {step.index}" for step in earlier),
        offending_step=too_early.index,
        related=related,
    )


def max_steps(trajectory: Trajectory, limit: int) -> CheckResult:
    """The run took no more than `limit` steps."""
    name = f"max_steps({limit})"
    count = len(trajectory.steps)
    if count <= limit:
        return _pass(name, f"the run took {count} step(s), within {limit}")
    return _fail(
        name,
        f"expected at most {limit} step(s), but the run took {count}; "
        f"step {limit} is the first one over the limit",
        offending_step=limit,
    )


def _matches(arguments: Mapping[str, Any], where: Mapping[str, Any] | ArgsPredicate) -> bool:
    if callable(where):
        return bool(where(arguments))
    return all(key in arguments and arguments[key] == value for key, value in where.items())


def _describe_where(where: Mapping[str, Any] | ArgsPredicate) -> str:
    if callable(where):
        return getattr(where, "__name__", "the predicate")
    return ", ".join(f"{key}={value!r}" for key, value in where.items())


def tool_args(
    trajectory: Trajectory,
    tool: str,
    where: Mapping[str, Any] | ArgsPredicate,
    *,
    every: bool = False,
) -> CheckResult:
    """A call to `tool` had arguments matching `where`; with `every`, all calls did.

    `where` is either a mapping (each key must be present with an equal value) or a predicate
    over the argument mapping.
    """
    name = f"tool_args({tool!r}, where={_describe_where(where)})"
    calls = trajectory.calls_to(tool)
    if not calls:
        return _fail(name, f"expected a call to {tool!r}, but it was never called")
    mismatched = [step for step in calls if not _matches(step.arguments, where)]
    indexes = [step.index for step in calls]
    if every and mismatched:
        bad = mismatched[0]
        return _fail(
            name,
            f"expected every {tool!r} call to match {_describe_where(where)}, but "
            f"{_step_label(bad)} was called with {_format_args(bad.arguments)}",
            offending_step=bad.index,
            related=indexes,
        )
    if not every and len(mismatched) == len(calls):
        seen = "; ".join(f"{_step_label(s)}: {_format_args(s.arguments)}" for s in calls)
        return _fail(
            name,
            f"expected a {tool!r} call matching {_describe_where(where)}, but none did ({seen})",
            offending_step=calls[0].index,
            related=indexes,
        )
    return _pass(name, f"{tool!r} arguments matched {_describe_where(where)}")


def final_answer(
    trajectory: Trajectory, *, contains: str | Sequence[str], case_sensitive: bool = False
) -> CheckResult:
    """The final answer contains every given substring."""
    needles = [contains] if isinstance(contains, str) else list(contains)
    name = f"final_answer(contains={contains!r})"
    answer = trajectory.final_answer
    last_step = trajectory.steps[-1].index if trajectory.steps else None
    if answer is None:
        return _fail(
            name,
            f"expected a final answer containing {needles!r}, but the run produced none "
            f"(stop_reason={trajectory.stop_reason!r})",
            offending_step=last_step,
        )
    haystack = answer if case_sensitive else answer.casefold()
    missing = [n for n in needles if (n if case_sensitive else n.casefold()) not in haystack]
    if missing:
        return _fail(
            name,
            f"expected the final answer to contain {missing!r}, but it was {_excerpt(answer)}",
            offending_step=last_step,
        )
    return _pass(name, f"the final answer contains {needles!r}")


def cost_under(trajectory: Trajectory, usd: float) -> CheckResult:
    """The run cost strictly less than `usd`."""
    name = f"cost_under({usd})"
    cost = trajectory.usage.cost_usd
    if cost < usd:
        return _pass(name, f"the run cost ${cost:.4f}, under ${usd:.4f}")
    return _fail(name, f"expected the run to cost under ${usd:.4f}, but it cost ${cost:.4f}")


def tokens_under(
    trajectory: Trajectory, *, input: int | None = None, output: int | None = None
) -> CheckResult:
    """The run used strictly fewer than `input` input tokens and `output` output tokens.

    Either limit may be left out, but not both. Tokens are recorded per run, not per step, so
    a failure names the totals rather than a step.
    """
    limits = {"input": input, "output": output}
    given = {kind: limit for kind, limit in limits.items() if limit is not None}
    if not given:
        raise ValueError("set a token limit: input=..., output=... or both")
    if any(limit < 0 for limit in given.values()):
        raise ValueError("token limits must be zero or more")
    name = "tokens_under(" + ", ".join(f"{kind}={limit}" for kind, limit in given.items()) + ")"
    used = {"input": trajectory.usage.input_tokens, "output": trajectory.usage.output_tokens}
    over = [kind for kind, limit in given.items() if used[kind] >= limit]
    if not over:
        spent = " and ".join(
            f"{used[kind]} {kind} token(s), under {limit}" for kind, limit in given.items()
        )
        return _pass(name, f"the run used {spent}")
    broken = "; ".join(
        f"expected under {given[kind]} {kind} token(s), but the run used {used[kind]}"
        for kind in over
    )
    return _fail(name, broken)


def step_duration_under(
    trajectory: Trajectory, ms: float, *, tool: str | None = None
) -> CheckResult:
    """Every step (every call to `tool`, when given) took strictly less than `ms` milliseconds.

    On failure, `offending_step` is the slowest step over the limit and `related_steps` holds
    every step over it. A `tool` that was never called fails, so a misspelt name cannot pass.
    """
    if ms <= 0:
        raise ValueError("the step duration limit must be more than 0 ms")
    scope = f", tool={tool!r}" if tool is not None else ""
    name = f"step_duration_under({ms}{scope})"
    steps = trajectory.steps if tool is None else trajectory.calls_to(tool)
    which = "step" if tool is None else f"{tool!r} call"
    if tool is not None and not steps:
        return _fail(name, f"expected {tool!r} calls under {ms:g} ms, but it was never called")
    slow = [step for step in steps if step.duration_ms >= ms]
    if not slow:
        longest = max((step.duration_ms for step in steps), default=0)
        return _pass(name, f"every {which} took under {ms:g} ms (longest {longest:g} ms)")
    slowest = max(slow, key=lambda step: step.duration_ms)
    others = f" ({len(slow) - 1} more {which}(s) over the limit)" if len(slow) > 1 else ""
    return _fail(
        name,
        f"expected every {which} to take under {ms:g} ms, but {_step_label(slowest)} "
        f"({slowest.name}) took {slowest.duration_ms:g} ms{others}",
        offending_step=slowest.index,
        related=[step.index for step in slow],
    )


def fact(
    trajectory: Trajectory, found: Fact, question: str, *, expected: bool = True
) -> CheckResult:
    """A judge's extracted fact has the expected value. The judge answers; this decides."""
    name = f"fact({found.key!r})"
    answer = "yes" if found.value else "no"
    evidence = f" (step {found.evidence_step})" if found.evidence_step is not None else ""
    quote = f": {_excerpt(found.quote)}" if found.quote else ""
    if found.value == expected:
        return _pass(name, f"{question!r} -> {answer}{evidence}")
    in_range = found.evidence_step is not None and 0 <= found.evidence_step < len(trajectory.steps)
    return _fail(
        name,
        f"expected {'yes' if expected else 'no'} to {question!r}, "
        f"but the judge answered {answer}{evidence}{quote}",
        offending_step=found.evidence_step if in_range else None,
    )


def _at_steps(indexes: Sequence[int]) -> str:
    if not indexes:
        return ""
    return " (at step(s) " + ", ".join(str(i) for i in indexes) + ")"


def _format_args(arguments: Mapping[str, Any], limit: int = 120) -> str:
    text = "(" + ", ".join(f"{key}={value!r}" for key, value in arguments.items()) + ")"
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _excerpt(text: str, limit: int = 160) -> str:
    return repr(text if len(text) <= limit else text[: limit - 3] + "...")
