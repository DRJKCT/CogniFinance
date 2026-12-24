# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for CogniFinance (one-directory build).

This is the single packaging definition used by:
    * packaging/build_windows.ps1   -> dist/CogniFinance/CogniFinance.exe
    * packaging/linux/build_linux.sh -> dist/CogniFinance/CogniFinance (ELF)
    * packaging/macos/build_macos.sh -> dist/CogniFinance.app

It deliberately does not read anything from app source at runtime: the product
version comes from ``config.APP_VERSION`` (the one place the app defines its
version), and every data file the app opens by filesystem path is listed below.

Resource-path note (why the datas destinations are '.'/icons/tax_templates/
statement_template_data):
``main.py``, ``ui_main.py`` and ``notification_widgets.py`` resolve bundled
assets with ``os.path.dirname(os.path.abspath(__file__))`` / ``Path(__file__)``.
In a PyInstaller one-directory build the bootloader sets ``__file__`` to the
module's path inside ``<dist>/CogniFinance/_internal/``, so data placed at the
root of that folder is exactly where those helpers look; those assets need no
``sys._MEIPASS`` helper.

The shipped statement templates are the one exception: the read-only
``statement_template_data/shipped/*.json`` files are resolved through
``config.SHIPPED_STATEMENT_TEMPLATES_DIR``, i.e. ``config.APP_ROOT`` (which is
``sys._MEIPASS`` in a frozen build and the repository root in development)
joined with ``statement_template_data/shipped``. The ``datas`` entry below
places the directory at ``_internal/statement_template_data/shipped``, which
is where ``config.statement_templates_dir()`` looks when frozen.

Run it through the build scripts, e.g.:
    python -m PyInstaller --noconfirm --clean packaging/cognifinance.spec
"""
import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

REPO_ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - SPECPATH is injected by PyInstaller
PACKAGING_DIR = REPO_ROOT / "packaging"
APP_NAME = "CogniFinance"

APP_VERSION_RE = re.compile(
    r'^APP_VERSION\s*=\s*["\']([0-9]+\.[0-9]+\.[0-9]+)["\']', re.MULTILINE
)


def _read_app_version() -> str:
    """Read the single source of truth without importing app code into the build."""
    text = (REPO_ROOT / "config.py").read_text(encoding="utf-8")
    match = APP_VERSION_RE.search(text)
    if not match:
        raise SystemExit(
            "cognifinance.spec: no APP_VERSION = \"x.y.z\" line in config.py; "
            "cannot produce a versioned build."
        )
    return match.group(1)


def _run_tool(name: str) -> None:
    """Run one of packaging/tools/*.py that generates a build input file."""
    import runpy

    script = PACKAGING_DIR / "tools" / name
    if script.is_file():
        runpy.run_path(str(script), run_name="__main__")


APP_VERSION = _read_app_version()
print(f"cognifinance.spec: building {APP_NAME} {APP_VERSION} for {sys.platform}")

# ---------------------------------------------------------------------------
# Data files opened by filesystem path at runtime (not Python modules)
# ---------------------------------------------------------------------------
datas = [
    # Window/app icon; main.py and BudgetApp build <base_dir>/icon.png.
    (str(REPO_ROOT / "icon.png"), "."),
    # Sidebar + notification SVGs; resolved from <base_dir>/icons.
    (str(REPO_ROOT / "icons"), "icons"),
    # Shipped tax templates + shipped_manifest.json-equivalent module data.
    # The app's live TaxTemplates dir is ~/CogniSuite/TaxTemplates; the Windows
    # installer seeds {userappdata}\CogniSuite\TaxTemplates\shipped from the
    # repository copy, and these files travel in the bundle so every platform
    # can do the same.
    (str(REPO_ROOT / "tax_templates"), "tax_templates"),
    # Shipped statement-layout templates (Local AI Slice 2b-1); resolved at
    # runtime through config.SHIPPED_STATEMENT_TEMPLATES_DIR and count/JSON
    # checked by packaging/tools/verify_dist.py.
    (str(REPO_ROOT / "statement_template_data"), "statement_template_data"),
]
# qt_material reads themes/*.xml, fonts/, resources/ and material.qss.template
# from its package directory at runtime; collect_data_files records them all.
datas += collect_data_files("qt_material")

# ---------------------------------------------------------------------------
# Modules imported dynamically (string/importlib/entry-point based)
# ---------------------------------------------------------------------------
hiddenimports = [
    # SQLCipher: the DB-API module imports its compiled extension indirectly.
    "sqlcipher3",
    "sqlcipher3.dbapi2",
    "sqlcipher3._sqlite3",
    # Rust DEK envelope core (PyO3 extension, imported by crypto_envelope).
    "cogni_vault",
    "cogni_vault.cogni_vault",
    # matplotlib: backend picked at runtime, PyInstaller's hook may only see Agg.
    "matplotlib.backends.backend_qtagg",
    "matplotlib.backends.backend_qt",
    "matplotlib.backends.qt_compat",
    # Qt modules loaded implicitly by QIcon/SVG and qt_material's UI loader.
    "PySide6.QtSvg",
    "PySide6.QtXml",
    "PySide6.QtUiTools",
    # qrcode selects its image factory by module name.
    "qrcode.image.pil",
    "qrcode.image.svg",
    # Optional network interface enumeration for the sync tab.
    "netifaces",
    # Excel export engines (pandas imports openpyxl by name).
    "openpyxl",
    "openpyxl.cell._writer",
    # PDF/tax/report stacks whose submodules are imported lazily.
    "pdfplumber",
    "pdfminer.high_level",
    "ofxparse",
    "reportlab",
    "spake2",
]

if sys.platform == "win32":
    hiddenimports += ["keyring.backends.Windows"]
elif sys.platform == "darwin":
    hiddenimports += ["keyring.backends.macOS"]
else:
    hiddenimports += [
        "keyring.backends.SecretService",
        "keyring.backends.kwallet",
    ]

# ---------------------------------------------------------------------------
# Exclusions: tests and developer tooling must not ship.
# ---------------------------------------------------------------------------
excludes = [
    "test",
    "tests",
    "pytest",
    "_pytest",
    "pytest_timeout",
    "ruff",
    "maturin",
    "PyInstaller",
    "pyinstaller_hooks_contrib",
    "pip",
    "wheel",
    "tkinter",
    "_tkinter",
    "test.support",
]

# ---------------------------------------------------------------------------
# Windows-only version resource + icon. Both are generated from the repository
# sources by packaging/tools/*.py so they cannot drift; build_windows.ps1 runs
# those tools before PyInstaller, and the spec regenerates them on demand when
# someone invokes PyInstaller directly.
# ---------------------------------------------------------------------------
version_file = PACKAGING_DIR / "windows_version_info.txt"
icon_file = PACKAGING_DIR / "CogniFinance.ico"
if sys.platform == "win32":
    if not version_file.is_file():
        _run_tool("gen_version_info.py")
    if not icon_file.is_file():
        _run_tool("make_ico.py")

exe_version = str(version_file) if sys.platform == "win32" and version_file.is_file() else None
exe_icon = str(icon_file) if sys.platform == "win32" and icon_file.is_file() else None

# Opt-in smoke instrumentation (packaging/hooks/rthook_smoke.py). It is inert
# unless COGNIFINANCE_PACKAGING_SMOKE_LOG is set, so a normal launch writes no
# files; packaging/build_windows.ps1's smoke test sets it deliberately.
runtime_hooks = []
rthook = PACKAGING_DIR / "hooks" / "rthook_smoke.py"
if rthook.is_file():
    runtime_hooks.append(str(rthook))

# ---------------------------------------------------------------------------
# Analysis / EXE / COLLECT
# ---------------------------------------------------------------------------
a = Analysis(
    [str(REPO_ROOT / "main.py")],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=runtime_hooks,
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=os.environ.get("COGNI_CODESIGN_IDENTITY") or None,
    entitlements_file=os.environ.get("COGNI_ENTITLEMENTS_FILE") or None,
    icon=exe_icon,
    version=exe_version,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

# macOS .app wrapper for the same one-directory payload (build_macos.sh then
# wraps it in a DMG). Signing/notarization are driven by environment variables
# and are documented in packaging/README.md; nothing is signed by default.
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=None,
        bundle_identifier="com.cognifinance.desktop",
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "CFBundleIdentifier": "com.cognifinance.desktop",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "NSRequiresAquaSystemAppearance": False,
        },
        codesign_identity=os.environ.get("COGNI_CODESIGN_IDENTITY") or None,
        entitlements_file=os.environ.get("COGNI_ENTITLEMENTS_FILE") or None,
    )
