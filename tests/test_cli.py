"""The trajassert command line."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trajassert.cli import main
from trajassert.domain.score import CheckRecord, RunRecord, ScoreFile, TestRecord

FIXTURES = Path(__file__).parent / "fixtures"


def _score(path: Path, *passed: bool) -> Path:
    run = RunRecord(
        run_id="r",
        task_id="t",
        harness="h",
        model="m",
        steps=1,
        cost_usd=0,
        checks=[CheckRecord(name=f"c{i}", passed=p, message="") for i, p in enumerate(passed)],
    )
    score = ScoreFile(
        created_at=datetime.now(UTC),
        tests=[TestRecord(nodeid="t", outcome="passed", duration_s=0, runs=[run])],
    )
    path.write_text(score.model_dump_json(), encoding="utf-8")
    return path


def test_diff_passes_and_writes_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = _score(tmp_path / "base.json", True, True)
    head = _score(tmp_path / "head.json", True, True)
    assert main(["diff", str(base), str(head), "--markdown", str(tmp_path / "c.md")]) == 0
    assert "No test changed score." in (tmp_path / "c.md").read_text()
    assert "Trail score" in capsys.readouterr().out


def test_diff_fails_beyond_threshold(tmp_path: Path) -> None:
    base = _score(tmp_path / "base.json", True, True)
    head = _score(tmp_path / "head.json", True, False)
    assert main(["diff", str(base), str(head), "--threshold", "0.6"]) == 0
    assert main(["diff", str(base), str(head), "--threshold", "0.1"]) == 1


def test_diff_without_base(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    head = _score(tmp_path / "head.json", True, False)
    missing = str(tmp_path / "missing.json")
    assert main(["diff", missing, str(head), "--missing-base-ok", "--threshold", "0"]) == 0
    assert "no base score to compare with yet." in capsys.readouterr().out


def test_diff_reports_bad_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "bad.json").write_text("{}", encoding="utf-8")
    assert main(["diff", str(tmp_path / "bad.json"), str(tmp_path / "missing.json")]) == 2
    assert capsys.readouterr().err.startswith("trajassert: ")


def test_convert(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = FIXTURES / "claude_agent_sdk.stream.jsonl"
    assert main(["convert", str(source), "--task-id", "refund"]) == 0
    run = json.loads(capsys.readouterr().out)
    assert run["task_id"] == "refund"
    assert run["harness"] == "claude-agent-sdk"
    out = tmp_path / "run.json"
    assert (
        main(["convert", str(FIXTURES / "otel.otlp.json"), "--format", "otel", "-o", str(out)]) == 0
    )
    assert json.loads(out.read_text())["schema_version"] == "1"
    assert main(["convert", str(FIXTURES / "otel.otlp.json"), "--format", "c1"]) == 2
