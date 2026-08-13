#!/usr/bin/env python3
"""Copy result directories while removing machine-local paths and identities."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

from swiftbuildbench.analyze import experiment_status


LOCAL_PATH = re.compile(
    r"/(?:Users|private|var/folders|Applications|Library/Developer)/[^\"\n]*"
)
IDENTITY = re.compile(r"(?i)(?:USER|USERNAME|LOGNAME)=([^\s\"']+)")


def _clean(value: object) -> object:
    if isinstance(value, str):
        value = LOCAL_PATH.sub("<LOCAL_PATH>", value)
        return IDENTITY.sub(lambda match: f"{match.group(0).split('=')[0]}=<REDACTED>", value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    return value


def _copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix in {".json", ".jsonl"}:
        if source.suffix == ".json":
            value = json.loads(source.read_text(encoding="utf-8"))
            target.write_text(json.dumps(_clean(value), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        else:
            lines = []
            for line in source.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    lines.append(json.dumps(_clean(json.loads(line)), sort_keys=True))
            target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return
    try:
        text = source.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        shutil.copy2(source, target)
        return
    target.write_text(str(_clean(text)), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-invalid", action="store_true", help="copy diagnostic runs that are not publication-valid")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for source_arg in args.inputs:
        source = source_arg.resolve()
        if not source.is_dir():
            raise SystemExit(f"result directory does not exist: {source}")
        if not args.allow_invalid and (source / "config.json").is_file() and (source / "trials.jsonl").is_file():
            status = experiment_status(source)
            if not status["valid"]:
                raise SystemExit(f"refusing to publish invalid experiment: {source}")
        target = output / source.name
        for path in source.rglob("*"):
            relative = path.relative_to(source)
            if path.is_file() and not any(".interrupted" in part for part in relative.parts):
                _copy_file(path, target / relative)
                copied.append(str((target / relative).relative_to(output)))
    manifest = {
        "files": {
            relative: hashlib.sha256((output / relative).read_bytes()).hexdigest()
            for relative in sorted(copied)
        }
    }
    (output / "SHA256SUMS.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "files": len(copied)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
