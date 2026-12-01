"""Contract C1: trajectories already in this library's own JSON format."""

from typing import Any

from pydantic import ValidationError

from trajassert.adapters.loaders._common import LoaderError, Source, read_json, read_json_lines
from trajassert.domain.trajectory import Trajectory

FORMAT = "c1"


def _validate(document: Any, where: str) -> Trajectory:
    try:
        return Trajectory.model_validate(document)
    except ValidationError as error:
        raise LoaderError(f"{FORMAT}: {where} is not a valid C1 trajectory\n{error}") from error


def load_c1(source: Source) -> Trajectory:
    """One C1 trajectory from a path, JSON text, or a parsed dict."""
    return _validate(read_json(source, fmt=FORMAT), "the document")


def load_c1_lines(source: Source) -> list[Trajectory]:
    """Every trajectory in a JSON Lines file (one C1 document per line) or a JSON array."""
    return [
        _validate(document, f"entry {number}")
        for number, document in enumerate(read_json_lines(source, fmt=FORMAT), start=1)
    ]
