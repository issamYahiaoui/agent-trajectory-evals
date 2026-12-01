"""Build the walkthrough's scenes from real command output.

Runs the sample agent's suite on a good build and on a regression, diffs the scores, and
writes one HTML page per scene into demo/walkthrough/out/. record.mjs then plays the pages
in Chromium with captions, records them, and encodes docs/walkthrough.mp4, assets/demo.gif
and assets/demo.png with ffmpeg. Nothing is typed by hand: every terminal frame is output.
"""

import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "out"
REL = OUT.relative_to(ROOT)  # relative paths keep local directories out of the video
PYTHON = sys.executable
ANSI = re.compile(r"\x1b\[([0-9;]*)m")
COLORS = {"31": "#ff7b72", "32": "#3fb950", "33": "#d29922", "36": "#79c0ff", "1": None}

CSS = """
*{box-sizing:border-box}html,body{margin:0;height:100%;background:#0d1117;color:#e6edf3;
font:20px/1.45 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
.stage{position:absolute;inset:0 0 96px 0;padding:36px 48px;overflow:hidden}
pre{margin:0;font:15px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap}
.term{background:#010409;border:1px solid #30363d;border-radius:10px;padding:20px 24px;height:100%;
overflow:hidden}
.prompt{color:#3fb950}
.caption{position:absolute;left:0;right:0;bottom:0;height:96px;display:flex;align-items:center;
padding:0 48px;background:#161b22;border-top:3px solid #2f9e6e;font-size:24px}
.title{display:flex;flex-direction:column;justify-content:center;height:100%;gap:12px}
.title h1{font-size:64px;margin:0}.title p{font-size:28px;color:#9198a1;margin:0}
.card{background:#fff;color:#1f2328;border-radius:10px;padding:24px 28px;font-size:16px}
.card table{border-collapse:collapse;margin-top:12px}.card td,.card th{border:1px solid #d1d9e0;
padding:6px 10px;font-size:14px}.card code{font:13px ui-monospace,monospace;background:#eff1f3;
padding:1px 4px;border-radius:4px}.card h3{margin:0 0 8px}
iframe{width:100%;height:100%;border:0;border-radius:10px;background:#fff}
.k{color:#ff7b72}.s{color:#a5d6ff}.c{color:#9198a1}
"""


def _run(*args: str, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "COLUMNS": "118", **(env or {})},
    )
    return done.stdout + done.stderr


def _ansi_to_html(text: str) -> str:
    out: list[str] = []
    open_spans = 0
    for index, part in enumerate(ANSI.split(text)):
        if index % 2 == 0:
            out.append(html.escape(part))
            continue
        codes = [c for c in part.split(";") if c]
        if not codes or "0" in codes or "39" in codes:
            out.append("</span>" * open_spans)
            open_spans = 0
        for code in codes:
            if code in COLORS:
                style = f"color:{COLORS[code]}" if COLORS[code] else "font-weight:700"
                out.append(f'<span style="{style}">')
                open_spans += 1
    out.append("</span>" * open_spans)
    return "".join(out)


def _code(path: str, start: str, end: str | None = None) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    body = text[text.index(start) : text.index(end) if end else None].rstrip()
    escaped = html.escape(body)
    escaped = re.sub(r"(&quot;.*?&quot;|&#x27;.*?&#x27;)", r'<span class="s">\1</span>', escaped)
    escaped = re.sub(
        r"\b(def|from|import|return|if|not|with|uses|run)\b", r'<span class="k">\1</span>', escaped
    )
    return f'<div class="term"><pre>{escaped}</pre></div>'


def _terminal(command: str, output: str, *, keep: tuple[int, int] | None = None) -> str:
    lines = output.rstrip().splitlines()
    if keep:
        lines = lines[keep[0] : keep[1]]
    body = _ansi_to_html("\n".join(lines))
    prompt = f'<span class="prompt">$</span> {html.escape(command)}'
    return f'<div class="term"><pre>{prompt}\n{body}</pre></div>'


def cell(text: str) -> str:
    """Markdown bold and code spans as HTML."""
    bold = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", bold)


def _markdown_card(markdown: str) -> str:
    rows: list[str] = []
    for line in markdown.splitlines():
        if line.startswith("<!--") or not line.strip() or line.startswith("|---"):
            continue
        if line.startswith("### "):
            rows.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            rows.append("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in cells) + "</tr>")
        else:
            rows.append(f"<p>{cell(line)}</p>")
    text = "".join(rows)
    text = re.sub(r"((?:<tr>.*?</tr>)+)", r"<table>\1</table>", text)
    return f'<div class="card">{text}</div>'


def _page(stage: str, caption: str) -> str:
    return (
        f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
        f'<div class="stage">{stage}</div><div class="caption">{html.escape(caption)}</div>'
        "</body></html>"
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    pytest_args = (
        "-m",
        "pytest",
        "examples/sample_agent",
        "-q",
        "-p",
        "no:cacheprovider",
        "--color=yes",
    )
    good = _run(PYTHON, *pytest_args, f"--trail-score={REL}/base.json")
    bad_env = {"SAMPLE_AGENT_REGRESSION": "skip-policy"}
    bad = _run(PYTHON, *pytest_args, "-k", "outside_the_window", env=bad_env)
    bad_all = _run(
        PYTHON,
        *pytest_args,
        f"--trail-score={REL}/head.json",
        f"--trail-html={REL}/report.html",
        env=bad_env,
    )
    _run(
        PYTHON,
        "-m",
        "trajassert.cli",
        "diff",
        f"{REL}/base.json",
        f"{REL}/head.json",
        "--threshold",
        "0.02",
        "--markdown",
        f"{REL}/comment.md",
    )
    comment = (OUT / "comment.md").read_text(encoding="utf-8")
    failure_start = next(
        i for i, line in enumerate(bad.splitlines()) if "TrailChecksFailedError: " in line
    )
    summary_start = next(i for i, line in enumerate(bad_all.splitlines()) if "= trail =" in line)
    run_cmd = "uv run pytest examples/sample_agent -q"
    scenes = [
        (
            '<div class="title"><h1>👣 Trail</h1><p>pytest assertions for what an agent did, '
            "not just what it said.</p></div>",
            "A walkthrough: test an agent's trajectory, catch a regression, see it on the PR.",
            6,
        ),
        (
            _code(
                "examples/sample_agent/test_support_agent.py",
                "def test_refunds_a_damaged_order",
                "def test_escalates_account_deletion",
            ),
            "Tests assert on what the agent did: which tools, in what order, with what arguments.",
            14,
        ),
        (
            _terminal(run_cmd, good),
            "Every check runs, and the session reports a score: 21 of 21 checks pass.",
            9,
        ),
        (
            _code(
                "examples/sample_agent/support_agent.py",
                "    # SAMPLE_AGENT_REGRESSION",
                "    policy = memory.results",
            ),
            "Now a change slips in: the agent stops checking the refund policy.",
            9,
        ),
        (
            _terminal(
                f"SAMPLE_AGENT_REGRESSION=skip-policy {run_cmd} -k outside_the_window",
                bad,
                keep=(max(0, failure_start), failure_start + 26),
            ),
            "The failure names the expectation and marks the step that broke it: step 3.",
            15,
        ),
        (
            _terminal(
                f"SAMPLE_AGENT_REGRESSION=skip-policy {run_cmd}",
                bad_all,
                keep=(summary_start, None),
            ),
            "The score drops to 81%. Each failed check is listed by test, run and step.",
            10,
        ),
        (
            '<iframe src="report.html#run-refund-late-1"></iframe>',
            "--trail-html writes one self-contained page: each run step by step, failures in red.",
            14,
        ),
        (
            _code(
                "src/trajassert/adapters/loaders/__init__.py", "LOADERS: dict", "_CLAUDE_LINE_TYPES"
            ),
            "Runs load from OpenTelemetry spans, Pydantic AI, LangGraph, OpenAI Agents and Claude.",
            10,
        ),
        (
            _code(
                ".github/workflows/trail.yml",
                "      - name: Trail score diff",
                "      - name: Upload the HTML report",
            ),
            "In CI, the Trail Action runs the suite on the pull request and on its base branch.",
            9,
        ),
        (
            _markdown_card(comment),
            "It posts one comment with the score change, and fails beyond the threshold you set.",
            14,
        ),
        (
            '<div class="title"><h1>def test_x(agent_run):</h1>'
            "<p>agent_run(path).called(...).never_called(...)"
            "</p></div>",
            "Small and typed; CI needs no API keys. github.com/issamYahiaoui/agent-trajectory-evals",  # noqa: E501
            7,
        ),
    ]
    manifest = []
    for number, (stage, caption, seconds) in enumerate(scenes):
        name = f"scene-{number:02d}.html"
        (OUT / name).write_text(_page(stage, caption), encoding="utf-8")
        manifest.append({"file": name, "seconds": seconds})
    (OUT / "scenes.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    sys.stdout.write(f"{len(scenes)} scenes, {sum(s for *_, s in scenes)} s, in {OUT}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
