"""P3 card #1 c5: the OFX import review must explain the clearing account.

A liability payment credits ``Uncategorized Transfer`` (an Asset clearing
account), so that account keeps a negative balance until the user
recategorizes the transfer against the account the money actually came from.
The import review has to say so; this test captures the review text.
"""
from PySide6.QtWidgets import QWidget

import import_manager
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


def _run_thread(path, gl):
    out = {}
    thread = ofx_import.OFXImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, r=r))
    thread.error_signal.connect(lambda m: out.update(err=m))
    thread.run()
    return out


def test_ofx_review_explains_the_clearing_account(tmp_path, monkeypatch):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text([
        ("DEBIT", "20260105120000", "-50.00", "C1", "STORE"),
        ("PAYMENT", "20260201120000", "100.00", "C2", "PAYMENT"),
    ], -50), encoding="utf-8")

    gl = _fresh(tmp_path / "card.db")
    card = ofx_import.inspect_ofx_account(str(path))["suggested_name"]
    result = _run_thread(path, gl)
    assert "err" not in result, result
    assert result["n"] == 2
    # The payment leg really does credit the clearing account.
    payment = next(tx for tx in gl.transactions
                   if tx.imported_id == f"{card}::C2" and not tx.is_voided)
    transfer_lines = [line for line in payment.lines
                      if line.account_name == "Uncategorized Transfer"]
    assert transfer_lines and transfer_lines[0].cr > 0
    assert gl.accounts["Uncategorized Transfer"].get_balance() < 0

    captured = {}
    monkeypatch.setattr(
        import_manager.QMessageBox, "information",
        lambda parent, title, text, *args, **kwargs: captured.update(
            title=title, text=text))

    manager = import_manager.ImportManager(gl, QWidget())
    manager._on_ofx_finished(result["n"], result["r"])

    text = captured["text"]
    lowered = text.lower()
    assert "Uncategorized Transfer" in text, text
    assert "negative" in lowered, text
    assert "recategor" in lowered, text
