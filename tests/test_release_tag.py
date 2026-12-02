"""The release workflow moves ``v0`` to each new ``v0.x.y`` tag (scripts/move_major_tag.py)."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "move_major_tag.py"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _release(clone: Path, version: str) -> str:
    _git(clone, "commit", "--allow-empty", "-m", f"feat: {version}")
    _git(clone, "tag", "-a", f"v{version}", "-m", version)
    return _git(clone, "rev-parse", "HEAD")


def _move(clone: Path, version: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), version],
        cwd=clone,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(remote))
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(remote), str(work))
    return work


def test_v0_follows_each_release_on_the_remote(clone: Path) -> None:
    first = _release(clone, "0.1.0")
    assert _move(clone, "0.1.0").returncode == 0
    assert _git(clone, "ls-remote", "origin", "refs/tags/v0").startswith(first)

    second = _release(clone, "0.2.0")
    moved = _move(clone, "0.2.0")
    assert moved.returncode == 0, moved.stderr
    assert moved.stdout.strip().endswith("v0 -> v0.2.0")
    assert _git(clone, "ls-remote", "origin", "refs/tags/v0").startswith(second)


def test_rejects_a_version_that_is_not_a_release(clone: Path) -> None:
    _release(clone, "0.1.0")
    failed = _move(clone, "0.1")
    assert failed.returncode != 0
    assert "not a release version: '0.1'" in failed.stderr
