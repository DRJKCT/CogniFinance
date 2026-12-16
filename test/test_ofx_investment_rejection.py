"""P3 card #2: investment OFX statements must be refused before an account exists.

ofxparse exposes an investment statement as ``InvestmentAccount`` (type 3) whose
"transactions" are investment activities with no bank ``date``/``amount``. The
old classifier read type 3 as "not an asset" and created a Liability account,
then parsing blew up on the missing date/amount, leaving a bogus account behind.
"""
import pytest

import ofx_import
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _header():
    return """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>20260301<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>"""


def _investment_ofx_text(acctid="12345678"):
    return _header() + f"""
<INVSTMTMSGSRSV1><INVSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS>
<INVSTMTRS><DTASOF>20260301<CURDEF>CAD
<INVACCTFROM><BROKERID>demo.broker<ACCTID>{acctid}</INVACCTFROM>
<INVTRANLIST><DTSTART>20260101<DTEND>20260301
<BUYMF><INVBUY><INVTRAN><FITID>I1<DTTRADE>20260105<MEMO>buy fund</INVTRAN>
<SECID><UNIQUEID>X1<UNIQUEIDTYPE>CUSIP</SECID>
<UNITS>10<UNITPRICE>5.00<FEES>0<TOTAL>-50.00
<SUBACCTSEC>CASH<SUBACCTFUND>CASH</INVBUY><BUYTYPE>BUY</BUYMF>
</INVTRANLIST><INVPOSLIST></INVPOSLIST><INVBAL></INVBAL></INVSTMTRS></INVSTMTTRNRS></INVSTMTMSGSRSV1></OFX>"""


def _cc_ofx_text(acctid="123456789"):
    return _header() + f"""
<CREDITCARDMSGSRSV1><CCSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><CCSTMTRS><CURDEF>CAD
<CCACCTFROM><ACCTID>{acctid}</CCACCTFROM>
<BANKTRANLIST><DTSTART>20260101<DTEND>20260301
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260105120000<TRNAMT>-50.00<FITID>C1<NAME>STORE</STMTTRN>
</BANKTRANLIST><LEDGERBAL><BALAMT>-50.00<DTASOF>20260301</LEDGERBAL></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>"""


def test_investment_ofx_is_refused_without_creating_an_account(tmp_path):
    path = tmp_path / "brokerage.ofx"
    path.write_text(_investment_ofx_text(), encoding="utf-8")
    gl = _fresh(tmp_path / "invest.db")
    accounts_before = set(gl.accounts)

    with pytest.raises(ValueError) as excinfo:
        ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)

    assert "investment" in str(excinfo.value).lower(), str(excinfo.value)
    assert set(gl.accounts) == accounts_before, "no account may be created for an investment statement"
    assert gl.transactions == []


def test_investment_ofx_reports_itself_as_investment(tmp_path):
    path = tmp_path / "brokerage.ofx"
    path.write_text(_investment_ofx_text(), encoding="utf-8")

    info = ofx_import.inspect_ofx_account(str(path))

    assert info["is_investment"] is True
    assert info["detected_type"] == "Investment"


def test_credit_card_ofx_still_maps_to_liability(tmp_path):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text(), encoding="utf-8")
    gl = _fresh(tmp_path / "card.db")

    info = ofx_import.inspect_ofx_account(str(path))
    assert info["is_investment"] is False
    assert info["is_asset"] is False
    assert info["detected_type"] == "Liability"

    txns, new_accounts, _matches = ofx_import.parse_ofx_to_ledger_transactions(str(path), gl)
    assert info["suggested_name"] in gl.accounts
    assert gl.accounts[info["suggested_name"]].account_type == "Liability"
    assert any(name == info["suggested_name"] for name, _t in new_accounts)
    assert len(txns) == 1
