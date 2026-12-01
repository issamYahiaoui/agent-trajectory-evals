"""Fail if a commit message in the given range is not a Conventional Commit.

    python scripts/check_commits.py origin/main..HEAD

Merge commits are allowed as they are. Types follow the Angular convention used by
semantic-release's conventionalcommits preset.
"""

import re
import subprocess
import sys

TYPES = "build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test"
PATTERN = re.compile(rf"^({TYPES})(\([\w./-]+\))?!?: \S.*")


def main(argv: list[str]) -> int:
    revision_range = argv[1] if len(argv) > 1 else "origin/main..HEAD"
    log = subprocess.run(
        ["git", "log", "--format=%H %s", revision_range],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    bad: list[str] = []
    for line in log.splitlines():
        sha, subject = line.split(" ", 1)
        if subject.startswith("Merge ") or PATTERN.match(subject):
            continue
        bad.append(f"{sha[:12]} {subject}")
    if bad:
        sys.stderr.write(
            "Not conventional commits (type(scope): subject):\n  " + "\n  ".join(bad) + "\n"
        )
        return 1
    sys.stdout.write(f"{len(log.splitlines())} commit(s) checked\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
