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

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Trail: trajectory assertions for agents</title>
<meta name="description" content="pytest assertions for what an agent did, not what it said.">
<link rel="icon" href="logo-light.svg">
<style>
:root{{--bg:#fff;--fg:#1f2328;--muted:#59636e;--line:#d1d9e0;--card:#f6f8fa;--accent:#1a7f52}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d1117;--fg:#e6edf3;--muted:#9198a1;
--line:#3d444d;--card:#151b23;--accent:#3fb980}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,sans-serif}}
main{{max-width:960px;margin:0 auto;padding:24px 16px 64px}}
img,video{{max-width:100%;height:auto;border-radius:8px;border:1px solid var(--line)}}
pre{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;
overflow-x:auto}}a{{color:var(--accent)}}.muted{{color:var(--muted)}}
img.banner{{border:0}}.links{{display:flex;flex-wrap:wrap;gap:8px 20px}}
</style></head><body><main>
<picture><source srcset="banner-dark.svg" media="(prefers-color-scheme: dark)">
<img class="banner" src="banner-light.svg"
 alt="Trail: pytest assertions for what an agent did"></picture>
<p class="links"><a href="playground/"><strong>Try it in your browser</strong></a>
<a href="{repo}">Source</a><a href="report.html">Latest report</a>
<a href="score.json">Score file</a><a href="{repo}/blob/main/CHANGELOG.md">Changelog</a>
<span class="muted">version {version}</span></p>
<h2>Demo</h2>
<img src="demo.gif" alt="Trajectory tests passing, a regression failing with the offending
 step marked, and the score diff the GitHub Action posts">
<h2>Walkthrough</h2>
<video src="walkthrough.mp4" controls preload="metadata" poster="demo.png"></video>
<h2>Quickstart</h2>
<pre>{quickstart}</pre>
<p>Runs load from C1 JSON, OpenTelemetry GenAI spans, Pydantic AI, LangGraph, the OpenAI Agents
SDK and the Claude Agent SDK. The GitHub Action posts the score change on every pull request.
The <a href="{repo}#readme">README</a> has the full picture and the limits.</p>
<h2>Latest sample-agent run</h2>
<pre>{summary}</pre>
</main></body></html>
"""

NOT_FOUND = (
    '<!doctype html><meta charset="utf-8"><title>Not found</title>'
    '<p>Not found. <a href="/">Back to Trail</a></p>\n'
)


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
    for name in ("banner-light.svg", "banner-dark.svg", "logo-light.svg", "demo.gif", "demo.png"):
        shutil.copy(ROOT / "assets" / name, DIST / name)
    shutil.copy(ROOT / "docs" / "walkthrough.mp4", DIST / "walkthrough.mp4")
    _playground(_version())
    page = PAGE.format(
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
