"""Slice 1 #1: OFX liability direction, type disambiguation and warning."""
from decimal import Decimal as D

from ofxparse import OfxParser

import ofx_import
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _cc_ofx_text(rows, ending_balance, acctid="123456789"):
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
<CREDITCARDMSGSRSV1><CCSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><CCSTMTRS><CURDEF>CAD
<CCACCTFROM><ACCTID>{acctid}</CCACCTFROM>
<BANKTRANLIST><DTSTART>20260101<DTEND>20260301
{body}
</BANKTRANLIST><LEDGERBAL><BALAMT>{ending_balance}<DTASOF>20260301</LEDGERBAL></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>"""


def _parse(tmp_path, rows, ending_balance=-50):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text(rows, ending_balance), encoding="utf-8")
    gl = _fresh(tmp_path / "cc.db")
    txns, _accounts, _matches = ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)
    return path, gl, txns


def _run_thread(path, gl):
    out = {}
    thread = ofx_import.OFXImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, r=r))
    thread.error_signal.connect(lambda m: out.update(err=m))
    thread.run()
    return out


def test_parser_exposes_lowercase_type_strings(tmp_path):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text([
        ("DEBIT", "20260105120000", "-50.00", "C1", "STORE"),
        ("PAYMENT", "20260201120000", "100.00", "C2", "PAYMENT"),
        ("CREDIT", "20260210120000", "20.00", "C3", "REFUND"),
    ], -50), encoding="utf-8")
    with open(path, "rb") as handle:
        ofx = OfxParser.parse(handle)
    assert [tx.type for tx in ofx.account.statement.transactions] == [
        "debit", "payment", "credit"]


def test_payment_refund_and_purchase_legs(tmp_path):
    path, gl, txns = _parse(tmp_path, [
        ("DEBIT", "20260105120000", "-50.00", "C1", "STORE"),
        ("PAYMENT", "20260201120000", "100.00", "C2", "PAYMENT"),
        ("CREDIT", "20260210120000", "20.00", "C3", "REFUND"),
    ])
    info = ofx_import.inspect_ofx_account(str(path))
    card = info["suggested_name"]
    by_id = {tx["imported_id"]: tx for tx in txns}

    purchase = by_id[f"{card}::C1"]["lines"]
    assert purchase[0][0] == "Uncategorized Expense" and purchase[0][1] == D("50.00")
    assert purchase[1][0] == card and purchase[1][2] == D("50.00")

    payment = by_id[f"{card}::C2"]["lines"]
    assert payment[0][0] == card and payment[0][1] == D("100.00")
    assert payment[1][0] == "Uncategorized Transfer" and payment[1][2] == D("100.00")

    refund = by_id[f"{card}::C3"]["lines"]
    assert refund[0][0] == card and refund[0][1] == D("20.00")
    assert refund[1][0] == "Uncategorized Expense" and refund[1][2] == D("20.00")


def test_directdebit_and_unknown_are_flagged(tmp_path):
    path, _gl, txns = _parse(tmp_path, [
        ("DIRECTDEBIT", "20260105120000", "10.00", "D1", "REVERSAL"),
        ("OTHER", "20260106120000", "5.00", "D2", "MYSTERY"),
    ])
    card = ofx_import.inspect_ofx_account(str(path))["suggested_name"]
    by_id = {tx["imported_id"]: tx for tx in txns}
    assert by_id[f"{card}::D1"]["lines"][1][0] == "Uncategorized Expense"
    assert "DIRECTDEBIT" in by_id[f"{card}::D1"]["review_reason"]
    assert by_id[f"{card}::D2"]["lines"][1][0] == "Uncategorized Transfer"
    assert "OTHER" in by_id[f"{card}::D2"]["review_reason"]


def test_thread_reports_review_and_balance_warning(tmp_path):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text(
        [("DEBIT", "20260105120000", "-50.00", "D1", "STORE")], -40),
        encoding="utf-8")
    gl = _fresh(tmp_path / "cc.db")

    result = _run_thread(path, gl)

    assert result["n"] == 1
    review = result["r"]
    assert review["balance_warnings"], review
    assert review["needs_review"] == []
    assert review["balance_warnings"][0]["account"] in gl.accounts


def test_matching_statement_balance_has_no_warning(tmp_path):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text(
        [("DEBIT", "20260105120000", "-50.00", "D1", "STORE")], -50),
        encoding="utf-8")
    gl = _fresh(tmp_path / "cc.db")

    result = _run_thread(path, gl)

    assert result["n"] == 1
    assert result["r"]["balance_warnings"] == []
