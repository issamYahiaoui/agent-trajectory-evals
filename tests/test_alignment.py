"""Lining up a base run and a head run step by step, and pairing the runs of a test."""

from trajassert.domain.alignment import AlignedStep, align_steps, pair_runs
from trajassert.domain.score import RunRecord
from trajassert.domain.trajectory import Step


def _steps(*names: str, args: dict[str, dict[str, object]] | None = None) -> list[Step]:
    args = args or {}
    return [
        Step(index=i, type="tool_call", name=n, arguments=args.get(n, {}))
        for i, n in enumerate(names)
    ]


def _shape(rows: list[AlignedStep]) -> list[tuple[str | None, str | None, str]]:
    return [
        (r.base.name if r.base else None, r.head.name if r.head else None, r.kind) for r in rows
    ]


def test_identical_runs_line_up_one_to_one() -> None:
    rows = align_steps(_steps("a", "b"), _steps("a", "b"))
    assert _shape(rows) == [("a", "a", "same"), ("b", "b", "same")]


def test_an_inserted_step_is_one_added_row_not_a_shift() -> None:
    rows = align_steps(_steps("a", "b", "c"), _steps("a", "x", "b", "c"))
    assert _shape(rows) == [
        ("a", "a", "same"),
        (None, "x", "added"),
        ("b", "b", "same"),
        ("c", "c", "same"),
    ]


def test_a_dropped_step_is_one_removed_row() -> None:
    rows = align_steps(_steps("a", "b", "c"), _steps("a", "c"))
    assert _shape(rows) == [("a", "a", "same"), ("b", None, "removed"), ("c", "c", "same")]


def test_swapped_steps_show_as_removed_and_added() -> None:
    rows = align_steps(_steps("a", "b", "c"), _steps("a", "c", "b"))
    assert [r.kind for r in rows].count("same") == 2
    assert {r.kind for r in rows} == {"same", "added", "removed"}


def test_same_tool_with_other_arguments_is_changed() -> None:
    rows = align_steps(_steps("a", args={"a": {"id": 1}}), _steps("a", args={"a": {"id": 2}}))
    assert _shape(rows) == [("a", "a", "changed")]


def test_replaced_steps_pair_up_by_position() -> None:
    rows = align_steps(_steps("a", "b"), _steps("a", "x", "y"))
    assert _shape(rows) == [("a", "a", "same"), ("b", "x", "changed"), (None, "y", "added")]


def test_empty_runs() -> None:
    assert align_steps([], []) == []
    assert _shape(align_steps([], _steps("a"))) == [(None, "a", "added")]


def _run(run_id: str) -> RunRecord:
    return RunRecord(run_id=run_id, task_id="t", harness="h", model="m", steps=0, cost_usd=0)


def test_runs_pair_by_id_then_by_position() -> None:
    pairs = pair_runs([_run("x"), _run("old-1"), _run("old-2")], [_run("new-1"), _run("x")])
    assert [(p.base and p.base.run_id, p.head and p.head.run_id) for p in pairs] == [
        ("old-1", "new-1"),
        ("x", "x"),
        ("old-2", None),
    ]


def test_runs_without_a_partner() -> None:
    assert [(p.base, p.head and p.head.run_id) for p in pair_runs([], [_run("a")])] == [(None, "a")]
