"""Build the static site Cloudflare serves: site/dist/.

One page with the pitch, the demo, the walkthrough video, quickstart and links, plus the
latest HTML report and score file from the sample agent, generated here so the site always
shows what the released code does. Run with `make site`.

The playground (site/playground/) is copied to /playground/ with this version's wheel, which
the page loads into Pyodide, and presets.json: each example with the result the package gives
for it now, shown while the live engine loads.
"""

import html
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from trajassert.playground import evaluate

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / "dist"
REPO = "https://github.com/issamYahiaoui/agent-trajectory-evals"
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/"
REFUND_CHECKS = """called("lookup_order")
called_before("check_refund_policy", "issue_refund")
tool_args("issue_refund", where={"order_id": "A-1042", "amount": 59.0})
never_called("delete_account")
max_steps(8)
final_answer(contains=["refund", "A-1042"])
cost_under(0.01)
"""
PRESETS = (
    ("Refund that follows policy", "examples/support_refund.trajectory.json", REFUND_CHECKS),
    (
        "Refund before the policy check",
        "examples/support_refund_skips_policy.trajectory.json",
        REFUND_CHECKS,
    ),
    (
        "OpenTelemetry spans",
        "tests/fixtures/otel.otlp.json",
        """# Spans in the OpenTelemetry GenAI format load the same way.
called("lookup_order", times=1)
called_before("check_refund_policy", "issue_refund")
final_answer(contains="R-77")
""",
    ),
)
QUICKSTART = """pip install "trajassert @ git+https://github.com/issamYahiaoui/agent-trajectory-evals"

# test_agent.py
def test_refund(agent_run):
    agent_run("runs/refund.json").called("lookup_order").never_called("delete_account")

pytest --trail-html=report.html"""

HEADER = f"""<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="wrap">
<a class="brand" href="/">Trail</a>
<nav aria-label="Links"><a href="{REPO}" data-keep>GitHub</a>
<a href="https://agent-stack.mr-issam-yahiaoui.workers.dev" data-keep>All projects</a></nav>
<button type="button" class="theme" data-theme-toggle>Light</button>
</div></header>"""
HEAD = """<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="/favicon.svg">
<link rel="stylesheet" href="/ink.css">
<link rel="stylesheet" href="/trail.css">
<script src="/theme.js"></script>"""

PAGE = """<!doctype html>
<html lang="en"><head>{head}
<title>Trail: trajectory assertions for agents</title>
<meta name="description" content="pytest assertions for what an agent did, not what it said.">
</head><body>
{header}
<main id="main" class="wrap">
<section class="hero">
<p class="eyebrow">Python library · pytest plugin · GitHub Action</p>
<h1>Assert what your agent <span class="fade">did</span>, not just what it said.</h1>
<p class="lead">Trail checks which tools an agent called, in what order and with what
arguments, from a recorded run. The GitHub Action posts the score change on every pull
request.</p>
<div class="actions"><a class="btn arrow" href="/playground/">Try it in your browser</a>
<a class="btn outline" href="{repo}#readme">Read the README</a></div>
</section>
<section class="section" aria-labelledby="demo">
<h2 id="demo">Demo</h2>
<img class="media" src="/demo.gif" width="960" height="540" alt="Trajectory tests passing, a
 regression failing with the offending step marked, and the score diff the GitHub Action posts">
</section>
<section class="section" aria-labelledby="walkthrough">
<h2 id="walkthrough">Walkthrough</h2>
<video class="media" src="/walkthrough.mp4" controls preload="metadata" poster="/demo.png"
 width="1280" height="720"></video>
</section>
<section class="section" aria-labelledby="quickstart">
<h2 id="quickstart">Quickstart</h2>
<pre class="out">{quickstart}</pre>
<p class="muted">Runs load from C1 JSON, OpenTelemetry GenAI spans, Pydantic AI, LangGraph, the
OpenAI Agents SDK and the Claude Agent SDK. The <a href="{repo}#readme">README</a> has the full
picture and the limits.</p>
</section>
<section class="section" aria-labelledby="latest">
<h2 id="latest">Latest sample-agent run</h2>
<pre class="out">{summary}</pre>
<p class="links"><a href="/report.html">HTML report</a><a href="/score.json">Score file</a>
<a href="{repo}/blob/main/CHANGELOG.md">Changelog</a></p>
</section>
</main>
<footer class="foot"><div class="wrap"><span>trajassert {version}</span>
<span>MIT licence · <a href="{repo}">Source</a></span></div></footer>
</body></html>
"""

NOT_FOUND = f"""<!doctype html>
<html lang="en"><head>{HEAD}
<title>Not found · Trail</title>
</head><body>
{HEADER}
<main id="main" class="wrap"><section class="hero">
<p class="eyebrow">404</p>
<h1>Not found</h1>
<p class="lead">There is no page at this address.</p>
<div class="actions"><a class="btn" href="/">Back to Trail</a>
<a class="btn outline" href="/playground/">Open the playground</a></div>
</section></main>
</body></html>
"""

SHARED = ("ink.css", "fonts", "trail.css", "theme.js", "favicon.svg")
REPORT_TITLE = '<span class="brand">Trail report</span>'
SITE_REPORT_TITLE = (
    '<a class="brand" href="/">Trail</a><span class="muted">Report</span>'
    f'<nav><a href="{REPO}">GitHub</a>'
    '<a href="https://agent-stack.mr-issam-yahiaoui.workers.dev">All projects</a></nav>'
)


def _site_report(path: Path) -> None:
    """Give the generated report the site's header, stylesheet and fonts.

    The report stays a self-contained file everywhere else; on the site it also loads ink.css
    (for the fonts) before its own styles, and the plain title becomes the site header.
    """
    page = path.read_text(encoding="utf-8")
    for marker, replacement in (
        (
            "<style>",
            '<link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/ink.css"><style>',
        ),
        (REPORT_TITLE, SITE_REPORT_TITLE),
    ):
        if marker not in page:
            raise SystemExit(f"report.html has changed: {marker!r} not found")
        page = page.replace(marker, replacement, 1)
    path.write_text(page, encoding="utf-8")


def _version() -> str:
    for line in (ROOT / "pyproject.toml").read_text(encoding="utf-8").splitlines():
        if line.startswith("version = "):
            return line.split('"')[1]
    return "unknown"


def _playground(version: str) -> None:
    out = DIST / "playground"
    shutil.copytree(ROOT / "site" / "playground", out)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["uv", "build", "--wheel", "--out-dir", tmp], cwd=ROOT, check=True)
        (wheel,) = Path(tmp).glob("trajassert-*.whl")
        shutil.copy(wheel, out / wheel.name)
    presets: list[dict[str, object]] = []
    for title, path, assertions in PRESETS:
        trajectory = (ROOT / path).read_text(encoding="utf-8")
        result = evaluate(trajectory, assertions)
        presets.append(
            {
                "title": title,
                "trajectory": trajectory,
                "assertions": assertions,
                "recorded": result.model_dump(mode="json"),
            }
        )
    config = {"version": version, "wheel": wheel.name, "pyodide": PYODIDE, "presets": presets}
    (out / "presets.json").write_text(json.dumps(config), encoding="utf-8")


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "examples/sample_agent",
            "-q",
            "-p",
            "no:cacheprovider",
            f"--trail-score={DIST / 'score.json'}",
            f"--trail-html={DIST / 'report.html'}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    summary = next(
        (line for line in done.stdout.splitlines() if line.startswith("score ")), "no score"
    )
    for name in SHARED:
        source = ROOT / "site" / name
        if source.is_dir():
            shutil.copytree(source, DIST / name)
        else:
            shutil.copy(source, DIST / name)
    for name in ("demo.gif", "demo.png"):
        shutil.copy(ROOT / "assets" / name, DIST / name)
    _site_report(DIST / "report.html")
    shutil.copy(ROOT / "docs" / "walkthrough.mp4", DIST / "walkthrough.mp4")
    _playground(_version())
    page = PAGE.format(
        head=HEAD,
        header=HEADER,
        repo=REPO,
        version=html.escape(_version()),
        quickstart=html.escape(QUICKSTART),
        summary=html.escape(summary),
    )
    (DIST / "index.html").write_text(page, encoding="utf-8")
    (DIST / "404.html").write_text(NOT_FOUND, encoding="utf-8")
    sys.stdout.write(f"site built in {DIST} ({summary})\n")
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
