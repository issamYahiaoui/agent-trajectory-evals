"""`ArtifactStore` over the GitHub Actions REST API.

Lists artifacts by name (`GET /repos/{repo}/actions/artifacts?name=...`, newest first, one
page of 100) and downloads one as a zip (`GET .../artifacts/{id}/zip`). The download answers
with a redirect to short-lived storage; the token is sent to the API only, never along the
redirect. Needs a token with `actions: read`. Uses the standard library for HTTP.
"""

import io
import json
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from trajassert.application.ports import ArtifactStoreError
from trajassert.domain.artifacts import Artifact

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
MAX_UNPACKED_BYTES = 50 * 1024 * 1024


class GitHubSettings(BaseSettings):
    """Read from the variables GitHub Actions sets: `GITHUB_REPOSITORY`, `GITHUB_API_URL`,
    and the token from `GITHUB_TOKEN` or `GH_TOKEN`."""

    model_config = SettingsConfigDict(extra="ignore", populate_by_name=True)

    repository: str = Field(
        default="", validation_alias="GITHUB_REPOSITORY", pattern=r"^$|^[\w.-]+/[\w.-]+$"
    )
    api_url: str = Field(default="https://api.github.com", validation_alias="GITHUB_API_URL")
    token: SecretStr = Field(
        default=SecretStr(""), validation_alias=AliasChoices("GITHUB_TOKEN", "GH_TOKEN")
    )
    timeout_s: float = Field(default=30, validation_alias="TRAIL_GITHUB_TIMEOUT_S")


class _Run(BaseModel):
    model_config = ConfigDict(extra="ignore")

    repository_id: int | None = None
    head_repository_id: int | None = None
    head_branch: str | None = None
    head_sha: str | None = None


class _Artifact(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    name: str
    expired: bool
    created_at: datetime
    archive_download_url: str
    workflow_run: _Run | None = None

    def to_domain(self) -> Artifact:
        run = self.workflow_run or _Run()
        return Artifact(
            id=self.id,
            name=self.name,
            created_at=self.created_at,
            expired=self.expired,
            branch=run.head_branch,
            commit=run.head_sha,
            from_fork=run.head_repository_id != run.repository_id,
            download_url=self.archive_download_url,
        )


class _Listing(BaseModel):
    model_config = ConfigDict(extra="ignore")

    artifacts: list[_Artifact]


class GitHubArtifacts:
    """Artifacts of one repository. `GitHubArtifacts()` reads `GitHubSettings` from the env."""

    def __init__(self, settings: GitHubSettings | None = None) -> None:
        self.settings = settings or GitHubSettings()
        if not self.settings.repository:
            raise ArtifactStoreError("no repository: set GITHUB_REPOSITORY or pass --repo")

    def _get(self, url: str, accept: str) -> bytes:
        request = urllib.request.Request(url, headers={"accept": accept})
        token = self.settings.token.get_secret_value()
        if token:
            request.add_unredirected_header("authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_s) as response:
                body: bytes = response.read(MAX_DOWNLOAD_BYTES + 1)
        except (urllib.error.URLError, TimeoutError) as error:
            raise ArtifactStoreError(f"GET {url} failed: {error}") from error
        if len(body) > MAX_DOWNLOAD_BYTES:
            raise ArtifactStoreError(f"GET {url} returned more than {MAX_DOWNLOAD_BYTES} bytes")
        return body

    def named(self, name: str) -> list[Artifact]:
        query = urllib.parse.urlencode({"name": name, "per_page": 100})
        url = (
            f"{self.settings.api_url.rstrip('/')}/repos/{self.settings.repository}"
            f"/actions/artifacts?{query}"
        )
        body = self._get(url, "application/vnd.github+json")
        try:
            payload: Any = json.loads(body)
            listing = _Listing.model_validate(payload)
        except (json.JSONDecodeError, ValidationError) as error:
            raise ArtifactStoreError(f"unexpected artifact listing from {url}: {error}") from error
        return [artifact.to_domain() for artifact in listing.artifacts if artifact.name == name]

    def files(self, artifact: Artifact) -> dict[str, bytes]:
        body = self._get(artifact.download_url, "application/vnd.github+json")
        try:
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                members = [info for info in archive.infolist() if not info.is_dir()]
                if sum(info.file_size for info in members) > MAX_UNPACKED_BYTES:
                    raise ArtifactStoreError(
                        f"artifact {artifact.id} unpacks to more than {MAX_UNPACKED_BYTES} bytes"
                    )
                return {info.filename: archive.read(info) for info in members}
        except zipfile.BadZipFile as error:
            raise ArtifactStoreError(f"artifact {artifact.id} is not a zip: {error}") from error
