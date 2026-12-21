"""
test_suggested_matches.py -- the suggested-matches dialog: it must open in both
modes, read the mode from the persisted setting rather than a defaulted parent
attribute, take the pooled path in Simple Mode, and reach the nested pattern
dialog (the line that used to sit behind the crash).
"""
from types import SimpleNamespace

from PySide6.QtWidgets import QDialog

import simple_mode
from import_manager import SuggestedMatchesDialog


def one_match():
    return {
        "parsed_tx": {
            "date": "2026-01-05",
            "description": "COFFEE SHOP",
            "amount": 4.50,
            "contra_account": "Groceries",
        },
        "pending_id": 999,
    }


def test_the_dialog_opens_in_both_modes_with_the_persisted_mode(qapp, gl, monkeypatch):
    for simple in (False, True):
        monkeypatch.setattr(simple_mode, "is_simple_mode", lambda s=simple: s)

        dialog = SuggestedMatchesDialog([one_match()], gl)

        assert dialog.is_simple_mode is simple
        dialog.deleteLater()


def test_simple_mode_reads_the_pooled_pattern_and_pro_mode_does_not(qapp, gl, monkeypatch):
    calls = []

    def record(self, merchant_display, category):
        calls.append((merchant_display, category))

    monkeypatch.setattr(SuggestedMatchesDialog, "_pooled_pattern", record)

    monkeypatch.setattr(simple_mode, "is_simple_mode", lambda: True)
    SuggestedMatchesDialog([one_match()], gl).deleteLater()
    assert calls, "Simple Mode must read the pooled pattern"

    calls.clear()
    monkeypatch.setattr(simple_mode, "is_simple_mode", lambda: False)
    SuggestedMatchesDialog([one_match()], gl).deleteLater()
    assert not calls, "Pro Mode must not read the pooled pattern"


def test_the_simple_pattern_dialog_reaches_its_nested_window(qapp, gl, monkeypatch):
    monkeypatch.setattr(simple_mode, "is_simple_mode", lambda: True)
    opened = []

    monkeypatch.setattr(QDialog, "exec", lambda self: opened.append(type(self).__name__) or 0)

    dialog = SuggestedMatchesDialog([one_match()], gl)
    monkeypatch.setattr(
        dialog, "_pooled_pattern",
        lambda merchant_display, category: {
            "pooled_count": 2, "occurrences": 3, "count_total": 4,
        },
    )

    dialog._expand_pattern_simple("coffee shop", "Coffee Shop", "Groceries")

    assert opened == ["QDialog"], "the nested pattern window must open"
