"""A judge backed by any OpenAI-compatible `/chat/completions` endpoint (contract C4).

The model is asked for facts only, as structured output validated with Pydantic. The base
URL and key are configuration, so pointing it at `llm-replay-proxy`, a gateway or a local
server is a config change. Uses the standard library for HTTP: no SDK dependency.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from trajassert.domain.facts import Fact, Question
from trajassert.domain.trajectory import Trajectory

_SYSTEM = (
    "You read an AI agent's trajectory and answer yes/no questions about what it did. "
    "Answer only from the trajectory. For each question give the key, the answer, the index "
    "of the step that best supports it (or null), and a short quote. Do not score or grade."
)


class JudgeError(RuntimeError):
    """The judge endpoint failed or returned something that is not a valid answer."""


class JudgeSettings(BaseSettings):
    """Read from `TRAIL_JUDGE_BASE_URL`, `TRAIL_JUDGE_API_KEY`, `TRAIL_JUDGE_MODEL`."""

    model_config = SettingsConfigDict(env_prefix="TRAIL_JUDGE_", extra="ignore")

    base_url: str = "https://api.openai.com/v1"
    api_key: SecretStr = SecretStr("")
    model: str = "gpt-4.1-mini"
    timeout_s: float = 60


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    value: bool
    evidence_step: int | None
    quote: str | None


class _Answers(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[_Answer] = Field(description="One answer per question, by key.")


def _schema() -> dict[str, Any]:
    """The structured-output schema: strict mode needs every property listed as required."""
    answer = {
        "type": "object",
        "additionalProperties": False,
        "required": ["key", "value", "evidence_step", "quote"],
        "properties": {
            "key": {"type": "string"},
            "value": {"type": "boolean"},
            "evidence_step": {"type": ["integer", "null"]},
            "quote": {"type": ["string", "null"]},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["answers"],
        "properties": {"answers": {"type": "array", "items": answer}},
    }


class OpenAICompatibleJudge:
    """Extract facts with a chat model. Construct from `JudgeSettings()` to read the env."""

    def __init__(self, settings: JudgeSettings | None = None) -> None:
        self.settings = settings or JudgeSettings()

    def _request_body(self, trajectory: Trajectory, questions: Sequence[Question]) -> bytes:
        prompt = {
            "trajectory": trajectory.model_dump(mode="json"),
            "questions": [{"key": q.key, "question": q.text} for q in questions],
        }
        return json.dumps(
            {
                "model": self.settings.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": json.dumps(prompt)},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "facts", "schema": _schema(), "strict": True},
                },
            }
        ).encode()

    def _post(self, body: bytes) -> Any:
        request = urllib.request.Request(
            self.settings.base_url.rstrip("/") + "/chat/completions",
            data=body,
            method="POST",
            headers={
                "content-type": "application/json",
                "authorization": f"Bearer {self.settings.api_key.get_secret_value()}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_s) as response:
                return json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise JudgeError(
                f"judge request to {self.settings.base_url} failed: {error}"
            ) from error

    def extract(self, trajectory: Trajectory, questions: Sequence[Question]) -> list[Fact]:
        payload = self._post(self._request_body(trajectory, questions))
        try:
            content = payload["choices"][0]["message"]["content"]
            answers = _Answers.model_validate_json(content).answers
        except (KeyError, IndexError, TypeError, ValidationError) as error:
            raise JudgeError(f"judge returned an unusable answer: {error}") from error
        by_key = {answer.key: answer for answer in answers}
        missing = [q.key for q in questions if q.key not in by_key]
        if missing:
            raise JudgeError(f"judge did not answer {missing!r}")
        return [
            Fact(q.key, by_key[q.key].value, by_key[q.key].evidence_step, by_key[q.key].quote)
            for q in questions
        ]
