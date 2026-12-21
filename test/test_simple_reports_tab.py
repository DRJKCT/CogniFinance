"""Simple Reports: the chart's default period must match the statement's.

The statement defaults to Jan 1..today, which is a year-to-date period.  The
chart timeframe used to default to "Current Month", so the two halves of the
same screen described different periods.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from datetime import datetime

from PySide6.QtWidgets import QApplication

from ledger import GeneralLedger
from simple_reports_tab import SimpleReportsTab

DEK = "ab" * 32


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_chart_timeframe_defaults_to_the_statement_period(app, tmp_path):
    gl = GeneralLedger(str(tmp_path / "reports.db"), DEK)
    assert gl.set_base_currency("CAD")[0]
    tab = SimpleReportsTab(gl, now_fn=lambda: datetime(2026, 11, 15, 9, 0))

    assert tab.timeframe_combo.currentData() == "year"
    assert tab.timeframe_combo.currentText() == "Current Year"

    # The statement defaults to Jan 1..today, so the chart's year start agrees.
    start = tab.report_start_edit.date()
    assert (start.month(), start.day()) == (1, 1)
    assert tab.year_edit.date().year() == start.year()
