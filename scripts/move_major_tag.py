"""Point the moving major tag (``v0``) at a release tag and force-push it.

    python scripts/move_major_tag.py 0.4.1

Users pin the Action as ``issamYahiaoui/agent-trajectory-evals@v0``; the release workflow
runs this after semantic-release so ``v0`` always names the newest ``v0.x.y`` release.
"""

import re
import subprocess
import sys

VERSION = re.compile(r"^(\d+)\.\d+\.\d+$")


def major_tag(version: str) -> str:
    """Return the moving tag for a semantic version, for example ``v0`` for ``0.4.1``."""
    match = VERSION.match(version)
    if match is None:
        raise ValueError(f"not a release version: {version!r}")
    return f"v{match.group(1)}"


def _git(*args: str) -> None:
    subprocess.run(["git", *args], check=True)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("usage: move_major_tag.py VERSION\n")
        return 2
    version = argv[1]
    tag = major_tag(version)
    _git("tag", "--force", tag, f"v{version}^{{commit}}")
    _git("push", "--force", "origin", f"refs/tags/{tag}")
    sys.stdout.write(f"{tag} -> v{version}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
