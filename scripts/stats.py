"""Generate the README's "By the numbers" table. Numbers come from here, never typed.

    python scripts/stats.py           measure, write stats/stats.json, rewrite the README table
    python scripts/stats.py --check   fail if the README table is stale, or if line counts,
                                      test count or dependency count no longer match the code

Size uses `scc`; tests, coverage and suite wall time come from coverage.py and pytest's
JUnit XML; performance rows come from bench/results.json (`make bench`). The Docker image size
is read from the local `trail:local` image when Docker is available, and kept from the last
measurement otherwise.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
STATS = ROOT / "stats" / "stats.json"
BENCH = ROOT / "bench" / "results.json"
START, END = "<!-- STATS:START -->", "<!-- STATS:END -->"
HEAD_START, HEAD_END = "<!-- HEADLINE:START -->", "<!-- HEADLINE:END -->"


def _run(*args: str) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True).stdout


def _loc(path: str) -> dict[str, int]:
    rows: list[dict[str, Any]] = json.loads(_run("scc", "--format", "json", path))
    python = next((row for row in rows if row["Name"] == "Python"), {"Code": 0, "Count": 0})
    return {"code": int(python["Code"]), "files": int(python["Count"])}


def _deterministic() -> dict[str, Any]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    names = [dep.split(">")[0].split("=")[0].split("[")[0] for dep in project["dependencies"]]
    return {
        "source": _loc("src"),
        "tests": _loc("tests"),
        "runtime_dependencies": sorted(names),
    }


def _suite() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        junit = Path(tmp) / "junit.xml"
        cov = Path(tmp) / "coverage.json"
        start = time.perf_counter()
        _run(
            "coverage", "run", "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}"
        )
        wall = time.perf_counter() - start
        _run("coverage", "json", "-o", str(cov))
        suite = ET.parse(junit).getroot().find("testsuite")
        assert suite is not None
        totals = json.loads(cov.read_text())["totals"]
    return {
        "count": int(suite.get("tests", 0)),
        "line_coverage": round(100 * totals["covered_lines"] / totals["num_statements"], 1),
        "wall_s": round(wall, 2),
    }


def _image_mb(previous: dict[str, Any]) -> float | None:
    if shutil.which("docker"):
        found = subprocess.run(
            ["docker", "image", "inspect", "trail:local", "--format", "{{.Size}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if found.returncode == 0:
            return round(int(found.stdout.strip()) / 1e6)
    return previous.get("docker_image_mb")


def _fmt(number: float) -> str:
    return f"{number:,.0f}" if number >= 100 else f"{number:.2f}"


def render(stats: dict[str, Any], bench: dict[str, Any]) -> str:
    deps = stats["runtime_dependencies"]
    c1, otel = bench["throughput_c1"], bench["throughput_otel"]
    over = bench["plugin_overhead"]
    sep = bench["provider_separation"]
    suite = stats["suite"]
    image = f"{stats['docker_image_mb']} MB" if stats.get("docker_image_mb") else "not measured"
    rows = [
        (
            "Source",
            f"{stats['source']['code']:,} lines of Python in {stats['source']['files']} files",
            "`scc src`",
        ),
        (
            "Tests",
            f"{stats['tests']['code']:,} lines of Python in {stats['tests']['files']} files",
            "`scc tests`",
        ),
        (
            "Test suite",
            f"{suite['count']} tests, {suite['line_coverage']}% line coverage, {suite['wall_s']} s",
            "`make stats`: coverage.py and pytest JUnit XML, wall clock",
        ),
        ("Runtime dependencies", f"{len(deps)} ({', '.join(deps)})", "`[project.dependencies]`"),
        (
            "Docker image",
            image,
            "`docker image inspect` of the demo image (`docker compose build`)",
        ),
        (
            "Trajectories asserted per second, C1 JSON",
            f"p50 {_fmt(c1['p50'])}/s, p95 {_fmt(c1['p95'])}/s",
            f"parse + 7 checks, {c1['runs']} runs of {c1['per_run']}; p95 is the slow-tail rate",
        ),
        (
            "Trajectories asserted per second, OTel spans",
            f"p50 {_fmt(otel['p50'])}/s, p95 {_fmt(otel['p95'])}/s",
            f"OTLP JSON load + 7 checks, {otel['runs']} runs of {otel['per_run']}",
        ),
        (
            "Plugin overhead per test",
            f"p50 {over['p50']:.3f} ms, p95 {over['p95']:.3f} ms",
            f"{over['tests_per_suite']} tests with `agent_run` minus the same with plain `expect`, "
            f"{over['runs']} paired runs",
        ),
        (
            "Sample agent test, 5 ms fake model",
            f"run p50 {sep['agent_run_ms']['p50']:.1f} ms, assertions p50 "
            f"{sep['assertions_ms']['p50']:.3f} ms",
            f"{sep['model_calls']} model calls at a fixed {sep['fake_model_delay_ms']:.0f} ms, "
            f"{sep['agent_run_ms']['runs']} runs",
        ),
    ]
    lines = [
        START,
        "| Metric | Value | How it was measured |",
        "|---|---|---|",
        *(f"| {name} | {value} | {how} |" for name, value, how in rows),
        "",
        f"<sub>Generated by `make stats` from [`stats/stats.json`](stats/stats.json) and "
        f"[`bench/results.json`](bench/results.json). Benchmarks: `{bench['command']}` on "
        f"{bench['machine']}, commit `{bench['commit']}`, {bench['date']}.</sub>",
        END,
    ]
    return "\n".join(lines)


def render_headline(bench: dict[str, Any]) -> str:
    c1, over = bench["throughput_c1"], bench["plugin_overhead"]
    return "\n".join(
        [
            HEAD_START,
            "A trajectory is parsed from C1 JSON and checked against seven assertions at a median",
            f"of **{_fmt(c1['p50'])} trajectories per second**, and the pytest plugin adds a "
            f"median **{over['p50']:.2f} ms per test**. Reproduce with `{bench['command']}`; the",
            "raw results are in [`bench/results.json`](bench/results.json), with the machine",
            f"({bench['machine']}), commit `{bench['commit']}` and date ({bench['date']}).",
            HEAD_END,
        ]
    )


def _between(text: str, start: str, end: str, block: str) -> str:
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return head + block + tail


def _replace_table(readme: str, stats: dict[str, Any], bench: dict[str, Any]) -> str:
    readme = _between(readme, START, END, render(stats, bench))
    return _between(readme, HEAD_START, HEAD_END, render_headline(bench))


def main(argv: list[str]) -> int:
    bench = json.loads(BENCH.read_text(encoding="utf-8"))
    previous: dict[str, Any] = json.loads(STATS.read_text()) if STATS.exists() else {}
    readme = README.read_text(encoding="utf-8")
    if "--check" in argv:
        fresh = _deterministic()
        stale = [key for key, value in fresh.items() if previous.get(key) != value]
        expected = _replace_table(readme, previous, bench)
        if stale or expected != readme:
            sys.stderr.write(
                f"README numbers are out of date (changed: {stale or ['table']}); run make stats\n"
            )
            return 1
        sys.stdout.write("README numbers are up to date\n")
        return 0
    stats = _deterministic() | {"suite": _suite()}
    stats["docker_image_mb"] = _image_mb(previous)
    STATS.parent.mkdir(exist_ok=True)
    STATS.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    README.write_text(_replace_table(readme, stats, bench), encoding="utf-8")
    sys.stdout.write(render(stats, bench) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
