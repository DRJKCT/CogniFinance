"""Packaging smoke instrumentation (opt-in, writes nothing unless asked).

Installed as a PyInstaller runtime hook by ``packaging/cognifinance.spec``.
Runtime hooks run once inside the frozen bootloader, before the app's first
line of code, so a record here proves the bundled interpreter and the packaged
extension modules really started -- not that the source tree does.

It is completely inert in production: with ``COGNIFINANCE_PACKAGING_SMOKE_LOG``
unset the hook returns immediately and opens no files. When the variable is set
to a file path (what ``packaging/build_windows.ps1`` does for its launch smoke),
the hook appends:

* frozen-environment facts (executable, _MEIPASS, cwd, Python version);
* an import probe for the modules packaging is responsible for (SQLCipher, the
  Rust vault core, PySide6 + its Qt plugins, matplotlib's Qt backend,
  qt_material, the app module graph);
* a faulthandler stream to the same file, so a native crash later leaves a
  traceback;
* a chained ``sys.excepthook`` that appends any unhandled exception before
  PyInstaller's own windowed traceback dialog appears.

The log is packaging evidence only; no app behaviour depends on it.
"""
import os
import sys
import traceback


def _install() -> None:
    log_path = os.environ.get("COGNIFINANCE_PACKAGING_SMOKE_LOG")
    if not log_path:
        return

    stream = open(log_path, "a", encoding="utf-8", buffering=1)

    def write(message: str) -> None:
        try:
            stream.write(message + "\n")
            stream.flush()
        except Exception:
            pass

    write("=" * 70)
    write("CogniFinance packaging smoke log")
    write(f"python        : {sys.version.splitlines()[0]}")
    write(f"executable    : {sys.executable}")
    write(f"frozen        : {getattr(sys, 'frozen', False)}")
    write(f"meipass       : {getattr(sys, '_MEIPASS', '<not set>')}")
    write(f"cwd           : {os.getcwd()}")
    write(f"QT_QPA_PLATFORM: {os.environ.get('QT_QPA_PLATFORM', '<unset>')}")

    # Keep a native-crash traceback in the same file (faulthandler is stdlib).
    try:
        import faulthandler

        faulthandler.enable(stream)
        write("faulthandler  : enabled")
    except Exception as error:  # pragma: no cover - diagnostic best effort
        write(f"faulthandler  : FAILED {error!r}")

    probe_modules = (
        "sqlcipher3.dbapi2",
        "cogni_vault",
        "PySide6.QtWidgets",
        "PySide6.QtSvg",
        "PySide6.QtUiTools",
        "matplotlib.backends.backend_qtagg",
        "qt_material",
        "matplotlib",
        "pandas",
        "keyring",
        "reportlab",
        "pdfplumber",
        "openpyxl",
        "qrcode",
        "ui_main",
    )
    for module_name in probe_modules:
        try:
            __import__(module_name)
            write(f"import OK     : {module_name}")
        except Exception:
            write(f"import FAILED : {module_name}")
            write(traceback.format_exc())

    previous_hook = sys.excepthook

    def chained_excepthook(exc_type, exc_value, exc_tb):
        write("UNHANDLED EXCEPTION during frozen startup/run:")
        write("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        try:
            previous_hook(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = chained_excepthook
    write("smoke hook    : armed")


try:
    _install()
except Exception:  # never let packaging instrumentation break a launch
    pass
