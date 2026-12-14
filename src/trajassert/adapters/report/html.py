"""A self-contained HTML report: every trajectory step by step, failed checks highlighted.

One file with no external assets, so it can be attached to a CI run or served as is. The
stylesheet and header are shared with the comparison page (`page.py`).
"""

from collections.abc import Sequence
from html import escape

from trajassert.adapters.report.page import clip_json, page
from trajassert.application.recording import FinishedTest
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.checks import CheckResult
from trajassert.domain.score import ScoreFile
from trajassert.domain.trajectory import Step


def _check_line(result: CheckResult) -> str:
    mark = (
        '<span class="state ok">pass</span>'
        if result.passed
        else '<span class="state fail">fail</span>'
    )
    step = f" (step {result.offending_step})" if result.offending_step is not None else ""
    return (
        f"<li>{mark} <code>{escape(result.name)}</code>{escape(step)} "
        f'<span class="muted">{escape(result.message)}</span></li>'
    )


def _row(step: Step, failed: Sequence[CheckResult]) -> str:
    css = ""
    if any(r.offending_step == step.index for r in failed):
        css = "offending"
    elif any(step.index in r.related_steps for r in failed):
        css = "related"
    detail = "" if step.type == "llm_call" else clip_json(step.arguments)
    outcome = (
        f"error: {escape(step.error)}"
        if step.error
        else escape(clip_json(step.result) if step.result is not None else "")
    )
    tag = f' <span class="tag">{css} step</span>' if css else ""
    return (
        f'<tr class="{css}"><td>{step.index}</td><td>{escape(step.type)}</td>'
        f"<td><code>{escape(step.name)}</code>{tag}</td><td><code>{escape(detail)}</code></td>"
        f"<td><code>{outcome}</code></td><td class='num'>{step.duration_ms:.0f}</td></tr>"
    )


def _run(chain: TrajectoryAssertions) -> str:
    run = chain.trajectory
    failed = [r for r in chain.results if not r.passed]
    rows = "".join(_row(step, failed) for step in run.steps)
    answer = escape(run.final_answer) if run.final_answer is not None else "<i>none</i>"
    return (
        f'<h3 id="run-{escape(run.run_id, quote=True)}">Run <code>{escape(run.run_id)}</code> '
        f'<span class="muted">task {escape(run.task_id)} · {escape(run.harness)} · '
        f"{escape(run.model)} · {run.stop_reason} · ${run.usage.cost_usd:.4f}</span></h3>"
        f'<ul class="checks">{"".join(_check_line(r) for r in chain.results)}</ul>'
        f'<div class="scroll"><table><thead><tr><th>#</th><th>type</th><th>name</th>'
        f"<th>arguments</th><th>result</th><th class='num'>ms</th></tr></thead>"
        f"<tbody>{rows}</tbody>"
        f"</table></div><p><b>Final answer:</b> {answer}</p>"
    )


def _test(test: FinishedTest) -> str:
    record = test.record
    passed, total = record.counts
    css = "ok" if record.outcome == "passed" else "fail"
    is_open = " open" if record.outcome in ("failed", "error") else ""
    runs = "".join(_run(chain) for chain in test.chains) or '<p class="muted">No runs.</p>'
    return (
        f'<details{is_open}><summary><span class="state {css}">{escape(record.outcome)}</span>'
        f"<h2><code>{escape(record.nodeid)}</code></h2>"
        f'<span class="muted">{passed}/{total} checks · {record.duration_s:.2f}s</span>'
        f'</summary><div class="body">{runs}</div></details>'
    )


def render_html(score: ScoreFile, tests: Sequence[FinishedTest]) -> str:
    """The full report page for one pytest session."""
    passed, total = score.counts
    failed_tests = sum(t.record.outcome in ("failed", "error") for t in tests)
    commit = f" · commit <code>{escape(score.commit[:12])}</code>" if score.commit else ""
    stats = [
        ("Score", f"{score.score:.1%}"),
        ("Checks passed", f"{passed}/{total}"),
        ("Tests", str(len(tests))),
        ("Failed tests", str(failed_tests)),
        ("Runs", str(sum(len(t.chains) for t in tests))),
    ]
    tiles = "".join(
        f'<div class="stat"><span class="muted">{k}</span><b>{v}</b></div>' for k, v in stats
    )
    body = (
        "<h1>Trajectory checks</h1>"
        f'<p class="muted">{score.created_at:%Y-%m-%d %H:%M} UTC{commit}</p>'
        f'<div class="stats">{tiles}</div>{"".join(_test(t) for t in tests)}'
    )
    return page("Trail report", body)
