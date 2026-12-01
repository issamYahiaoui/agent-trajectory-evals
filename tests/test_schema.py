import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, ValidationError
from jsonschema.protocols import Validator

from tests.conftest import EXAMPLE
from trajassert.schema import main, render_schema, trajectory_json_schema

COMMITTED = Path(__file__).parent.parent / "schema" / "trajectory.v1.schema.json"


def _validator() -> Validator:
    schema = json.loads(COMMITTED.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_committed_schema_is_up_to_date() -> None:
    assert COMMITTED.read_text(encoding="utf-8") == render_schema(), (
        "schema/trajectory.v1.schema.json is stale; run `make schema`"
    )


def test_schema_declares_draft_2020_12() -> None:
    assert trajectory_json_schema()["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_schema_accepts_the_example() -> None:
    _validator().validate(json.loads(EXAMPLE.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "2"},
        {"stop_reason": "bored"},
        {"extra_field": 1},
        {"usage": {"cost_usd": -0.5}},
    ],
)
def test_schema_rejects_invalid_documents(change: dict[str, Any]) -> None:
    document = json.loads(EXAMPLE.read_text(encoding="utf-8")) | change
    with pytest.raises(ValidationError):
        _validator().validate(document)


def test_main_writes_schema_to_path(tmp_path: Path) -> None:
    target = tmp_path / "schema.json"
    assert main(["schema", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render_schema()


def test_main_prints_schema(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Trajectory"
