"""The comparison page: a base run and a head run of each changed test, side by side.

Built from two score files. Steps line up by what they are (see `domain.alignment`), so an
added or dropped tool call is one row, not a shift of every step after it. Each row says
whether the step is the same, changed, added or removed, and the step a failed check
points at is highlighted on its side, as in the single-run report.
"""

from collections.abc import Iterable
from html import escape

from trajassert.adapters.report.page import clip_json, page
from trajassert.domain.alignment import AlignedStep, RunPair, align_steps, pair_runs
from trajassert.domain.score import CheckRecord, RunRecord, ScoreDiff, ScoreFile, TestRecord
from trajassert.domain.trajectory import Step

_EXTRA_CSS = """
table.side{table-layout:fixed;min-width:720px}
table.side col.idx{width:48px}table.side col.kind{width:104px}
table.side td.split{border-left:1px solid var(--line)}
.step-name{display:block;margin-bottom:4px}
.step-meta{display:block;color:var(--ink-secondary)}
td.offending{background:var(--fill-2);box-shadow:inset 3px 0 var(--ink)}
tr.same td{color:var(--ink-meta)}
.kind{font-weight:500}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));
gap:8px 24px;margin:0 0 16px}
.cols h4{margin:0 0 4px;font:500 13px/1.4 var(--sans);color:var(--ink-meta)}
"""

_NO_STEPS = (
    '<p class="muted">Steps were not kept for this run. Run pytest with '
    "<code>--trail-trajectories</code> on both branches to line them up here.</p>"
)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def _offending(run: RunRecord | None) -> set[int]:
    if run is None:
        return set()
    return {c.offending_step for c in run.checks if not c.passed and c.offending_step is not None}


def _step_cell(step: Step | None, offending: set[int]) -> str:
    if step is None:
        return '<td class="split"></td>'
    css = ' class="split offending"' if step.index in offending else ' class="split"'
    lines = [f'<code class="step-name">{escape(step.name)}</code>']
    if step.type == "tool_call" and step.arguments:
        lines.append(f'<code class="step-meta">{escape(clip_json(step.arguments))}</code>')
    if step.error:
        lines.append(f'<code class="step-meta">error: {escape(step.error)}</code>')
    elif step.result is not None:
        lines.append(f'<code class="step-meta">→ {escape(clip_json(step.result))}</code>')
    return f"<td{css}>{''.join(lines)}</td>"


def _index(step: Step | None) -> str:
    return "" if step is None else str(step.index)


def _row(row: AlignedStep, base_bad: set[int], head_bad: set[int]) -> str:
    return (
        f'<tr class="{row.kind}"><td class="num">{_index(row.base)}</td>'
        f"{_step_cell(row.base, base_bad)}"
        f'<td class="split kind">{row.kind}</td>'
        f'<td class="split num">{_index(row.head)}</td>{_step_cell(row.head, head_bad)}</tr>'
    )


def _steps(pair: RunPair) -> str:
    base = pair.base.trajectory if pair.base else None
    head = pair.head.trajectory if pair.head else None
    if (pair.base and base is None) or (pair.head and head is None):
        return _NO_STEPS
    rows = align_steps(base.steps if base else [], head.steps if head else [])
    body = "".join(_row(r, _offending(pair.base), _offending(pair.head)) for r in rows)
    return (
        '<div class="scroll"><table class="side"><colgroup><col class="idx"><col>'
        '<col class="kind"><col class="idx"><col></colgroup><thead><tr>'
        '<th class="num">#</th><th>base</th><th>row</th><th class="num">#</th><th>head</th>'
        f"</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _check(check: CheckRecord) -> str:
    word = "ok" if check.passed else "fail"
    step = f" (step {check.offending_step})" if check.offending_step is not None else ""
    return (
        f'<li><span class="state {word}">{"pass" if check.passed else "fail"}</span> '
        f"<code>{escape(check.name)}</code>{escape(step)}</li>"
    )


def _checks(label: str, run: RunRecord | None) -> str:
    if run is None:
        items = '<li class="muted">No such run.</li>'
    else:
        items = "".join(_check(c) for c in run.checks) or '<li class="muted">No checks.</li>'
    return f'<div><h4>{label}</h4><ul class="checks">{items}</ul></div>'


def _run_title(pair: RunPair) -> str:
    ids = [run.run_id for run in (pair.base, pair.head) if run is not None]
    shown = " → ".join(f"<code>{escape(i)}</code>" for i in dict.fromkeys(ids))
    return f"<h3>Run {shown}</h3>"


def _pair(pair: RunPair) -> str:
    return (
        f"{_run_title(pair)}"
        f'<div class="cols">{_checks("base", pair.base)}{_checks("head", pair.head)}</div>'
        f"{_steps(pair)}"
    )


def _state(base: float | None, head: float | None) -> str:
    if base is not None and (head is None or head < base):
        return '<span class="state fail">worse</span>'
    word = "same" if base == head else "new" if base is None else "better"
    return f'<span class="state ok">{word}</span>'


def _test(nodeid: str, base: TestRecord | None, head: TestRecord | None) -> str:
    pairs = pair_runs(base.runs if base else [], head.runs if head else [])
    runs = "".join(_pair(p) for p in pairs) or '<p class="muted">No runs.</p>'
    state = _state(base.score if base else None, head.score if head else None)
    return (
        f"<details open><summary>{state}<h2><code>{escape(nodeid)}</code></h2>"
        f'<span class="muted">{_pct(base.score if base else None)} → '
        f"{_pct(head.score if head else None)}</span></summary>"
        f'<div class="body">{runs}</div></details>'
    )


def _commit(score: ScoreFile) -> str:
    return f"<code>{escape(score.commit[:12])}</code>" if score.commit else "unknown commit"


def _nodeids(diff: ScoreDiff, *, every_test: bool) -> Iterable[str]:
    if not every_test:
        return [delta.nodeid for delta in diff.changed]
    seen = [t.nodeid for t in diff.base.tests] + [t.nodeid for t in diff.head.tests]
    return dict.fromkeys(seen)


def render_comparison(diff: ScoreDiff, *, every_test: bool = False) -> str:
    """The comparison page for the tests whose score or failed checks changed (all tests
    present on either side with `every_test`)."""
    base_tests = {t.nodeid: t for t in diff.base.tests}
    head_tests = {t.nodeid: t for t in diff.head.tests}
    nodeids = list(_nodeids(diff, every_test=every_test))
    tests = "".join(_test(n, base_tests.get(n), head_tests.get(n)) for n in nodeids)
    stats = [
        ("Base score", _pct(diff.base.score if diff.has_base else None)),
        ("Head score", _pct(diff.head.score)),
        ("Change", f"{diff.change * 100:+.1f} pts" if diff.has_base else "—"),
        ("Tests shown", str(len(nodeids))),
    ]
    tiles = "".join(
        f'<div class="stat"><span class="muted">{k}</span><b>{v}</b></div>' for k, v in stats
    )
    empty = '<p class="muted">No test changed between the two score files.</p>'
    body = (
        "<h1>Base and head, step by step</h1>"
        f'<p class="muted">base {_commit(diff.base)} · head {_commit(diff.head)}</p>'
        f'<div class="stats">{tiles}</div>{tests or empty}'
    )
    return page("Trail comparison", body, extra_css=_EXTRA_CSS)
