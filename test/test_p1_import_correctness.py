"""P1-3 import correctness (card t_m9iub8ik).

Red-then-green coverage for the three acceptance criteria:
  c1 fees are not double-counted when the CSV gives a NET amount and a fee;
  c2 a journal CSV round trip keeps distinct same-day transactions distinct;
  c3 a failed import reports the rows already committed, plus the reasons.

Plus the two supporting defects: a failed journal parse must not leave phantom
accounts, and an OFX import must not create accounts before it knows every FX
rate it needs.
"""
import csv
import logging
import os
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QMessageBox, QWidget

import csv_transaction_import as csvi
import import_manager
import investment_engine
import ofx_import
import pdf_import
from ledger import GeneralLedger

DIAG = {"skipped_lines": [], "balance_mismatches": [], "unverified_count": 0}


def _ledger(path):
    gl = GeneralLedger(str(path), "00" * 32)
    ok, msg = gl.set_base_currency("CAD")
    assert ok, msg
    return gl


# ---------------------------------------------------------------------------
# c1 -- CSV amount column is a NET cash total: the fee must not be counted
#       twice by the engine.
# ---------------------------------------------------------------------------

_AMOUNT_CSV_HEADER = "Date,Symbol,Type,Quantity,Amount,Fee\n"


def _parse_amount_rows(tmp_path, text):
    path = tmp_path / "rows.csv"
    path.write_text(text, encoding="utf-8")
    mapping = csvi.ColumnMapping(
        date_col="Date", symbol_col="Symbol", action_col="Type",
        quantity_col="Quantity", amount_col="Amount", fee_col="Fee",
    )
    return csvi.parse_transaction_csv(str(path), mapping)


def _investment_ledger(tmp_path):
    gl = _ledger(tmp_path / "invest.db")
    ok, msg = gl.create_account("Cash", "Asset", "Cash and Cash Equivalents")
    assert ok, msg
    engine = investment_engine.InvestmentEngine(gl)
    ok, msg = engine.add_holding("ABC", "Investment: ABC", "Investment — Equities")
    assert ok, msg
    return gl, engine


def test_buy_amount_derived_price_does_not_add_the_fee_twice(tmp_path):
    """Buy: cash out is qty*price + fee, so price = (|amount| - fee) / qty."""
    result = _parse_amount_rows(
        tmp_path, _AMOUNT_CSV_HEADER + "2026-01-02,ABC,buy,10,-990.00,10.00\n")
    assert result.skipped == []
    row = result.rows[0]
    assert row.quantity * row.price + row.fee == D("990.00"), row.price
    assert row.price == D("98.00")

    gl, engine = _investment_ledger(tmp_path)
    ok, msg = engine.buy(row.symbol, row.date, row.quantity, row.price,
                         "Cash", fees=row.fee)
    assert ok, msg
    assert gl.accounts["Cash"].get_balance() == D("-990.00")


def test_sell_amount_derived_price_does_not_subtract_the_fee_twice(tmp_path):
    """Sell: proceeds are qty*price - fee, so price = (|amount| + fee) / qty."""
    gl, engine = _investment_ledger(tmp_path)
    ok, msg = engine.buy("ABC", "2026-01-01", D("10"), D("100.00"), "Cash")
    assert ok, msg

    result = _parse_amount_rows(
        tmp_path, _AMOUNT_CSV_HEADER + "2026-01-02,ABC,sell,10,990.00,10.00\n")
    assert result.skipped == []
    row = result.rows[0]
    assert row.quantity * row.price - row.fee == D("990.00"), row.price
    assert row.price == D("100.00")

    ok, msg = engine.sell(row.symbol, row.date, row.quantity, row.price,
                          "Cash", fees=row.fee)
    assert ok, msg
    assert gl.accounts["Cash"].get_balance() == D("-10.00")   # -1000 + 990


# ---------------------------------------------------------------------------
# c2 -- journal CSV round trip keeps two same-day, same-description
#       transactions distinct.
# ---------------------------------------------------------------------------

def test_journal_round_trip_keeps_same_day_transactions_distinct(tmp_path):
    src = _ledger(tmp_path / "src.db")
    for amount in ("5.00", "7.00"):
        ok, msg = src.record_transaction(
            "2026-01-02", "coffee",
            [("Groceries", amount, "0"), ("Checking Account", "0", amount)])
        assert ok, msg

    csv_path = tmp_path / "journal.csv"
    src.export_journal_csv(str(csv_path))

    dst = _ledger(tmp_path / "dst.db")
    imported = dst.import_ledger_csv(str(csv_path))
    assert imported == 2
    coffee = [t for t in dst.transactions
              if t.date == "2026-01-02" and t.description == "coffee"]
    assert len(coffee) == 2, [(t.date, t.description) for t in dst.transactions]
    assert dst.accounts["Groceries"].get_balance() == D("12.00")


def test_old_six_column_journal_still_imports(tmp_path):
    """Files exported before the transaction-id column keep the legacy grouping."""
    path = tmp_path / "old.csv"
    path.write_text(
        "Date,Description,Account Name,Account Type,Debit ($),Credit ($)\n"
        "2026-01-02,x,Checking Account,Asset,5.00,\n"
        "2026-01-02,x,Salary Income,Revenue,,5.00\n",
        encoding="utf-8")

    dst = _ledger(tmp_path / "old.db")
    assert dst.import_ledger_csv(str(path)) == 1
    assert dst.accounts["Checking Account"].get_balance() == D("5.00")


def test_failed_journal_parse_leaves_no_phantom_account(tmp_path):
    """A rollback while parsing must not leave the created account in memory."""
    gl = _ledger(tmp_path / "phantom.db")
    before = set(gl.accounts)
    header = ["Date", "Description", "Account Name", "Account Type",
              "Debit (base)", "Credit (base)", "Currency", "Native Debit",
              "Native Credit", "FX Rate", "FX Rate Date", "FX Rate Source",
              "Base Currency", "Account Label"]
    rows = [
        # Creates the account, then the second row's FX rate fails to parse.
        ["2026-01-02", "first", "Brand New Account", "Asset",
         "5.00", "", "", "", "", "", "", "", "", ""],
        ["2026-01-03", "bad rate", "Checking Account", "Asset",
         "5.00", "", "USD", "5.00", "", "not-a-rate", "2026-01-03", "manual", "", ""],
    ]
    path = tmp_path / "bad.csv"
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)

    with pytest.raises(ValueError):
        gl.import_ledger_csv(str(path))

    assert "Brand New Account" not in gl.accounts
    assert set(gl.accounts) == before


# ---------------------------------------------------------------------------
# OFX -- a missing FX rate must abort before any account is created.
# ---------------------------------------------------------------------------

def _ofx_text(curdef, txns, bal_start, bal_end, acctid="987654321"):
    body = "".join(
        f"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{d}<TRNAMT>{a}<FITID>{fid}<NAME>{n}</STMTTRN>"
        for d, a, fid, n in txns)
    return f"""OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>20260301<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>
<BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS><CURDEF>{curdef}
<BANKACCTFROM><BANKID>123<ACCTID>{acctid}<ACCTTYPE>CHECKING</BANKACCTFROM>
<BANKTRANLIST><DTSTART>20260101<DTEND>20260301
{body}
</BANKTRANLIST><LEDGERBAL><BALAMT>{bal_end}<DTASOF>20260301</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


def test_ofx_missing_rate_creates_no_accounts(tmp_path):
    gl = _ledger(tmp_path / "ofx.db")
    before = set(gl.accounts)
    path = tmp_path / "usd.ofx"
    path.write_text(
        _ofx_text("USD", [("20260105120000", "-45.20", "U1", "COFFEE SHOP")], 0, -45.20),
        encoding="utf-8")

    with pytest.raises(ValueError) as excinfo:
        ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)

    assert "No USD->CAD rate" in str(excinfo.value)
    assert "Nothing was imported" in str(excinfo.value)
    assert set(gl.accounts) == before
    assert gl.transactions == []


# ---------------------------------------------------------------------------
# c3 -- a failure part-way through an import reports the rows already
#       committed and the reasons, instead of reporting a total failure.
# ---------------------------------------------------------------------------

def _run_pdf(gl, files, monkeypatch, fake_parse):
    monkeypatch.setattr(pdf_import, "parse_statement_to_transactions", fake_parse)
    out = {}
    thread = pdf_import.PDFImportThread([str(f) for f in files], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()
    return out


def test_pdf_partial_failure_reports_committed_rows_and_reasons(tmp_path, monkeypatch, caplog):
    gl = _ledger(tmp_path / "pdf.db")
    good_file = tmp_path / "good.pdf"
    good_file.write_bytes(b"good statement")
    bad_file = tmp_path / "bad.pdf"
    bad_file.write_bytes(b"bad statement")

    rejected_tx = {
        "date": "2026-01-05", "description": "no such account", "amount": D("5.00"),
        "lines": [("Not An Account", D("5.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("5.00"))],
        "contra_account": "Checking Account",
    }
    posted_tx = {
        "date": "2026-01-06", "description": "shop", "amount": D("20.00"),
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
        "contra_account": "Checking Account",
    }

    def fake_parse(path, *args, **kwargs):
        if os.path.basename(str(path)) == "bad.pdf":
            raise RuntimeError("statement parser exploded")
        return ([dict(rejected_tx), dict(posted_tx)], dict(DIAG))

    with caplog.at_level(logging.ERROR, logger="pdf_import"):
        out = _run_pdf(gl, [good_file, bad_file], monkeypatch, fake_parse)

    assert "error" not in out, out                      # not a total-failure report
    assert out.get("n") == 1, out                       # the committed row is reported
    reasons = [item["reason"] for item in out["review"]["rejected_by_ledger"]]
    assert any("Missing account" in reason for reason in reasons), reasons
    assert any("statement parser exploded" in reason for reason in reasons), reasons
    assert any(record.exc_info for record in caplog.records), caplog.records


def test_pdf_row_without_contra_account_still_imports(tmp_path, monkeypatch):
    gl = _ledger(tmp_path / "pdf.db")
    path = tmp_path / "one.pdf"
    path.write_bytes(b"statement")
    tx = {
        "date": "2026-01-05", "description": "shop", "amount": D("20.00"),
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
        "statement_balance": D("-20.00"),      # no contra_account on the parsed row
    }

    out = _run_pdf(gl, [path], monkeypatch,
                   lambda *args, **kwargs: ([dict(tx)], dict(DIAG)))

    assert "error" not in out, out
    assert out.get("n") == 1, out
    assert len(gl.transactions) == 1


def test_ofx_partial_failure_reports_committed_rows(tmp_path, monkeypatch):
    gl = _ledger(tmp_path / "ofx.db")
    good_file = tmp_path / "good.ofx"
    good_file.write_text(
        _ofx_text("CAD", [("20260105120000", "-12.00", "C1", "COFFEE SHOP")], 0, -12.00,
                  acctid="111122223"),
        encoding="utf-8")
    bad_file = tmp_path / "bad.ofx"
    bad_file.write_bytes(b"this is not an OFX file")

    out = {}
    thread = ofx_import.OFXImportThread([str(good_file), str(bad_file)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()

    assert "error" not in out, out
    assert out.get("n") == 1, out
    assert out["review"].get("error"), out["review"]
    assert len(gl.transactions) == 1


# ---------------------------------------------------------------------------
# c3 (UI hand-off) -- the committed count and the abort reason must reach the
#       user. OFXImportThread reports them on finished_signal(review["error"]);
#       _on_ofx_finished must surface that as a warning, not a plain success.
# ---------------------------------------------------------------------------

class _CapturingMessageBox:
    """Stand-in for QMessageBox's static helpers; records each call."""

    calls = []

    @classmethod
    def warning(cls, parent, title, text, *args, **kwargs):
        cls.calls.append(("warning", title, text))

    @classmethod
    def information(cls, parent, title, text, *args, **kwargs):
        cls.calls.append(("information", title, text))


def _ofx_review(**overrides):
    review = {
        "suggested_matches": [],
        "skipped_count": 0,
        "skipped_duplicates": 0,
        "new_accounts": [],
        "needs_review": [],
        "balance_warnings": [],
        "clearing_account_transfers": 0,
    }
    review.update(overrides)
    return review


def test_ofx_finished_surfaces_partial_failure_as_warning(tmp_path, monkeypatch):
    gl = _ledger(tmp_path / "ofx_ui.db")
    manager = import_manager.ImportManager(gl, QWidget())
    _CapturingMessageBox.calls = []
    monkeypatch.setattr(import_manager, "QMessageBox", _CapturingMessageBox)

    reason = "Error processing bad.ofx:\nnot enough values to unpack (expected 2, got 1)"
    manager._on_ofx_finished(1, _ofx_review(error=reason))

    kinds = [call[0] for call in _CapturingMessageBox.calls]
    assert kinds == ["warning"], _CapturingMessageBox.calls
    _kind, _title, text = _CapturingMessageBox.calls[0]
    assert "1 transaction(s) were committed" in text, text
    assert "not enough values to unpack" in text, text
    assert "Successfully imported" not in text, text


def test_ofx_finished_keeps_the_success_dialog_without_an_error(tmp_path, monkeypatch):
    gl = _ledger(tmp_path / "ofx_ui_ok.db")
    manager = import_manager.ImportManager(gl, QWidget())
    _CapturingMessageBox.calls = []
    monkeypatch.setattr(import_manager, "QMessageBox", _CapturingMessageBox)

    manager._on_ofx_finished(2, _ofx_review())

    kinds = [call[0] for call in _CapturingMessageBox.calls]
    assert kinds == ["information"], _CapturingMessageBox.calls
    text = _CapturingMessageBox.calls[0][2]
    assert "Successfully imported 2 transaction(s)." in text, text
