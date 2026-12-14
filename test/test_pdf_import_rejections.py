"""Ported from the quarantined test_pdf.py, adapted to the current parser seam.

The original replaced ``parser_integration.TXS``, which no longer exists. Here
the thread's parser function is monkeypatched so the thread body and the
rejected_by_ledger channel are exercised without a PDF file.
"""
from decimal import Decimal as D

import pdf_import
from ledger import GeneralLedger


def _ok(result, label):
    assert result[0], f"{label}: {result[1]}"


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    _ok(gl.set_base_currency("CAD"), "base")
    return gl


def _run(gl, txs, monkeypatch, path):
    diagnostics = {"skipped_lines": [], "balance_mismatches": [], "unverified_count": 0}
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda *args, **kwargs: (txs, dict(diagnostics)))
    out = {}
    thread = pdf_import.PDFImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, r=r))
    thread.error_signal.connect(lambda m: out.update(err=m))
    thread.run()
    assert "err" not in out, out
    return out


def test_pdf_import_rejects_rows_with_reasons(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "pd.db")
    path = tmp_path / "a.pdf"
    path.write_bytes(b"statement")
    _ok(gl.create_account("US Bank", "Asset", currency="USD"), "usd")
    _ok(gl.create_account("Credit Card CAD", "Liability"), "card")
    _ok(gl.set_fx_rate("2026-01-01", "USD", "CAD", "1.30"), "rate")

    base_tx = {
        "date": "2026-01-05", "description": "Shop", "amount": D("20.00"),
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Credit Card CAD", D("0.00"), D("20.00"))],
        "contra_account": "Credit Card CAD",
    }
    result = _run(gl, [base_tx], monkeypatch, path)
    assert result["n"] == 1 and not result["r"]["rejected_by_ledger"]

    usd_tx = {
        "date": "2026-01-06", "description": "US store", "amount": D("10.00"),
        "lines": [("Groceries", D("10.00"), D("0.00")),
                  ("US Bank", D("0.00"), D("10.00"))],
        "contra_account": "US Bank", "statement_balance": D("-10.00"),
    }
    result = _run(gl, [usd_tx], monkeypatch, path)
    assert result["n"] == 1
    assert gl.accounts["US Bank"].get_native_balance() == D("-10.00")
    assert gl.accounts["US Bank"].get_balance() == D("-13.00")

    early = dict(usd_tx, date="2025-06-01", description="too early")
    follow_on = {
        "date": "2026-01-08", "description": "Shop 2", "amount": D("21.00"),
        "lines": [("Groceries", D("21.00"), D("0.00")),
                  ("Credit Card CAD", D("0.00"), D("21.00"))],
        "contra_account": "Credit Card CAD",
    }
    result = _run(gl, [early, follow_on], monkeypatch, path)
    assert result["n"] == 1
    rejected = result["r"]["rejected_by_ledger"]
    assert len(rejected) == 1 and "No USD->CAD rate" in rejected[0]["reason"]

    split = {
        "date": "2026-01-09", "description": "split", "amount": D("10.00"),
        "lines": [("Groceries", D("6.00"), D("0.00")),
                  ("Uncategorized Expense", D("4.00"), D("0.00")),
                  ("US Bank", D("0.00"), D("10.00"))],
        "contra_account": "US Bank",
    }
    result = _run(gl, [split], monkeypatch, path)
    assert result["n"] == 0
    assert "two-line" in result["r"]["rejected_by_ledger"][0]["reason"]
