"""Ported from the quarantined test_imports.py (OFX surface only).

The original hardcoded POSIX /tmp. Coverage: foreign statement conversion,
FITID dedupe, the real OFXImportThread body, the ImportManager merge path and
rejected-match repost.
"""
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QWidget

import import_manager
import ofx_import
from ledger import GeneralLedger


def _ok(result, label):
    assert result[0], f"{label}: {result[1]}"


def _fresh(path, base="CAD"):
    gl = GeneralLedger(str(path), "00" * 32)
    _ok(gl.set_base_currency(base), "base")
    return gl


def _ofx_text(curdef, txns, bal_end, acctid="987654321"):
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


def _run_ofx_thread(path, gl):
    out = {}
    thread = ofx_import.OFXImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, r=r))
    thread.error_signal.connect(lambda m: out.update(err=m))
    thread.run()
    return out


def test_ofx_foreign_statement_rates_dedupe_and_merge(tmp_path):
    usd_tx = [
        ("20260105120000", "-45.20", "U1", "COFFEE SHOP"),
        ("20260210120000", "1000.00", "U2", "PAYMENT IN"),
        ("20260215120000", "-100.00", "U3", "GROCER"),
    ]
    path = tmp_path / "usd.ofx"
    path.write_text(_ofx_text("USD", usd_tx, 854.80), encoding="utf-8")

    info = ofx_import.inspect_ofx_account(str(path))
    assert info["currency"] == "USD"

    gl = _fresh(tmp_path / "i1.db")
    with pytest.raises(ValueError) as excinfo:
        ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)
    assert "No USD->CAD rate" in str(excinfo.value)
    assert len(gl.transactions) == 0

    _ok(gl.set_fx_rate("2026-01-01", "USD", "CAD", "1.30"), "r1")
    _ok(gl.set_fx_rate("2026-02-01", "USD", "CAD", "1.40"), "r2")
    txns, _new_accounts, _ = ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)
    acct = info["suggested_name"]
    assert acct in gl.accounts
    assert gl.accounts[acct].currency == "USD" and len(txns) == 3
    assert all(len(line) == 3 for tx in txns for line in tx["lines"])
    by_id = {tx["imported_id"]: tx for tx in txns}
    assert by_id[f"{acct}::U1"]["fx"][acct].rate == D("1.30")
    assert by_id[f"{acct}::U1"]["lines"][1][2] == D("58.76")
    assert by_id[f"{acct}::U2"]["fx"][acct].rate == D("1.40")
    assert by_id[f"{acct}::U2"]["lines"][0][1] == D("1400.00")

    result = _run_ofx_thread(path, gl)
    assert result.get("n") == 3 and "err" not in result, result
    assert gl.accounts[acct].get_native_balance() == D("854.80")
    assert gl.accounts[acct].get_balance() == D("1400.00") - D("58.76") - D("140.00")

    second = _run_ofx_thread(path, gl)
    assert second.get("n") == 0 and len(gl.transactions) == 3

    manager = import_manager.ImportManager(gl, QWidget())
    pending = gl.transactions[0]
    assert any(line.fx for line in pending.lines)
    before_native = gl.accounts[acct].get_native_balance()
    before_base = gl.accounts[acct].get_balance()
    manager._process_confirmed_matches([{
        "pending_id": pending.id,
        "parsed_tx": {"date": pending.date, "description": "bank text"},
        "match_type": "mobile_to_bank",
    }])
    assert gl.accounts[acct].get_native_balance() == before_native
    assert gl.accounts[acct].get_balance() == before_base
    assert any(tx.description == "bank text" and any(line.fx for line in tx.lines)
               for tx in gl.transactions)


def test_rejected_match_repost_keeps_native_amount_and_rate(tmp_path):
    gl = _fresh(tmp_path / "rej.db")
    _ok(gl.set_fx_rate("2026-01-01", "USD", "CAD", "1.30"), "rate")
    _ok(gl.create_account("USD Chk", "Asset", currency="USD"), "account")
    _, fx = gl.convert_to_base("USD Chk", "10", "2026-01-05")
    tx = {
        "date": "2026-01-05", "description": "rej", "imported_id": "R1",
        "lines": [("USD Chk", D("0.00"), D("13.00")), ("Groceries", D("13.00"), D("0.00"))],
        "fx": {"USD Chk": fx},
    }
    manager = import_manager.ImportManager(gl, QWidget())
    assert manager._process_rejected_matches([tx], source="ofx") == 1
    assert gl.accounts["USD Chk"].get_native_balance() == D("-10.00")
