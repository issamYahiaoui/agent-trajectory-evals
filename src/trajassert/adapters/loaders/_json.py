"""Typed views over parsed JSON, so loaders stay strict-typed without casts at every turn."""

from typing import Any, cast


def as_dict(value: object) -> dict[str, Any] | None:
    """`value` as a JSON object, or None when it is not one."""
    return cast(dict[str, Any], value) if isinstance(value, dict) else None


def as_list(value: object) -> list[Any]:
    """`value` as a JSON array, or an empty list when it is not one."""
    return cast(list[Any], value) if isinstance(value, list) else []


def texts_of(blocks: object, *, types: tuple[str, ...] = ("text",), key: str = "text") -> list[str]:
    """The text of every content block of one of `types` in a list of blocks."""
    found: list[str] = []
    for block in as_list(blocks):
        item = as_dict(block)
        if item is not None and item.get("type") in types:
            found.append(str(item.get(key, "")))
    return found


def is_list(value: object) -> bool:
    """Whether `value` is a JSON array. Unlike `isinstance`, does not narrow to `list[Unknown]`."""
    return isinstance(value, list)
