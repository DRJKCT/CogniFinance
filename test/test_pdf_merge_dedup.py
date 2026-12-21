"""P1-2 PDF residual (c4, c5): a confirmed PDF suggested merge must record the
statement-fingerprint id, so re-importing the same PDF adds no rows.

Drives the real PDFImportThread (the parser seam is monkeypatched, as the other
PDF-import tests do) and the real merge path ImportManager._process_confirmed_matches,
which is exactly what SuggestedMatchesDialog hands it.
"""
import hashlib
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QWidget

import import_manager
import pdf_import
from ledger import GeneralLedger

PARSED = {
    "date": "2026-01-05",
    "description": "COFFEE SHOP",
    "amount": D("45.20"),
    "lines": [("Groceries", D("45.20"), D("0.00")),
              ("Checking Account", D("0.00"), D("45.20"))],
    "contra_account": "Checking Account",
}
DIAG = {"skipped_lines": [], "balance_mismatches": [], "unverified_count": 0}


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _install_parser(monkeypatch):
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, gl, **kwargs: ([dict(PARSED)], dict(DIAG)))


def _run_pdf(gl, path):
    out = {}
    thread = pdf_import.PDFImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()
    assert "error" not in out, out
    return out


def _live_money_rows(gl):
    """Rows that still count as the money: not voided, not the reversal pair half."""
    return [t for t in gl.transactions
            if not t.is_voided and t.reverses_tx_id is None]


@pytest.mark.parametrize("pending_imported_id, expected_match_type", [
    (None, "bank_to_bank"),
    ("android_123", "mobile_to_bank"),
])
def test_pdf_merge_records_fingerprint_id_and_reimport_adds_no_rows(
        tmp_path, monkeypatch, pending_imported_id, expected_match_type):
    gl = _fresh(tmp_path / "pdf_merge.db")
    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP",
        [("Checking Account", "45.20", "0"), ("Groceries", "0", "45.20")],
        imported_id=pending_imported_id)
    assert ok, msg
    pending = next(t for t in gl.transactions if t.description == "COFFEE SHOP")

    path = tmp_path / "statement.pdf"
    path.write_bytes(b"%PDF-1.4 same statement, re-imported later")
    _install_parser(monkeypatch)

    first = _run_pdf(gl, path)
    assert first["n"] == 0
    matches = first["review"]["suggested_matches"]
    assert len(matches) == 1, matches
    match = matches[0]
    assert match["pending_id"] == pending.id
    assert match["match_type"] == expected_match_type

    file_key = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    expected_id = f"{file_key}::2026-01-05::COFFEE SHOP::45.20::0"

    manager = import_manager.ImportManager(gl, QWidget())
    errors = manager._process_confirmed_matches(matches)
    assert errors == []
    merged = next(t for t in gl.transactions
                  if t.description == "COFFEE SHOP" and not t.is_voided
                  and t.reverses_tx_id is None)
    assert merged.reconciled is True

    count_before = len(gl.transactions)
    again = _run_pdf(gl, path)
    assert again["n"] == 0, again
    # c5: still exactly one live row carrying the money, and it is the merge.
    live = _live_money_rows(gl)
    assert [t.id for t in live] == [merged.id], live
    assert len(gl.transactions) == count_before
    assert again["review"]["skipped_duplicates"] == 1, again["review"]

    # c4: the merged row records the statement's own fingerprint id, not the
    # pending row's old id, and the id is the stable PDF fingerprint.
    assert merged.imported_id == expected_id
