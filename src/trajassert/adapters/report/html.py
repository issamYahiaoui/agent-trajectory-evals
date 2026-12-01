"""A self-contained HTML report: every trajectory step by step, failed checks highlighted.

One file, no scripts, no external assets, so it can be attached to a CI run or served as is.
"""

import json
from collections.abc import Sequence
from html import escape
from typing import Any

from trajassert.application.recording import FinishedTest
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.checks import CheckResult
from trajassert.domain.score import ScoreFile
from trajassert.domain.trajectory import Step

_CSS = """
:root{--bg:#fff;--fg:#1b1f24;--muted:#59636e;--line:#d1d9e0;--ok:#1a7f37;--bad:#cf222e;
--bad-bg:#ffebe9;--rel-bg:#fff8c5;--card:#f6f8fa;--accent:#0969da}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--muted:#9198a1;
--line:#3d444d;--ok:#3fb950;--bad:#f85149;--bad-bg:#3c1618;--rel-bg:#3a2f0b;--card:#151b23;
--accent:#4493f8}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:0}h3{font-size:14px;margin:16px 0 6px}
.muted{color:var(--muted)}.ok{color:var(--ok)}.bad{color:var(--bad)}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0 24px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px}
.stat b{display:block;font-size:20px}
details{border:1px solid var(--line);border-radius:8px;margin:0 0 12px;background:var(--card)}
summary{cursor:pointer;padding:10px 14px;display:flex;gap:10px;align-items:baseline}
.body{padding:0 14px 14px}.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px;background:var(--bg)}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
td code{white-space:pre-wrap;word-break:break-word}
tr.offending{background:var(--bad-bg)}tr.offending td:first-child{box-shadow:inset 3px 0 var(--bad)}
tr.related{background:var(--rel-bg)}
ul.checks{list-style:none;padding:0;margin:0}ul.checks li{padding:2px 0}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
"""


def _json(value: Any, limit: int = 400) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _check_line(result: CheckResult) -> str:
    mark = '<span class="ok">✓</span>' if result.passed else '<span class="bad">✗</span>'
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
    detail = "" if step.type == "llm_call" else _json(step.arguments)
    outcome = (
        f'<span class="bad">{escape(step.error)}</span>'
        if step.error
        else escape(_json(step.result) if step.result is not None else "")
    )
    return (
        f'<tr class="{css}"><td>{step.index}</td><td>{escape(step.type)}</td>'
        f"<td><code>{escape(step.name)}</code></td><td><code>{escape(detail)}</code></td>"
        f"<td><code>{outcome}</code></td><td>{step.duration_ms:.0f}</td></tr>"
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
        f'<div class="wrap"><table><thead><tr><th>#</th><th>type</th><th>name</th>'
        f"<th>arguments</th><th>result</th><th>ms</th></tr></thead><tbody>{rows}</tbody>"
        f"</table></div><p><b>Final answer:</b> {answer}</p>"
    )


def _test(test: FinishedTest) -> str:
    record = test.record
    passed, total = record.counts
    css = "ok" if record.outcome == "passed" else "bad"
    is_open = " open" if record.outcome in ("failed", "error") else ""
    runs = "".join(_run(chain) for chain in test.chains) or '<p class="muted">No runs.</p>'
    return (
        f"<details{is_open}><summary><span class={css}>{escape(record.outcome)}</span>"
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
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Trail report</title><style>{_CSS}</style></head><body><main>"
        f"<h1>👣 Trail report</h1><p class=muted>{score.created_at:%Y-%m-%d %H:%M} UTC{commit}</p>"
        f'<div class="stats">{tiles}</div>{"".join(_test(t) for t in tests)}</main></body></html>\n'
    )
