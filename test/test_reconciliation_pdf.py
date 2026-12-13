"""Slice 1 #11: reconciliation PDF escaping and signed cleared totals."""
from decimal import Decimal as D

import pdfplumber

import report_engine
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def test_pdf_escapes_text_and_uses_the_cleared_balance(tmp_path):
    gl = _fresh(tmp_path / "recon.db")
    ok, msg = gl.record_transaction(
        "2026-01-05", "shop",
        [("Groceries", "10", "0"), ("Checking Account", "0", "10")])
    assert ok, msg
    gl.mark_reconciled(gl.transactions[-1].id, True)
    ok, msg = gl.record_transaction(
        "2026-01-06", "AT&T <refund> & more",
        [("Checking Account", "5", "0"), ("Groceries", "0", "5")])
    assert ok, msg

    pdf_path = tmp_path / "recon.pdf"
    result = report_engine.ReportEngine.generate_reconciliation_pdf(
        gl, "Checking Account", "2026-01-01", "2026-01-31",
        D("-5.00"), str(pdf_path))

    assert result is True and pdf_path.exists()
    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "AT&T" in text
    assert "& more" in text

    _uncleared, cleared = report_engine.reconciliation_pdf_totals(
        gl, "Checking Account", "2026-01-01", "2026-01-31")
    assert cleared == gl.cleared_balance_as_of("Checking Account", "2026-01-31")
    assert cleared == D("-10.00")
