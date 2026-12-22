#!/usr/bin/env python3
"""Collect installed Python and Qt license notices for the Windows installer."""
from __future__ import annotations

import argparse
from importlib import metadata
from pathlib import Path, PurePosixPath
import re
import shutil
import sys


def _is_license_file(relative_path: PurePosixPath) -> bool:
    if relative_path.is_absolute() or ".." in relative_path.parts:
        return False
    parts = [part.lower() for part in relative_path.parts]
    name = parts[-1]
    return "licenses" in parts or name.startswith(("license", "licence", "copying", "notice"))


def collect(output_dir: Path) -> int:
    packaging_dir = Path(__file__).resolve().parents[1]
    if output_dir.is_symlink():
        raise SystemExit("collect_licenses: refusing to write through a symlink")
    output_dir = output_dir.resolve()
    if packaging_dir not in output_dir.parents:
        raise SystemExit(
            f"collect_licenses: output must be inside {packaging_dir}, got {output_dir}"
        )
    if output_dir.exists():
        if not output_dir.is_dir():
            raise SystemExit(f"collect_licenses: output is not a directory: {output_dir}")
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    copied = 0

    for distribution in metadata.distributions():
        name = distribution.metadata.get("Name", "unknown")
        version = distribution.version
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", name)
        for item in distribution.files or ():
            relative_path = PurePosixPath(str(item))
            if not _is_license_file(relative_path):
                continue
            source = Path(distribution.locate_file(item))
            if not source.is_file():
                continue
            destination = output_dir / f"{safe_name}-{version}" / Path(*relative_path.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            copied += 1

    try:
        import PySide6
    except ImportError as error:
        raise SystemExit(f"collect_licenses: PySide6 is required: {error}") from error

    qt_license_dir = Path(PySide6.__file__).resolve().parent / "Qt" / "licenses"
    if qt_license_dir.is_dir():
        for source in qt_license_dir.rglob("*"):
            if not source.is_file():
                continue
            relative_path = source.relative_to(qt_license_dir)
            destination = output_dir / "Qt" / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            copied += 1

    if copied == 0:
        raise SystemExit(
            "collect_licenses: no license notices found in installed distributions"
        )
    print(f"Collected {copied} license notice file(s) into {output_dir}")
    return copied


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    collect(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
