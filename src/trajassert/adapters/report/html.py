"""A self-contained HTML report: every trajectory step by step, failed checks highlighted.

One file with no external assets, so it can be attached to a CI run or served as is. Black,
white and greys only: a check's state is a shape and a word, never a colour. Dark by default;
the theme switch is an icon on a checkbox, CSS only, so the page stays free of scripts.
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

_CSS_TEMPLATE = """
:root{--page:#0a0a0a;--fill:#141414;--fill-2:#212121;--line:#2e2e2e;--line-strong:#757575;
--ink:#f5f5f5;--ink-secondary:#bdbdbd;--ink-meta:#9a9a9a;--on-ink:#0a0a0a;color-scheme:dark;
--sans:"DM Sans",system-ui,sans-serif;--display:"Outfit",system-ui,sans-serif;
--mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,monospace}
[data-theme="light"],:root:has(#theme-switch:checked){--page:#fff;--fill:#f7f7f7;--fill-2:#eee;--line:#e0e0e0;
--line-strong:#858585;--ink:#111;--ink-secondary:#454545;--ink-meta:#666;--on-ink:#fff;
color-scheme:light}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);
font:400 14px/1.55 var(--sans)}
a{color:inherit;text-underline-offset:3px}
:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;max-width:1200px;
margin:0 auto;padding:16px clamp(16px,3vw,40px);border-bottom:1px solid var(--line)}
.bar .brand{margin-right:auto;font:600 20px/1.2 var(--display);text-decoration:none}
.bar nav{display:flex;gap:16px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
#theme-switch:focus-visible+.theme{outline:2px solid var(--ink);outline-offset:2px}
.bar .theme{display:inline-flex;align-items:center;justify-content:center;width:44px;
height:44px;margin-right:-12px;border-radius:32px;color:var(--ink);cursor:pointer;
--face:__SUN__}
#theme-switch:checked+.theme{--face:__MOON__}
.bar .theme::before{content:"";width:20px;height:20px;background:currentColor;
-webkit-mask:var(--face) center/contain no-repeat;mask:var(--face) center/contain no-repeat}
.bar .theme:hover{background:var(--fill-2)}
main{max-width:1200px;margin:0 auto;padding:40px clamp(16px,3vw,40px) 60px}
h1,h2,h3{font-family:var(--display);font-weight:500;letter-spacing:-0.01em}
h1{font-size:28px;line-height:1.2;margin:0 0 4px}h2{font-size:15px;margin:0;font-weight:500}
h3{font-size:16px;margin:24px 0 8px}p{margin:8px 0}
.muted{color:var(--ink-secondary)}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0 24px}
.stat{background:var(--fill);border:1px solid var(--line);border-radius:16px;padding:12px 16px}
.stat b{display:block;font:500 22px/1.3 var(--display)}
details{border:1px solid var(--line);border-radius:16px;margin:0 0 12px;background:var(--fill)}
summary{cursor:pointer;padding:12px 16px;display:flex;flex-wrap:wrap;gap:8px 12px;
align-items:baseline}
.body{padding:0 16px 16px}.scroll{overflow-x:auto}
.state{display:inline-flex;align-items:center;gap:8px;font-weight:500}
.state::before{content:"";flex:none;width:10px;height:10px;border:2px solid var(--ink);
border-radius:50%}
.state.ok::before{background:var(--ink)}
.state.fail::before{border-radius:0;transform:rotate(45deg)}
table{border-collapse:collapse;width:100%;font-size:13px;background:var(--page)}
th,td{border-bottom:1px solid var(--line);padding:12px 16px;text-align:left;vertical-align:top}
th{color:var(--ink-meta);font-weight:500}
td code{white-space:pre-wrap;word-break:break-word}
.num{text-align:right;font-variant-numeric:tabular-nums}
summary h2{min-width:0;overflow-wrap:anywhere}
tr.offending{background:var(--fill-2)}tr.offending td:first-child{box-shadow:inset 3px 0 var(--ink)}
tr.related td:first-child{box-shadow:inset 3px 0 var(--line-strong)}
.tag{display:inline-block;margin-left:8px;padding:0 8px;border:1px solid var(--line-strong);
border-radius:60px;font:500 11px/18px var(--sans);white-space:nowrap}
tr.offending .tag{background:var(--ink);border-color:var(--ink);color:var(--on-ink)}
ul.checks{list-style:none;padding:0;margin:0}ul.checks li{padding:4px 0}
code{font-family:var(--mono);font-size:12px}
"""


# The theme switch's icons, the same line glyphs the site uses: a sun in dark, a moon in light.
_SVG = "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' "
_SUN = (
    _SVG + "fill='none' stroke='black' stroke-width='1.7' stroke-linecap='round'%3E%3Ccircle "
    "cx='12' cy='12' r='4'/%3E%3Cpath d='M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 "
    "1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4'/%3E%3C/svg%3E\")"
)
_MOON = (
    _SVG + "fill='none' stroke='black' stroke-width='1.7' stroke-linejoin='round'%3E%3Cpath "
    "d='M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z'/%3E%3C/svg%3E\")"
)
_CSS = _CSS_TEMPLATE.replace("__SUN__", _SUN).replace("__MOON__", _MOON)


def _json(value: Any, limit: int = 400) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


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
    detail = "" if step.type == "llm_call" else _json(step.arguments)
    outcome = (
        f"error: {escape(step.error)}"
        if step.error
        else escape(_json(step.result) if step.result is not None else "")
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
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Trail report</title><style>{_CSS}</style></head><body>"
        '<header class="bar"><span class="brand">Trail report</span>'
        '<input type="checkbox" id="theme-switch" class="sr">'
        '<label for="theme-switch" class="theme" title="Light theme">'
        '<span class="sr">Light theme</span></label></header>'
        "<main><h1>Trajectory checks</h1>"
        f'<p class="muted">{score.created_at:%Y-%m-%d %H:%M} UTC{commit}</p>'
        f'<div class="stats">{tiles}</div>{"".join(_test(t) for t in tests)}</main></body></html>\n'
    )
