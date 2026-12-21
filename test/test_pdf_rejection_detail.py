"""P3 card t_0fpj9ogy: the PDF import review must list rejected_by_ledger rows
(date, description and reason) in the detail panel, not only a rejected count.

The summary already said "N transaction(s) were rejected by the ledger"; the
detail text omitted the reasons, so the user could not tell which rows failed or
why. This captures the review box's detailed text.
"""
from PySide6.QtWidgets import QMessageBox, QWidget

import import_manager
from ledger import GeneralLedger


class _CapturingMessageBox:
    """Stand-in for QMessageBox that records the text it was given."""

    Icon = QMessageBox.Icon
    StandardButton = QMessageBox.StandardButton
    last = None

    def __init__(self, parent=None):
        self.parent = parent
        self.window_title = ""
        self.text = ""
        self.detail_text = None
        type(self).last = self

    def setIcon(self, icon):
        self.icon = icon

    def setWindowTitle(self, title):
        self.window_title = title

    def setText(self, text):
        self.text = text

    def setDetailedText(self, text):
        self.detail_text = text

    def setStandardButtons(self, buttons):
        self.buttons = buttons

    def exec(self):
        return 0


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def test_pdf_review_detail_lists_rejections_with_reasons(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "reject_detail.db")
    manager = import_manager.ImportManager(gl, QWidget())

    monkeypatch.setattr(import_manager, "QMessageBox", _CapturingMessageBox)

    review = {
        "skipped_lines": [],
        "balance_mismatches": [],
        "unverified_count": 0,
        "suggested_matches": [],
        "skipped_duplicates": 0,
        "rejected_by_ledger": [
            {
                "file": "statement.pdf",
                "date": "2026-01-06",
                "description": "US store",
                "reason": "No USD->CAD rate for 2025-06-01",
            },
            {
                "file": "statement.pdf",
                "date": "2026-01-09",
                "description": "split purchase",
                "reason": "Only simple two-line statement entries can post",
            },
        ],
    }

    manager._on_pdf_finished(0, review)

    box = _CapturingMessageBox.last
    assert box is not None
    # The summary still carries the rejected count ...
    assert "2 transaction(s) were rejected by the ledger" in box.text
    # ... and the detail panel must name each row and its reason.
    detail = box.detail_text or ""
    assert "rejected by the ledger" in detail.lower()
    for expected in ("2026-01-06", "US store", "No USD->CAD rate for 2025-06-01",
                     "2026-01-09", "split purchase",
                     "Only simple two-line statement entries can post"):
        assert expected in detail, detail
