"""P3 card #8: OFX CREDITLINE detection and the liability reconciliation sign.

Part 1 -- ofx_import compared the *numeric* ofxparse AccountType code against
keyword strings, so the OFX file's ACCTTYPE text (e.g. CREDITLINE) was never
read and a line of credit in BANKMSGSRSV1 became an Asset (payment direction
inverted). The raw ACCTTYPE text has to take part in the keyword check.

Part 2 -- reconcile_tab computed difference = statement_balance - cleared.
``cleared_balance_as_of`` is credit-normal for a liability (positive when you
owe), while a card statement is entered in bank sign (negative when you owe),
so the two figures could never tie. The tab has to reverse the liability
statement figure (and say so).
"""
from decimal import Decimal as D

import pytest
from PySide6.QtCore import QDate

import ofx_import
from ledger import GeneralLedger
from reconcile_tab import ReconcileTab


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _bank_ofx_text(accttype, rows, ending_balance, acctid="55554444"):
    body = "".join(
        f"<STMTTRN><TRNTYPE>{t}<DTPOSTED>{d}<TRNAMT>{a}<FITID>{fid}<NAME>{n}</STMTTRN>"
        for t, d, a, fid, n in rows)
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
<BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS><CURDEF>CAD
<BANKACCTFROM><BANKID>123<ACCTID>{acctid}<ACCTTYPE>{accttype}</BANKACCTFROM>
<BANKTRANLIST><DTSTART>20260101<DTEND>20260301
{body}
</BANKTRANLIST><LEDGERBAL><BALAMT>{ending_balance}<DTASOF>20260301</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


@pytest.mark.parametrize("accttype", ["CREDITLINE", "MORTGAGE"])
def test_creditline_bank_statement_maps_to_liability(tmp_path, accttype):
    path = tmp_path / "loc.ofx"
    path.write_text(_bank_ofx_text(
        accttype,
        [("PAYMENT", "20260105120000", "100.00", "L1", "LINE OF CREDIT PAYMENT")],
        -500), encoding="utf-8")

    info = ofx_import.inspect_ofx_account(str(path))
    assert info["is_investment"] is False
    assert info["is_asset"] is False, f"{accttype} must not become an Asset"
    assert info["detected_type"] == "Liability"

    gl = _fresh(tmp_path / "loc.db")
    txns, new_accounts, _matches = ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)
    account = info["suggested_name"]
    assert gl.accounts[account].account_type == "Liability"
    assert (account, "Liability") in new_accounts

    # A payment reduces what is owed: debit the liability, credit clearing.
    lines = {tx["imported_id"]: tx["lines"] for tx in txns}[f"{account}::L1"]
    assert lines[0][0] == account and lines[0][1] == D("100.00")
    assert lines[1][0] == "Uncategorized Transfer" and lines[1][2] == D("100.00")


def test_plain_checking_bank_statement_stays_an_asset(tmp_path):
    path = tmp_path / "chk.ofx"
    path.write_text(_bank_ofx_text(
        "CHECKING",
        [("DEBIT", "20260105120000", "-25.00", "P1", "STORE")], 100),
        encoding="utf-8")

    info = ofx_import.inspect_ofx_account(str(path))
    assert info["is_asset"] is True
    assert info["detected_type"] == "Asset"


def _reconciled_card_ledger(tmp_path):
    gl = _fresh(tmp_path / "reconcile.db")
    ok, msg = gl.record_transaction(
        "2026-12-01", "CARD PURCHASE",
        [("Groceries", "100.00", "0"), ("Credit Card", "0", "100.00")])
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-12-05", "CARD PAYMENT",
        [("Credit Card", "40.00", "0"), ("Checking Account", "0", "40.00")])
    assert ok, msg
    for tx in gl.transactions:
        assert gl.mark_reconciled(tx.id, True) is True
    assert gl.cleared_balance_as_of("Credit Card", "2026-12-31") == D("60.00")
    return gl


def test_liability_statement_in_bank_sign_reconciles(tmp_path):
    gl = _reconciled_card_ledger(tmp_path)
    tab = ReconcileTab(gl)
    try:
        index = tab.account_combo.findData("Credit Card")
        assert index >= 0
        tab.account_combo.setCurrentIndex(index)
        tab.start_date_edit.setDate(QDate(2026, 12, 1))
        tab.end_date_edit.setDate(QDate(2026, 12, 31))
        # Exactly as the card statement shows it: negative means "you owe 60".
        tab.ending_balance_edit.setText("-60.00")

        assert "Difference: $0.00" in tab.diff_label.text(), tab.diff_label.text()
        assert tab.finish_btn.isEnabled() is True

        hint = tab.sign_hint_label.text().lower()
        assert "bank sign" in hint, hint
        assert "negative" in hint, hint
    finally:
        tab.deleteLater()


def test_asset_statement_keeps_its_own_sign(tmp_path):
    gl = _fresh(tmp_path / "asset.db")
    ok, msg = gl.record_transaction(
        "2026-12-01", "DEPOSIT",
        [("Checking Account", "100.00", "0"), ("Salary Income", "0", "100.00")])
    assert ok, msg
    for tx in gl.transactions:
        assert gl.mark_reconciled(tx.id, True)
    assert gl.cleared_balance_as_of("Checking Account", "2026-12-31") == D("100.00")

    tab = ReconcileTab(gl)
    try:
        index = tab.account_combo.findData("Checking Account")
        assert index >= 0
        tab.account_combo.setCurrentIndex(index)
        tab.end_date_edit.setDate(QDate(2026, 12, 31))
        tab.ending_balance_edit.setText("100.00")

        assert "Difference: $0.00" in tab.diff_label.text(), tab.diff_label.text()
        assert tab.sign_hint_label.text() == ""
    finally:
        tab.deleteLater()
