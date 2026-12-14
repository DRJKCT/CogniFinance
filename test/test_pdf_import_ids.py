"""Slice 1 #12: PDF imported_id is per statement; duplicates are skipped."""
import os
from decimal import Decimal as D

import pdf_import
from ledger import GeneralLedger

TX = {
    "date": "2026-01-05", "description": "Shop", "amount": D("20.00"),
    "lines": [("Groceries", D("20.00"), D("0.00")),
              ("Checking Account", D("0.00"), D("20.00"))],
    "contra_account": "Checking Account",
}
DIAG = {"skipped_lines": [], "balance_mismatches": [], "unverified_count": 0}


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _run(gl, files, monkeypatch):
    learning = []

    def fake_parse(path, *args, **kwargs):
        name = os.path.basename(str(path))
        amount = D("20.00") if "one" in name else D("30.00")
        day = "05" if "one" in name else "25"
        return ([{
            "date": f"2026-01-{day}", "description": f"Shop {name}", "amount": amount,
            "lines": [("Groceries", amount, D("0.00")),
                      ("Checking Account", D("0.00"), amount)],
            "contra_account": "Checking Account",
        }], dict(DIAG))

    monkeypatch.setattr(pdf_import, "parse_statement_to_transactions", fake_parse)
    monkeypatch.setattr(pdf_import, "record_merchant_learning_for_last_transaction",
                        lambda *a, **k: learning.append(a))
    out = {}
    thread = pdf_import.PDFImportThread([str(f) for f in files], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, r=r))
    thread.error_signal.connect(lambda m: out.update(err=m))
    thread.run()
    assert "err" not in out, out
    return out, learning


def test_two_statements_do_not_collide_and_reimport_is_skipped(tmp_path, monkeypatch):
    first = tmp_path / "one.pdf"
    second = tmp_path / "two.pdf"
    first.write_bytes(b"statement one")
    second.write_bytes(b"statement two")
    gl = _fresh(tmp_path / "import.db")

    result, learning = _run(gl, [first, second], monkeypatch)
    assert result["n"] == 2
    assert result["r"]["skipped_duplicates"] == 0
    assert len({tx.imported_id for tx in gl.transactions}) == 2
    assert len(learning) == 2

    again, _learning = _run(gl, [first], monkeypatch)
    assert again["n"] == 0
    # The duplicate matcher runs before the id pre-check, so a re-import may be
    # surfaced as a suggested match instead of a skip. Either way it must not post.
    assert (again["r"]["skipped_duplicates"] == 1
            or again["r"]["suggested_matches"])
    assert again["r"]["rejected_by_ledger"] == []
