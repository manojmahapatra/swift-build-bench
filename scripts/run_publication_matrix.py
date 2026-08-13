#!/usr/bin/env python3
"""Run the preregistered publication matrix one workload size at a time."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=Path("configs/publication-matrix.json"))
    parser.add_argument("--output", type=Path, default=Path("results/publication-v1"))
    parser.add_argument("--prepare-only", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    root = Path(__file__).resolve().parents[1]
    matrix = json.loads(args.matrix.resolve().read_text(encoding="utf-8"))
    expected_counts = [int(value) for value in matrix["module_counts"]]
    configs = {
        count: root / "configs" / f"publication-{count}.json"
        for count in expected_counts
    }
    missing = [str(path) for path in configs.values() if not path.is_file()]
    if missing:
        raise SystemExit(f"missing workload configs: {', '.join(missing)}")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    statuses: list[dict[str, object]] = []
    for count in expected_counts:
        config = configs[count]
        command = [sys.executable, "-m", "swiftbuildbench.cli"]
        command += ["prepare" if args.prepare_only else "run", "--config", str(config)]
        if not args.prepare_only:
            command += ["--output", str(output)]
        completed = subprocess.run(
            command,
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
            check=False,
        )
        statuses.append({"module_count": count, "config": str(config), "returncode": completed.returncode})
        if completed.returncode != 0:
            print(json.dumps({"matrix": matrix["study_id"], "statuses": statuses}, indent=2))
            return completed.returncode
    print(json.dumps({"matrix": matrix["study_id"], "output": str(output), "statuses": statuses}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
