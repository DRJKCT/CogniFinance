#!/usr/bin/env python3
"""Verify the packaged Windows one-directory artifact and its zip/hash.

This is the packaging acceptance check (the red/green test for the packaging
layer): it fails while no artifact exists and passes only when the built tree
contains everything the app opens by path at runtime. It never starts the app;
``packaging/tools/smoke_launch.ps1`` does the launch check.

Usage (production venv):
    python packaging/tools/verify_dist.py
    python packaging/tools/verify_dist.py --dist dist/CogniFinance --version 0.9.73

Exit codes: 0 every check passed, 1 at least one check failed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIST = REPO_ROOT / "dist" / "CogniFinance"
CONFIG_PATH = REPO_ROOT / "config.py"
APP_VERSION_RE = re.compile(
    r'^APP_VERSION\s*=\s*["\']([0-9]+\.[0-9]+\.[0-9]+)["\']', re.MULTILINE
)

#: The shipped tax templates and icons the app resolves via __file__-relative
#: paths. Counts are asserted so a silently empty copy cannot pass.
EXPECTED_ICON_COUNT = 20
EXPECTED_SHIPPED_TEMPLATE_COUNT = 25

#: The shipped statement-layout templates (Local AI Slice 2b-1).  Unlike the
#: tax check above (a count plus one named file), this is an exact set: the
#: bundled ``statement_template_data/shipped`` directory must contain exactly
#: these seven files (no missing, extra or renamed file) and each must parse as
#: JSON.  They are resolved at runtime through
#: ``config.SHIPPED_STATEMENT_TEMPLATES_DIR``.
EXPECTED_STATEMENT_TEMPLATE_FILES = (
    "cibc_credit_card.json",
    "tangerine_bank.json",
    "tangerine_credit_card.json",
    "cr_dr_bank.json",
    "european_comma_bank.json",
    "generic_bank_columns.json",
    "generic_credit_card_columns.json",
)


class Checker:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passes: list[str] = []

    def check(self, description: str, condition: bool, detail: str = "") -> None:
        if condition:
            self.passes.append(description)
        else:
            self.failures.append(description + (f" ({detail})" if detail else ""))

    def check_path(self, path: Path, description: str, min_bytes: int = 1) -> None:
        exists = path.is_file() and path.stat().st_size >= min_bytes
        self.check(description, exists, f"missing or too small: {path}")

    def report(self) -> int:
        for line in self.passes:
            print(f"  PASS  {line}")
        for line in self.failures:
            print(f"  FAIL  {line}")
        print()
        print(f"{len(self.passes)} passed, {len(self.failures)} failed")
        return 0 if not self.failures else 1


def read_app_version() -> str:
    text = CONFIG_PATH.read_text(encoding="utf-8")
    match = APP_VERSION_RE.search(text)
    if not match:
        raise SystemExit("verify_dist: APP_VERSION not found in config.py")
    return match.group(1)


def find_internal_dir(dist_dir: Path) -> Path:
    """PyInstaller 6 one-directory layout puts modules/data in _internal/."""
    internal = dist_dir / "_internal"
    return internal if internal.is_dir() else dist_dir


def verify_statement_templates(internal: Path) -> list[str]:
    """Check the bundled statement templates; return the failure details.

    An empty list means the check passed: ``internal/statement_template_data/
    shipped`` contains exactly the seven expected file names, and each of them
    parses as JSON.  A missing directory, a missing/extra file, a non-file
    entry or malformed JSON each add one problem line.
    """
    shipped_dir = internal / "statement_template_data" / "shipped"
    if not shipped_dir.is_dir():
        return [f"missing directory: {shipped_dir}"]
    problems: list[str] = []
    try:
        entries = sorted(shipped_dir.iterdir(), key=lambda path: path.name)
    except OSError as error:
        return [f"cannot list {shipped_dir}: {error}"]
    actual_names = [entry.name for entry in entries]
    expected = set(EXPECTED_STATEMENT_TEMPLATE_FILES)
    missing = sorted(expected - set(actual_names))
    if missing:
        problems.append(f"missing file(s): {', '.join(missing)}")
    extra = sorted(name for name in actual_names if name not in expected)
    if extra:
        problems.append(f"unexpected file(s): {', '.join(extra)}")
    for name in EXPECTED_STATEMENT_TEMPLATE_FILES:
        path = shipped_dir / name
        if not path.is_file():
            if name not in missing:
                problems.append(f"not a file: {name}")
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            problems.append(f"invalid JSON: {name}: {error}")
    return problems


def verify_bundle(dist_dir: Path, version: str) -> Checker:
    checker = Checker()
    internal = find_internal_dir(dist_dir)
    exe = dist_dir / "CogniFinance.exe"

    print(f"bundle: {dist_dir}")
    print(f"root  : {internal}")
    print(f"version: {version}")
    print()

    # --- launcher and version metadata ------------------------------------
    checker.check_path(exe, "launcher dist/CogniFinance/CogniFinance.exe", 100_000)
    if exe.is_file():
        try:
            info = exe.stat()
            checker.check("launcher is a real PE binary", info.st_size > 1_000_000,
                          f"{info.st_size} bytes")
        except OSError as error:
            checker.check("launcher readable", False, str(error))

    version_info = REPO_ROOT / "packaging" / "windows_version_info.txt"
    checker.check_path(version_info, "packaging/windows_version_info.txt", 100)
    if version_info.is_file():
        text = version_info.read_text(encoding="utf-8")
        checker.check("version resource names the product", '"ProductName"' in text)
        checker.check("version resource carries the app version", version in text,
                      f"{version} not in windows_version_info.txt")

    # --- PyInstaller runtime -------------------------------------------------
    checker.check_path(internal / "base_library.zip", "frozen Python stdlib (base_library.zip)", 1000)
    checker.check(internal.joinpath("python3.dll").is_file()
                  or bool(list(internal.glob("python3*.dll"))),
                  "frozen Python runtime DLL", "no python3*.dll in bundle")

    # --- icon / assets / templates ------------------------------------------
    checker.check_path(internal / "icon.png", "bundled icon.png", 1000)
    icons = sorted((internal / "icons").glob("*.svg")) if (internal / "icons").is_dir() else []
    checker.check(f"bundled icons/ SVGs (>={EXPECTED_ICON_COUNT})", len(icons) >= EXPECTED_ICON_COUNT,
                  f"found {len(icons)}")
    shipped_dir = internal / "tax_templates" / "shipped"
    shipped = sorted(shipped_dir.glob("*.json")) if shipped_dir.is_dir() else []
    checker.check(
        f"bundled tax_templates/shipped JSON (>={EXPECTED_SHIPPED_TEMPLATE_COUNT})",
        len(shipped) >= EXPECTED_SHIPPED_TEMPLATE_COUNT,
        f"found {len(shipped)}",
    )
    if shipped:
        checker.check("bundled canada_federal template",
                      (shipped_dir / "canada_federal.json").is_file())

    # --- shipped statement templates (Local AI Slice 2b-1) ------------------
    template_problems = verify_statement_templates(internal)
    checker.check(
        "bundled statement_template_data/shipped has exactly the seven "
        "statement templates, each valid JSON",
        not template_problems,
        "; ".join(template_problems),
    )

    # --- compiled extensions -------------------------------------------------
    vault_hits = list(internal.glob("cogni_vault/cogni_vault*.pyd")) + list(
        internal.glob("cogni_vault/cogni_vault*.so")
    )
    checker.check("bundled Rust core cogni_vault/*.pyd|.so", bool(vault_hits),
                  "no cogni_vault extension found")
    sql_hits = list(internal.glob("sqlcipher3/_*.pyd")) + list(internal.glob("sqlcipher3/_*.so"))
    checker.check("bundled sqlcipher3 compiled extension", bool(sql_hits),
                  "no sqlcipher3/_*.pyd found")
    checker.check("sqlcipher3 DB-API module present", (internal / "sqlcipher3" / "dbapi2.py").is_file()
                  or list(internal.glob("sqlcipher3/dbapi2*.pyc")) != [],
                  "dbapi2.py/dbapi2*.pyc missing")

    # --- PySide6 / Qt plugins ------------------------------------------------
    plugins = internal / "PySide6" / "plugins"
    platform_plugins = list(plugins.glob("platforms/qwindows*.dll")) if plugins.is_dir() else []
    checker.check("Qt platform plugin qwindows.dll", bool(platform_plugins),
                  "PySide6/plugins/platforms/qwindows*.dll missing")
    image_plugins = list(plugins.glob("imageformats/qsvg*.dll")) if plugins.is_dir() else []
    checker.check("Qt SVG image plugin qsvg.dll", bool(image_plugins),
                  "PySide6/plugins/imageformats/qsvg*.dll missing (SVG icons would break)")
    checker.check("Qt Core DLL", (internal / "PySide6" / "Qt6Core.dll").is_file(),
                  "PySide6/Qt6Core.dll missing")
    checker.check("Qt Widgets DLL", (internal / "PySide6" / "Qt6Widgets.dll").is_file(),
                  "PySide6/Qt6Widgets.dll missing")
    shiboken_hits = list(internal.glob("shiboken6*.pyd")) + list(internal.glob("shiboken6/*.pyd"))
    checker.check("bundled shiboken6 binding extension", bool(shiboken_hits),
                  "shiboken6 extension missing")

    # --- qt_material data + matplotlib data ---------------------------------
    checker.check_path(internal / "qt_material" / "themes" / "light_teal_500.xml",
                       "qt_material theme light_teal_500.xml", 100)
    checker.check_path(internal / "qt_material" / "material.qss.template",
                       "qt_material qss template", 100)
    mpl_data = internal / "matplotlib" / "mpl-data"
    checker.check(mpl_data.is_dir(), "matplotlib mpl-data collected",
                  "matplotlib/mpl-data missing")
    checker.check(bool(list(internal.glob("matplotlib/backends/backend_qtagg*"))),
                  "matplotlib QtAgg backend collected",
                  "matplotlib/backends/backend_qtagg* missing")

    # --- exclusions ----------------------------------------------------------
    checker.check(not (internal / "test").exists() and not (internal / "tests").exists(),
                  "tests are not bundled")
    checker.check(not list(internal.glob("pytest/**")) and not (internal / "pytest").exists(),
                  "pytest is not bundled")
    checker.check(not (internal / "ruff").exists() and not (internal / "maturin").exists(),
                  "dev tools are not bundled")

    return checker


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_zip(dist_parent: Path, version: str) -> Checker:
    checker = Checker()
    zip_name = f"CogniFinance-{version}-win64.zip"
    zip_path = dist_parent / zip_name
    sums_path = dist_parent / "SHA256SUMS.txt"

    checker.check_path(zip_path, f"zip dist/{zip_name}", 10_000_000)
    checker.check_path(sums_path, "dist/SHA256SUMS.txt", 60)
    if zip_path.is_file() and sums_path.is_file():
        actual = sha256_file(zip_path)
        sums_lines = [line.strip() for line in sums_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        recorded = [line.split()[0] for line in sums_lines if line.endswith(zip_name)]
        checker.check("SHA256SUMS.txt lists the zip", bool(recorded), f"no line for {zip_name}")
        if recorded:
            checker.check("SHA256SUMS.txt hash matches the zip", recorded[0] == actual,
                          f"recorded {recorded[0]}, actual {actual}")
        checker.check("zip is non-trivial in size", zip_path.stat().st_size > 50_000_000,
                      f"{zip_path.stat().st_size} bytes")
    return checker


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", default=str(DEFAULT_DIST),
                        help="one-directory bundle to inspect (default: dist/CogniFinance)")
    parser.add_argument("--version", default=None,
                        help="expected version (default: config.APP_VERSION)")
    parser.add_argument("--no-zip", action="store_true", help="skip zip/SHA256 checks")
    args = parser.parse_args()

    version = args.version or read_app_version()
    dist_dir = Path(args.dist)
    if not dist_dir.is_dir():
        print(f"FAIL  bundle directory does not exist: {dist_dir}")
        print("      build it first: packaging/build_windows.ps1")
        return 1

    bundle = verify_bundle(dist_dir, version)
    exit_code = bundle.report()
    if not args.no_zip:
        print()
        zipped = verify_zip(dist_dir.parent, version)
        exit_code = zipped.report() or exit_code
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
