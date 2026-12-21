"""
test_simple_review_nav.py -- the Money Review button opens the Review screen.

The Money header's button is the one-click path into Simple Review; it emits
the screen name and the shell navigates the stacked widget to it.
"""
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

import ui_main


class _Signal:
    def connect(self, *args, **kwargs):
        return None

    def __call__(self, *args, **kwargs):
        return None


class _NoBackgroundRunner:
    """BudgetApp schedules the audit sequence; a navigation test must not start it."""

    def __init__(self, *args, **kwargs):
        self._signals = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._signals.setdefault(name, _Signal())

    def start(self, *args, **kwargs):
        raise AssertionError("the background audit must not start in a navigation test")


def _close(app, gl, qapp):
    qapp.processEvents()
    app.close()
    app.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    gl.close()


def test_the_money_review_button_opens_the_review_screen(qapp, gl, monkeypatch):
    monkeypatch.setattr(ui_main, "TestRunnerManager", _NoBackgroundRunner)
    app = ui_main.BudgetApp(gl.db_path, gl.dek_hex)
    try:
        assert app.tab_simple_review is not None
        review_index = app._tab_names.index("Simple Review")

        app.tab_simple_money.review_button.click()
        qapp.processEvents()

        assert app.stacked_widget.currentIndex() == review_index
        assert app._tab_names[app.stacked_widget.currentIndex()] == "Simple Review"
    finally:
        _close(app, gl, qapp)
