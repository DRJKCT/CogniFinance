#!/usr/bin/env python3
"""Convert the repository's icon.png into a multi-size Windows .ico.

PyInstaller can convert a PNG itself, but Inno Setup's ``SetupIconFile`` needs a
real .ico file, so both builds consume this generated artifact. The source stays
``icon.png`` at the repository root (the app also uses it at runtime for the
window icon), so there is exactly one master image.

Usage (production venv):
    python packaging/tools/make_ico.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_PATH = REPO_ROOT / "icon.png"
OUTPUT_PATH = REPO_ROOT / "packaging" / "CogniFinance.ico"

# Windows shell asks for these sizes; 256 is the modern large-icon variant.
ICON_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def main() -> int:
    if not SOURCE_PATH.is_file():
        raise SystemExit(f"missing master icon: {SOURCE_PATH}")
    try:
        from PIL import Image
    except ImportError:
        raise SystemExit(
            "Pillow is required to build the .ico (it is installed in the "
            "production venv). Run this with the production venv's python."
        )

    with Image.open(SOURCE_PATH) as image:
        square = image.convert("RGBA")
        square.save(OUTPUT_PATH, format="ICO", sizes=ICON_SIZES)
    print(f"wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes, sizes {ICON_SIZES})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
