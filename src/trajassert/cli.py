"""Command line: compare two score files, or convert a run into C1 JSON.

    trajassert diff BASE.json HEAD.json [--threshold 0.02] [--markdown OUT.md]
    trajassert report BASE.json HEAD.json -o OUT.html [--all]
    trajassert convert RUN [--format otel] [--task-id ID] [-o OUT.json]
    trajassert base-score --branch main -o BASE.json [--name trail-score] [--repo OWNER/NAME]

`diff` exits 1 when the suite score dropped by more than the threshold (as a fraction:
0.02 is two percentage points). The GitHub Action is built on it.

`report` writes one HTML page with the base and head runs of each changed test side by
side, step by step. The steps are there when both sessions ran with
`pytest --trail-trajectories`; otherwise the page shows the checks only.

`base-score` writes the score file from the newest `trail-score` artifact a run on the
branch uploaded, reading the token from `GITHUB_TOKEN` or `GH_TOKEN`. It exits 1 when there
is no usable one, so the caller can run the suite on the base branch instead.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast, get_args

from pydantic import ValidationError

from trajassert.adapters.github_artifacts import GitHubArtifacts, GitHubSettings
from trajassert.adapters.loaders import Format, LoaderError, load
from trajassert.adapters.report.compare import render_comparison
from trajassert.adapters.report.markdown import render_markdown
from trajassert.application.base_score import NoBaseScore, stored_base_score
from trajassert.application.ports import ArtifactStoreError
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
    report = commands.add_parser(
        "report", help="show the base and head runs of changed tests side by side (HTML)"
    )
    report.add_argument("base", type=Path)
    report.add_argument("head", type=Path)
    report.add_argument("-o", "--output", type=Path, required=True, help="HTML file to write")
    report.add_argument(
        "--all", action="store_true", help="show every test, not only those that changed"
    )
    convert = commands.add_parser("convert", help="convert a recorded run to C1 JSON")
    convert.add_argument("source", type=Path)
    convert.add_argument("--format", choices=get_args(Format.__value__))
    convert.add_argument("--task-id")
    convert.add_argument("-o", "--output", type=Path)
    base = commands.add_parser(
        "base-score", help="fetch the newest score file a branch's CI run stored"
    )
    base.add_argument("--branch", required=True, help="branch whose runs uploaded it")
    base.add_argument("--name", default="trail-score", help="artifact name (default trail-score)")
    base.add_argument("--repo", help="OWNER/NAME; defaults to GITHUB_REPOSITORY")
    base.add_argument("-o", "--output", type=Path, required=True)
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


def _report(args: argparse.Namespace) -> int:
    result = diff_scores(_read_score(args.base), _read_score(args.head))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_comparison(result, every_test=args.all), encoding="utf-8")
    shown = "every test" if args.all else f"{len(result.changed)} changed test(s)"
    sys.stdout.write(f"comparison of {shown} written to {args.output}\n")
    return 0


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


def _base_score(args: argparse.Namespace) -> int:
    settings = GitHubSettings()
    if args.repo:
        settings = settings.model_copy(update={"repository": args.repo})
    try:
        found = stored_base_score(GitHubArtifacts(settings), name=args.name, branch=args.branch)
    except NoBaseScore as reason:
        sys.stderr.write(f"trajassert: {reason}\n")
        return 1
    args.output.write_text(found.score.model_dump_json(indent=2) + "\n", encoding="utf-8")
    created = found.artifact.created_at.isoformat()
    commit = (found.score.commit or "unknown")[:12]
    sys.stdout.write(f"base score from artifact {found.artifact.id} ({created}, {commit})\n")
    return 0


_COMMANDS = {"diff": _diff, "report": _report, "convert": _convert, "base-score": _base_score}


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (OSError, LoaderError, ValidationError, ArtifactStoreError) as error:
        sys.stderr.write(f"trajassert: {error}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
