"""Every web page Trail ships is black, white and grey: no colour with a hue in its styles."""

import re
from pathlib import Path

import pytest

from trajassert.adapters.report import compare, page

ROOT = Path(__file__).resolve().parent.parent
STYLED = [
    "site/ink.css",
    "site/trail.css",
    "site/favicon.svg",
    "site/playground/playground.css",
    "site/playground/index.html",
    "scripts/build_site.py",
    "demo/walkthrough/build.py",
]
HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b(?![-\w])")
RGB = re.compile(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)")
NAMED = re.compile(r"\b(red|green|blue|yellow|orange|purple|teal|crimson|navy)\b\s*[;}\"]")


# The design system's one accent (violet: primary button, current nav item, focus ring).
ACCENT = {"a78bfa", "c4b5fd", "6d28d9", "5b21b6"}


def hued_colours(text: str) -> list[str]:
    found: list[str] = []
    for match in HEX.finditer(text):
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        channels = {digits[0:2].lower(), digits[2:4].lower(), digits[4:6].lower()}
        if len(channels) > 1 and digits.lower() not in ACCENT:
            found.append(match.group(0))
    for match in RGB.finditer(text):
        if len(set(match.groups())) > 1:
            found.append(match.group(0))
    found.extend(m.group(0) for m in NAMED.finditer(text))
    return found


def test_detector_flags_hues_and_allows_greys() -> None:
    assert hued_colours("a{color:#1a7f52;background:#eee;border:1px solid #757575}") == ["#1a7f52"]
    assert hued_colours("a{color:rgb(10, 10, 10)}b{color:rgba(255,0,0,.5)}") == ["rgba(255,0,0"]
    assert hued_colours("a{color:red;}") == ["red;"]


@pytest.mark.parametrize("path", STYLED)
def test_no_hue_in_web_styles(path: str) -> None:
    assert hued_colours((ROOT / path).read_text(encoding="utf-8")) == []


def test_no_hue_in_the_html_reports() -> None:
    assert hued_colours(page.CSS) == []
    assert hued_colours(compare._EXTRA_CSS) == []  # pyright: ignore[reportPrivateUsage]
