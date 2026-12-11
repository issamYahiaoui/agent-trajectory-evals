"""The base score from the newest stored artifact: choice, use case, GitHub adapter, CLI."""

import io
import json
import threading
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import SecretStr

from trajassert.adapters.github_artifacts import (
    MAX_UNPACKED_BYTES,
    GitHubArtifacts,
    GitHubSettings,
)
from trajassert.application.base_score import NoBaseScore, stored_base_score
from trajassert.application.ports import ArtifactStoreError
from trajassert.cli import main
from trajassert.domain.artifacts import Artifact, newest_for_branch
from trajassert.domain.score import CheckRecord, RunRecord, ScoreFile, TestRecord

REPO_ID = 7


def _artifact(
    id: int,
    *,
    day: int = 1,
    branch: str | None = "main",
    expired: bool = False,
    from_fork: bool = False,
    commit: str | None = "abc123",
) -> Artifact:
    return Artifact(
        id=id,
        name="trail-score",
        created_at=datetime(2026, 12, day, tzinfo=UTC),
        expired=expired,
        branch=branch,
        commit=commit,
        from_fork=from_fork,
        download_url=f"https://example.test/{id}.zip",
    )


def _score_json(*passed: bool, commit: str | None = None) -> bytes:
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
        commit=commit,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        tests=[TestRecord(nodeid="t", outcome="passed", duration_s=0, runs=[run])],
    )
    return score.model_dump_json().encode()


# Choosing the artifact -------------------------------------------------------------------------


def test_newest_for_branch_takes_the_newest_on_that_branch() -> None:
    artifacts = [_artifact(1, day=1), _artifact(2, day=3), _artifact(3, day=2)]
    assert newest_for_branch(artifacts, "main") == artifacts[1]


@pytest.mark.parametrize(
    "skipped",
    [
        _artifact(9, day=9, branch="build"),
        _artifact(9, day=9, branch=None),
        _artifact(9, day=9, expired=True),
        _artifact(9, day=9, from_fork=True),
    ],
    ids=["other-branch", "no-branch", "expired", "fork"],
)
def test_newest_for_branch_skips_unusable_artifacts(skipped: Artifact) -> None:
    usable = _artifact(1, day=1)
    assert newest_for_branch([skipped, usable], "main") == usable
    assert newest_for_branch([skipped], "main") is None


# The use case, with a fake store ---------------------------------------------------------------


class FakeStore:
    def __init__(self, artifacts: list[Artifact], files: dict[int, dict[str, bytes]]) -> None:
        self.artifacts = artifacts
        self.contents = files
        self.downloads: list[int] = []

    def named(self, name: str) -> list[Artifact]:
        return [a for a in self.artifacts if a.name == name]

    def files(self, artifact: Artifact) -> dict[str, bytes]:
        self.downloads.append(artifact.id)
        return self.contents[artifact.id]


def test_stored_base_score_reads_the_newest_artifact() -> None:
    store = FakeStore(
        [_artifact(1, day=1), _artifact(2, day=2, commit="def456")],
        {1: {"head.json": _score_json(False)}, 2: {"head.json": _score_json(True, True)}},
    )
    found = stored_base_score(store, name="trail-score", branch="main")
    assert found.artifact.id == 2
    assert found.score.score == 1.0
    assert found.score.commit == "def456"  # stamped from the run when the file has none
    assert store.downloads == [2]


def test_stored_base_score_keeps_the_commit_in_the_file() -> None:
    store = FakeStore([_artifact(1)], {1: {"head.json": _score_json(True, commit="fff")}})
    assert stored_base_score(store, name="trail-score", branch="main").score.commit == "fff"


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ({"report.html": b"<html>"}, "holds 0 JSON files"),
        ({"a.json": b"{}", "b.json": b"{}"}, "holds 2 JSON files"),
        ({"head.json": b'{"tests": "nope"}'}, "is not a Trail score file"),
    ],
    ids=["no-json", "two-json", "invalid"],
)
def test_stored_base_score_rejects_unusable_contents(files: dict[str, bytes], reason: str) -> None:
    store = FakeStore([_artifact(1)], {1: files})
    with pytest.raises(NoBaseScore, match=reason):
        stored_base_score(store, name="trail-score", branch="main")


def test_stored_base_score_without_an_artifact_names_the_branch() -> None:
    store = FakeStore([_artifact(1, branch="build")], {})
    with pytest.raises(NoBaseScore, match="no unexpired 'trail-score' artifact from branch 'main'"):
        stored_base_score(store, name="trail-score", branch="main")
    assert store.downloads == []


# The GitHub adapter against a local server -----------------------------------------------------


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class _GitHub(BaseHTTPRequestHandler):
    """Lists artifacts, redirects each download to /blob/{id} like the real API does."""

    listing: ClassVar[Any] = {"artifacts": []}
    blobs: ClassVar[dict[str, bytes]] = {}
    status: ClassVar[int] = 200
    seen: ClassVar[list[tuple[str, str | None]]] = []

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        type(self).seen.append((self.path, self.headers["authorization"]))
        if self.status != 200:
            self._send(self.status, b'{"message": "boom"}')
        elif self.path.startswith("/api/repos/o/r/actions/artifacts?"):
            self._send(200, json.dumps(self.listing).encode())
        elif self.path.endswith("/zip"):
            self.send_response(302)
            self.send_header("location", "/blob/" + self.path.split("/")[-2])
            self.send_header("content-length", "0")
            self.end_headers()
        elif self.path.startswith("/blob/"):
            self._send(200, self.blobs[self.path.removeprefix("/blob/")], "application/zip")
        else:
            self._send(404, b"{}")


@pytest.fixture
def github() -> Iterator[str]:
    _GitHub.listing = {"artifacts": []}
    _GitHub.blobs = {}
    _GitHub.status = 200
    _GitHub.seen = []
    httpd = HTTPServer(("127.0.0.1", 0), _GitHub)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/api"
    httpd.shutdown()


def _listed(api: str, id: int, *, branch: str, head_repo: int = REPO_ID, day: int = 1) -> Any:
    return {
        "id": id,
        "node_id": "x",
        "name": "trail-score",
        "size_in_bytes": 10,
        "archive_download_url": f"{api}/repos/o/r/actions/artifacts/{id}/zip",
        "expired": False,
        "created_at": f"2026-12-{day:02d}T06:00:00Z",
        "expires_at": "2027-03-01T06:00:00Z",
        "workflow_run": {
            "id": 1,
            "repository_id": REPO_ID,
            "head_repository_id": head_repo,
            "head_branch": branch,
            "head_sha": f"sha{id}",
        },
    }


def _store(api: str, token: str = "t0ken") -> GitHubArtifacts:
    return GitHubArtifacts(
        GitHubSettings(repository="o/r", api_url=api, token=SecretStr(token), timeout_s=5)
    )


def test_github_artifacts_lists_and_downloads(github: str) -> None:
    _GitHub.listing = {
        "total_count": 2,
        "artifacts": [
            _listed(github, 5, branch="main", head_repo=99, day=3),
            _listed(github, 4, branch="main", day=2),
        ],
    }
    _GitHub.blobs = {"4": _zip({"head.json": _score_json(True)})}
    store = _store(github)
    artifacts = store.named("trail-score")
    assert [(a.id, a.from_fork, a.commit) for a in artifacts] == [
        (5, True, "sha5"),
        (4, False, "sha4"),
    ]
    found = stored_base_score(store, name="trail-score", branch="main")
    assert found.artifact.id == 4
    assert found.score.commit == "sha4"
    listing, download, blob = _GitHub.seen[-3:]
    assert "name=trail-score" in listing[0]
    assert listing[1] == download[1] == "Bearer t0ken"
    assert blob == ("/blob/4", None)  # the token never follows the redirect


def test_github_artifacts_maps_http_errors(github: str) -> None:
    _GitHub.status = 500
    with pytest.raises(ArtifactStoreError, match="failed"):
        _store(github).named("trail-score")


def test_github_artifacts_rejects_an_unexpected_listing(github: str) -> None:
    _GitHub.listing = {"items": []}
    with pytest.raises(ArtifactStoreError, match="unexpected artifact listing"):
        _store(github).named("trail-score")


def test_github_artifacts_rejects_a_bad_zip(github: str) -> None:
    _GitHub.listing = {"artifacts": [_listed(github, 4, branch="main")]}
    _GitHub.blobs = {"4": b"not a zip"}
    store = _store(github, token="")
    with pytest.raises(ArtifactStoreError, match="is not a zip"):
        store.files(store.named("trail-score")[0])
    assert all(auth is None for _, auth in _GitHub.seen)  # no token, no header


def test_github_artifacts_caps_the_unpacked_size(github: str) -> None:
    _GitHub.listing = {"artifacts": [_listed(github, 4, branch="main")]}
    _GitHub.blobs = {"4": _zip({"head.json": b" " * (MAX_UNPACKED_BYTES + 1)})}
    store = _store(github)
    with pytest.raises(ArtifactStoreError, match="unpacks to more than"):
        store.files(store.named("trail-score")[0])


def test_github_artifacts_needs_a_repository() -> None:
    with pytest.raises(ArtifactStoreError, match="no repository"):
        GitHubArtifacts(GitHubSettings(repository=""))


def test_github_settings_read_the_actions_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_API_URL", "https://ghe.example/api/v3")
    monkeypatch.setenv("GH_TOKEN", "from-gh")
    settings = GitHubSettings()
    assert (settings.repository, settings.api_url) == ("o/r", "https://ghe.example/api/v3")
    assert settings.token.get_secret_value() == "from-gh"


# The CLI -------------------------------------------------------------------------------------


@pytest.fixture
def actions_env(github: str, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("GITHUB_API_URL", github)
    monkeypatch.setenv("GITHUB_REPOSITORY", "elsewhere/repo")
    monkeypatch.setenv("GITHUB_TOKEN", "t0ken")
    return github


def test_cli_base_score_writes_the_file(
    actions_env: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _GitHub.listing = {"artifacts": [_listed(actions_env, 4, branch="main")]}
    _GitHub.blobs = {"4": _zip({"head.json": _score_json(True, False)})}
    out = tmp_path / "base.json"
    assert main(["base-score", "--branch", "main", "--repo", "o/r", "-o", str(out)]) == 0
    assert ScoreFile.model_validate_json(out.read_text()).score == 0.5
    assert "base score from artifact 4" in capsys.readouterr().out


def test_cli_base_score_exits_1_when_there_is_none(
    actions_env: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _GitHub.listing = {"artifacts": [_listed(actions_env, 4, branch="build")]}
    out = tmp_path / "base.json"
    assert main(["base-score", "--branch", "main", "--repo", "o/r", "-o", str(out)]) == 1
    assert "from branch 'main'" in capsys.readouterr().err
    assert not out.exists()


def test_cli_base_score_exits_2_when_the_store_fails(
    actions_env: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _GitHub.status = 403
    out = tmp_path / "base.json"
    assert main(["base-score", "--branch", "main", "--repo", "o/r", "-o", str(out)]) == 2
    assert capsys.readouterr().err.startswith("trajassert: GET ")


def test_github_artifacts_caps_the_download_size(
    github: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _GitHub.listing = {"artifacts": [_listed(github, 4, branch="main")]}
    _GitHub.blobs = {"4": _zip({"head.json": _score_json(True)})}
    store = _store(github)
    artifact = store.named("trail-score")[0]
    monkeypatch.setattr("trajassert.adapters.github_artifacts.MAX_DOWNLOAD_BYTES", 64)
    with pytest.raises(ArtifactStoreError, match=r"artifacts/4/zip returned more than 64"):
        store.files(artifact)
