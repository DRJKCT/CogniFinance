"""
conftest.py -- pytest setup for the Investments / Crypto UI safety net.

What this does
  * Forces Qt's "offscreen" platform so no windows flash up (set before any
    PySide6 import).
  * Finds the project folder (the one holding investment_engine.py) and puts
    it on sys.path. Override with the COGNI_ROOT environment variable.
  * Makes every test start with a real GeneralLedger on a real SQLCipher
    database in a temp folder.
  * Replaces QMessageBox.warning/information/critical/question and
    QDialog.exec with recorders, so nothing can block waiting for a click and
    a test can see exactly what the user would have been shown.
  * Fails a test if an exception escaped inside a Qt slot (PyQt would
    otherwise abort the process or print and carry on).
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _find_project_root() -> Path:
    env = os.environ.get("COGNI_ROOT")
    if env:
        return Path(env).resolve()
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "investment_engine.py").exists():
            return parent
    raise RuntimeError(
        "Could not find investment_engine.py above this folder. Set COGNI_ROOT to the "
        "folder that contains it."
    )


ROOT = _find_project_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import ui_support  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _no_escaped_qt_exceptions(monkeypatch):
    """An exception inside a Qt slot never reaches pytest by itself. Catch it
    here and fail the test."""
    errors = []

    def hook(exc_type, exc, tb):
        errors.append(exc)

    monkeypatch.setattr(sys, "excepthook", hook)
    yield
    assert not errors, f"Exception escaped inside a Qt slot: {errors[0]!r}"


@pytest.fixture(autouse=True)
def _no_unexpected_modal_boxes(monkeypatch):
    """Nothing may block waiting for a click. A message box or modal dialog that
    a test did not prepare for fails that test at once, naming what appeared,
    instead of hanging the run. Tests that expect them use the `ui_env` fixture
    (or install their own recorder), which replaces this guard."""
    from PySide6.QtWidgets import QDialog, QMessageBox

    def make(kind):
        def fn(parent, title, text, *args, **kwargs):
            raise AssertionError(f"Unexpected {kind} box: {title!r}: {text!r}")
        return staticmethod(fn)

    for kind in ("warning", "information", "critical", "question"):
        monkeypatch.setattr(QMessageBox, kind, make(kind))

    def no_dialog(dlg):
        raise AssertionError(f"Unexpected modal dialog {type(dlg).__name__!r}")
    monkeypatch.setattr(QDialog, "exec", no_dialog)


@pytest.fixture(autouse=True)
def _no_animations(monkeypatch):
    """Transitions are instant unless a test is about the animation itself, so
    every other test sees a settled screen the moment a card opens or closes."""
    from slide_card import CardHost
    monkeypatch.setattr(CardHost, "animations_enabled", False)


@pytest.fixture
def ui_env(qapp, monkeypatch):
    """Message-box and modal-dialog recorders, installed for one test."""
    messages = ui_support.MessageLog()
    messages.install(monkeypatch)
    dialogs = ui_support.DialogScripts()
    dialogs.install(monkeypatch)
    return ui_support.UiEnv(messages=messages, dialogs=dialogs)


@pytest.fixture
def gl(tmp_path):
    """A real GeneralLedger (SQLCipher) in a temp folder, with a cash account."""
    return ui_support.make_ledger(tmp_path)
