"""Generate the published JSON Schema for contract C1.

python -m trajassert.schema            # print the schema
python -m trajassert.schema PATH       # write it to PATH
"""

import json
import sys
from pathlib import Path
from typing import Any

from trajassert.domain.trajectory import Trajectory


def trajectory_json_schema() -> dict[str, Any]:
    """The JSON Schema (draft 2020-12) that C1 trajectory files must satisfy."""
    return Trajectory.model_json_schema(mode="validation")


def render_schema() -> str:
    return json.dumps(trajectory_json_schema(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    text = render_schema()
    if len(argv) > 1:
        Path(argv[1]).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
