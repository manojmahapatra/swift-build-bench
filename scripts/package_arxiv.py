#!/usr/bin/env python3
"""Create the minimal TeX source archive used for an arXiv submission."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import tarfile


FILES = ("00README.json", "main.tex", "references.bib")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("dist/arxiv"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    paper = root / "paper"
    output = args.output.resolve()
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    for name in FILES:
        shutil.copy2(paper / name, output / name)
    shutil.copytree(paper / "sections", output / "sections")
    for optional in ("generated", "figures"):
        source = paper / optional
        if source.is_dir():
            shutil.copytree(source, output / optional)
    archive = output.parent / "swift-build-bench-arxiv-source.tar.gz"
    if archive.exists():
        archive.unlink()
    with tarfile.open(archive, "w:gz") as stream:
        for path in sorted(output.rglob("*")):
            stream.add(path, arcname=path.relative_to(output))
    print(f"source: {output}")
    print(f"archive: {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
