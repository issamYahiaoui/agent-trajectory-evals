"""The pytest plugin: the `agent_run` fixture, scores, and reports.

Registered through the `pytest11` entry point, so installing `trajassert` is enough.

    def test_refund(agent_run):
        run = agent_run("runs/refund.json")          # any supported format, or a Trajectory
        run.called("lookup_order").never_called("delete_account").cost_under(0.05)

    @pytest.mark.parametrize("run", trajassert.runs("runs/*.json"))  # one test per file
    def test_each_run(agent_run, run):
        agent_run(run).never_called("delete_account")

    def test_mostly_right(agent_run):                # repeated runs, judged by pass rate
        agent_run.many("runs/refund-*.json", min_pass_rate=0.8).called("lookup_order")

Every check in a test runs (soft assertions), the test fails at the end listing each failed
check, and the session writes what was asked for: `--trail-score` (with each run's steps
under `--trail-trajectories`), `--trail-html`, `--trail-otel`. `--trail-redact=REGEX`
(repeatable) masks matches in all of them, and in the failure message, before anything is
written. pytest's own `--junitxml` gets the check counts as test properties.

Under pytest-xdist the workers write nothing: each hands its results to the controller,
which merges them in collection order and writes one score file, report and set of events.
"""

import os
import subprocess
from collections.abc import Generator, Iterable
from pathlib import Path
from typing import Any

import pytest

from trajassert.adapters.loaders import Format, load
from trajassert.adapters.report.html import render_html
from trajassert.application.ports import Judge
from trajassert.application.recording import SuiteRecorder, TestRecorder
from trajassert.assertions import TrajectoryAssertions
from trajassert.domain.redaction import InvalidRedactionPatternError, Redactor
from trajassert.domain.score import Outcome
from trajassert.domain.trajectory import Trajectory
from trajassert.recorded import RecordedRun, expand
from trajassert.repeated import RepeatedRuns

type Source = Trajectory | RecordedRun | str | os.PathLike[str]

_SUITE = pytest.StashKey[SuiteRecorder]()
_ORDER = pytest.StashKey[dict[str, int]]()
_WORKER_KEY = "trajassert"
_TEST = pytest.StashKey[TestRecorder]()
_FIXTURE = "agent_run"


class TrailChecksFailedError(AssertionError):
    """Raised at the end of a test whose `agent_run` checks did not all pass."""


class AgentRun:
    """What the `agent_run` fixture returns: call it with a run to start asserting on it."""

    def __init__(self, recorder: TestRecorder, judge: Judge | None) -> None:
        self._recorder = recorder
        self._judge = judge

    def __call__(
        self, source: Source, *, format: Format | None = None, judge: Judge | None = None
    ) -> TrajectoryAssertions:
        trajectory, origin = _resolve(source, format)
        return self._recorder.open(trajectory, judge=judge or self._judge, source=origin)

    def many(
        self,
        sources: str | os.PathLike[str] | Iterable[Source],
        *,
        min_pass_rate: float,
        format: Format | None = None,
        judge: Judge | None = None,
    ) -> RepeatedRuns:
        """Repeated runs of one task: each check applies to every run, and the test fails
        when the share of runs passing all their checks is below `min_pass_rate`.

        `sources` is a glob pattern (`"runs/refund-*.json"`) or a list of anything
        `agent_run` accepts: trajectories, recorded runs or paths.
        """
        if isinstance(sources, str | os.PathLike):
            found: Iterable[Source] = expand(sources)
        else:
            found = sources
        runs = [_resolve(source, format) for source in found]
        return self._recorder.open_many(
            runs, judge=judge or self._judge, min_pass_rate=min_pass_rate
        )


def _resolve(source: Source, format: Format | None) -> tuple[Trajectory, str | None]:
    """The trajectory behind `source`, and the file it came from when there is one."""
    if isinstance(source, Trajectory):
        return source, None
    if isinstance(source, RecordedRun):
        return source.load(), str(source)
    return load(source, format=format), os.fspath(source)


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("trail", "trajectory assertions (trajassert)")
    group.addoption("--trail-score", metavar="PATH", help="write the JSON score file here")
    group.addoption("--trail-html", metavar="PATH", help="write the HTML report here")
    group.addoption(
        "--trail-trajectories",
        action="store_true",
        help="keep each run's steps in the score file, for `trajassert report BASE HEAD`",
    )
    group.addoption(
        "--trail-otel",
        action="store_true",
        help="emit gen_ai.evaluation.result events over OTLP (needs trajassert[otel])",
    )
    group.addoption(
        "--trail-otel-content",
        action="store_true",
        help="include check messages (may quote arguments and answers) in the events",
    )
    group.addoption(
        "--trail-redact",
        action="append",
        default=[],
        metavar="REGEX",
        help="mask matches of REGEX in failure messages, the score file, the HTML report "
        "and events (repeatable)",
    )
    group.addoption(
        "--trail-commit",
        metavar="SHA",
        help="commit to stamp on results (default: $TRAIL_COMMIT, $GITHUB_SHA, git HEAD)",
    )


def _commit(config: pytest.Config) -> str | None:
    explicit = (
        config.getoption("--trail-commit")
        or os.environ.get("TRAIL_COMMIT")
        or os.environ.get("GITHUB_SHA")
    )
    if explicit:
        return str(explicit)
    try:
        found = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=config.rootpath,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return found.stdout.strip() or None


def pytest_configure(config: pytest.Config) -> None:
    try:
        redactor = Redactor.compile(config.getoption("--trail-redact") or [])
    except InvalidRedactionPatternError as error:
        raise pytest.UsageError(f"--trail-redact: {error}") from error
    config.stash[_SUITE] = SuiteRecorder(
        commit=_commit(config),
        redactor=redactor,
        keep_trajectories=bool(config.getoption("--trail-trajectories")),
    )


def _worker_output(config: pytest.Config) -> dict[str, Any] | None:
    """The dict an xdist worker sends back to the controller, or None outside a worker."""
    output: dict[str, Any] | None = getattr(config, "workeroutput", None)
    return output


def pytest_collection_finish(session: pytest.Session) -> None:
    session.config.stash[_ORDER] = {item.nodeid: i for i, item in enumerate(session.items)}


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any) -> None:
    """xdist controller: merge what a finished worker recorded."""
    # Any: xdist's WorkerController; xdist is optional, so it is not imported here.
    output: dict[str, Any] = getattr(node, "workeroutput", None) or {}
    if dumped := output.get(_WORKER_KEY):
        node.config.stash[_SUITE].merge(dumped)


@pytest.fixture
def trail_judge() -> Judge | None:
    """The judge `agent_run` hands to `.fact()`. Override it in a conftest to supply one."""
    return None


@pytest.fixture
def agent_run(request: pytest.FixtureRequest, trail_judge: Judge | None) -> AgentRun:
    """Load an agent run and assert on what it did. Results feed the score and reports."""
    recorder = TestRecorder(request.node.nodeid)
    request.node.stash[_TEST] = recorder
    return AgentRun(recorder, trail_judge)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    result = yield
    recorder = item.stash.get(_TEST, None)
    suite = item.config.stash.get(_SUITE, None)
    redactor = suite.redactor if suite else Redactor()
    failures = recorder.failure_messages(redactor) if recorder else []
    if failures:
        details = "\n\n".join(failures)
        raise TrailChecksFailedError(f"{len(failures)} trajectory check(s) failed\n\n{details}")
    return result


def _outcome(report: pytest.TestReport) -> Outcome | None:
    if report.when == "call":
        return "passed" if report.passed else "skipped" if report.skipped else "failed"
    if report.when == "setup" and not report.passed:
        return "skipped" if report.skipped else "error"
    return None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    outcome = _outcome(report)
    if outcome is None or _FIXTURE not in getattr(item, "fixturenames", ()):
        return report
    recorder = item.stash.get(_TEST, None) or TestRecorder(item.nodeid)
    order = item.config.stash.get(_ORDER, None)
    index = order.get(item.nodeid, 0) if order else 0
    record = item.config.stash[_SUITE].add(recorder, outcome, call.duration, order=index)
    passed, total = record.counts
    # junitxml reads properties from the teardown report, which copies the item's.
    item.user_properties.extend(
        [("trail.checks_passed", passed), ("trail.checks_total", total)]
        + [("trail.run_id", run.run_id) for run in record.runs]
        + [("trail.pass_rate", f"{r.passed}/{r.total}") for r in recorder.pass_rates()]
    )
    return report


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    suite = config.stash.get(_SUITE, None)
    if suite is None:
        return
    if (worker := _worker_output(config)) is not None:
        worker[_WORKER_KEY] = suite.dump()
        return
    score = suite.score_file()
    if path := config.getoption("--trail-score"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(score.model_dump_json(indent=2) + "\n", encoding="utf-8")
    if path := config.getoption("--trail-html"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(render_html(score, suite.finished), encoding="utf-8")
    if config.getoption("--trail-otel"):
        from trajassert.adapters.telemetry import (  # noqa: PLC0415 - optional extra
            emit_evaluations,
            otlp_logger_provider,
        )

        provider = otlp_logger_provider()
        emit_evaluations(
            provider.get_logger("trajassert"),
            score,
            include_content=bool(config.getoption("--trail-otel-content")),
        )
        provider.shutdown()


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    suite = config.stash.get(_SUITE, None)
    if suite is None or not suite.finished:
        return
    score = suite.score_file()
    passed, total = score.counts
    runs = sum(len(test.record.runs) for test in suite.finished)
    terminalreporter.section("trail")
    terminalreporter.line(
        f"score {score.score:.1%}: {passed}/{total} checks passed "
        f"across {runs} run(s) in {len(suite.finished)} test(s)"
    )
    for test in suite.finished:
        for run in test.record.runs:
            for check in run.checks:
                if not check.passed:
                    step = (
                        f" [step {check.offending_step}]"
                        if check.offending_step is not None
                        else ""
                    )
                    terminalreporter.line(
                        f"  ✗ {test.record.nodeid} · {run.run_id} · {check.name}{step}", red=True
                    )
    for option in ("--trail-score", "--trail-html"):
        if path := config.getoption(option):
            terminalreporter.line(f"{option.removeprefix('--trail-')} written to {path}")
