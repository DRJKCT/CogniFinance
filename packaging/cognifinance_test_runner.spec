# -*- mode: python ; coding: utf-8 -*-
"""Build the console pytest runner used by scheduled packaged-app audits."""
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

REPO_ROOT = Path(SPECPATH).resolve().parent.parent  # noqa: F821
runner_script = REPO_ROOT / "packaging" / "tools" / "run_integrity_tests.py"

datas = []
test_dir = REPO_ROOT / "test"
for source in test_dir.rglob("*"):
    if (
        not source.is_file()
        or source.suffix.lower() == ".key"
        or "__pycache__" in source.parts
        or source.suffix.lower() in {".pyc", ".pyo"}
    ):
        continue
    destination = source.parent.relative_to(REPO_ROOT)
    datas.append((str(source), str(destination)))

for source in REPO_ROOT.glob("*.py"):
    datas.append((str(source), "."))

changelog = REPO_ROOT / "Changelog.md"
if changelog.is_file():
    datas.append((str(changelog), "."))

datas.extend([
    (str(REPO_ROOT / "icon.png"), "."),
    (str(REPO_ROOT / "icons"), "icons"),
    (str(REPO_ROOT / "tax_templates"), "tax_templates"),
])
datas += collect_data_files("qt_material")

hiddenimports = {"pytest", "pytest_timeout"}
for source in REPO_ROOT.glob("*.py"):
    if source.name == runner_script.name:
        continue
    hiddenimports.add(source.stem)

a = Analysis(
    [str(runner_script)],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=sorted(hiddenimports),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "ruff",
        "maturin",
        "PyInstaller",
        "pyinstaller_hooks_contrib",
        "pip",
        "tkinter",
        "_tkinter",
        "test.support",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CogniFinance-test-runner",
    debug=False,
    strip=False,
    upx=False,
    console=True,
)
