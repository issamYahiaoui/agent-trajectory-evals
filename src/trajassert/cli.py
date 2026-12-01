"""Command line: compare two score files, or convert a run into C1 JSON.

    trajassert diff BASE.json HEAD.json [--threshold 0.02] [--markdown OUT.md]
    trajassert convert RUN [--format otel] [--task-id ID] [-o OUT.json]

`diff` exits 1 when the suite score dropped by more than the threshold (as a fraction:
0.02 is two percentage points). The GitHub Action is built on it.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast, get_args

from pydantic import ValidationError

from trajassert.adapters.loaders import Format, LoaderError, load
from trajassert.adapters.report.markdown import render_markdown
from trajassert.domain.score import ScoreFile, diff_scores


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trajassert", description="Compare Trail score files or convert agent runs."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    diff = commands.add_parser("diff", help="compare a base and a head score file")
    diff.add_argument("base", type=Path)
    diff.add_argument("head", type=Path)
    diff.add_argument("--threshold", type=float, default=0.0, help="allowed drop, 0.02 = 2 pts")
    diff.add_argument("--markdown", type=Path, help="write the pull-request comment here")
    diff.add_argument(
        "--missing-base-ok",
        action="store_true",
        help="treat a missing base file as no base score instead of an error",
    )
    convert = commands.add_parser("convert", help="convert a recorded run to C1 JSON")
    convert.add_argument("source", type=Path)
    convert.add_argument("--format", choices=get_args(Format.__value__))
    convert.add_argument("--task-id")
    convert.add_argument("-o", "--output", type=Path)
    return parser


def _read_score(path: Path) -> ScoreFile:
    return ScoreFile.model_validate_json(path.read_text(encoding="utf-8"))


def _diff(args: argparse.Namespace) -> int:
    if args.missing_base_ok and not args.base.exists():
        base = ScoreFile(created_at=datetime.now(UTC))
    else:
        base = _read_score(args.base)
    result = diff_scores(base, _read_score(args.head), threshold=args.threshold)
    body = render_markdown(result)
    if args.markdown:
        args.markdown.write_text(body, encoding="utf-8")
    sys.stdout.write(body)
    return 1 if result.failed else 0


def _convert(args: argparse.Namespace) -> int:
    trajectory = load(args.source, format=cast(Format | None, args.format))
    if args.task_id:
        trajectory = trajectory.model_copy(update={"task_id": args.task_id})
    text = trajectory.model_dump_json(indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _diff(args) if args.command == "diff" else _convert(args)
    except (OSError, LoaderError, ValidationError) as error:
        sys.stderr.write(f"trajassert: {error}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
