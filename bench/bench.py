"""Benchmarks for the "By the numbers" table. `make bench` runs this and writes results.json.

Rules (STANDARDS 4.13): warm-up first, at least 30 measured runs, a monotonic clock
(perf_counter_ns), p50 and p95 over the runs, never a single or best run, and raw results
committed beside the table.

1. Trajectories asserted per second: parse a C1 trajectory from JSON and run a chain of
   seven checks, as a test would; also from OTLP spans through the OTel loader.
2. Plugin overhead per test: the same generated suite of trajectory tests with `agent_run`
   (plugin on) and with plain `expect` (plugin off); the difference divided by the test count.
3. Provider separation: the sample agent with a fake model fixed at 5 ms per call, timing
   the agent run and the assertions separately, so the library's share is visible.
"""

import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "examples" / "sample_agent"))

from support_agent import run_agent  # noqa: E402

from trajassert import Trajectory, expect, load_c1, load_otel  # noqa: E402

RUNS = 30
WARMUP = 3
FAKE_MODEL_DELAY_S = 0.005
SUITE_TESTS = 200

C1_TEXT = (ROOT / "examples" / "support_refund.trajectory.json").read_text(encoding="utf-8")
OTEL_TEXT = (ROOT / "tests" / "fixtures" / "otel.otlp.json").read_text(encoding="utf-8")


def _percentiles(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
    return {"p50": statistics.median(ordered), "p95": p95, "runs": len(ordered)}


def _chain(run: Trajectory) -> None:
    (
        expect(run)
        .called("lookup_order")
        .never_called("delete_account")
        .called_before("check_refund_policy", "issue_refund")
        .tool_args("issue_refund", where={"order_id": "A-1042"})
        .max_steps(10)
        .final_answer(contains="refund")
        .cost_under(1.0)
    )


def _throughput(load: Callable[[], Trajectory], per_run: int = 500) -> dict[str, Any]:
    """Trajectories per second, measured over RUNS runs of `per_run` load+assert cycles."""
    rates: list[float] = []
    for index in range(WARMUP + RUNS):
        start = time.perf_counter_ns()
        for _ in range(per_run):
            _chain(load())
        elapsed_s = (time.perf_counter_ns() - start) / 1e9
        if index >= WARMUP:
            rates.append(per_run / elapsed_s)
    stats = _percentiles(rates)
    # For throughput, the slow tail is the low rate: report p95 as the 5th percentile rate.
    ordered = sorted(rates)
    stats["p95"] = ordered[max(0, round(0.05 * (len(ordered) - 1)))]
    return stats | {"unit": "trajectories/s", "per_run": per_run}


_SUITE_HEADER = """
import json
from trajassert import load_c1, expect
RUN = load_c1(open({path!r}).read())
"""
_WITH_PLUGIN = """
def test_{i}(agent_run):
    agent_run(RUN).called("lookup_order").never_called("delete_account").max_steps(10)
"""
_WITHOUT_PLUGIN = """
def test_{i}():
    expect(RUN).called("lookup_order").never_called("delete_account").max_steps(10)
"""


def _suite_time(directory: Path, body: str, plugin: bool) -> float:
    test_file = directory / "test_generated.py"
    example = str(ROOT / "examples" / "support_refund.trajectory.json")
    test_file.write_text(
        _SUITE_HEADER.format(path=example) + "".join(body.format(i=i) for i in range(SUITE_TESTS)),
        encoding="utf-8",
    )
    args = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_file)]
    if not plugin:
        args[4:4] = ["-p", "no:trail"]
    start = time.perf_counter_ns()
    subprocess.run(args, cwd=directory, check=True, capture_output=True)
    return (time.perf_counter_ns() - start) / 1e9


def _plugin_overhead() -> dict[str, Any]:
    per_test_ms: list[float] = []
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        for index in range(WARMUP + RUNS):
            with_plugin = _suite_time(directory, _WITH_PLUGIN, plugin=True)
            without = _suite_time(directory, _WITHOUT_PLUGIN, plugin=False)
            if index >= WARMUP:
                per_test_ms.append((with_plugin - without) / SUITE_TESTS * 1000)
    return _percentiles(per_test_ms) | {"unit": "ms/test", "tests_per_suite": SUITE_TESTS}


def _provider_separation() -> dict[str, Any]:
    run_ms: list[float] = []
    assert_ms: list[float] = []
    model_calls = 0
    for index in range(WARMUP + RUNS):
        start = time.perf_counter_ns()
        run = run_agent(
            "refund-damaged",
            "My order A-1042 arrived damaged, please refund it.",
            model_delay_s=FAKE_MODEL_DELAY_S,
        )
        middle = time.perf_counter_ns()
        _chain(run)
        end = time.perf_counter_ns()
        model_calls = sum(step.type == "llm_call" for step in run.steps)
        if index >= WARMUP:
            run_ms.append((middle - start) / 1e6)
            assert_ms.append((end - middle) / 1e6)
    return {
        "fake_model_delay_ms": FAKE_MODEL_DELAY_S * 1000,
        "model_calls": model_calls,
        "agent_run_ms": _percentiles(run_ms),
        "assertions_ms": _percentiles(assert_ms),
    }


def _commit() -> str:
    found = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return found.stdout.strip() or "unknown"


def main() -> int:
    results = {
        "commit": _commit(),
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "machine": f"{platform.machine()}, {os.cpu_count()} CPUs, {platform.system()}, "
        f"Python {platform.python_version()}",
        "command": "make bench",
        "throughput_c1": _throughput(lambda: load_c1(C1_TEXT)),
        "throughput_otel": _throughput(lambda: load_otel(OTEL_TEXT), per_run=200),
        "plugin_overhead": _plugin_overhead(),
        "provider_separation": _provider_separation(),
    }
    out = ROOT / "bench" / "results.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(results, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
