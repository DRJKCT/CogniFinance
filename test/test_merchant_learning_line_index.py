"""P3 card t_dg9fqll7: merchant learning must use the category leg, not line 0.

The importers call record_merchant_learning_for_last_transaction with the
default category_line_index=0. That holds for a purchase (expense leg first),
but a liability payment / refund posts the card at line 0 and the category at
line 1, and a deposit posts the bank account at line 0 and the income category
at line 1 -- so the staged merchant draft pointed at the card/bank account and
the learned category became the account name.
"""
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


def _bank_ofx_text(rows, ending_balance, acctid="987654321"):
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
<BANKACCTFROM><BANKID>123<ACCTID>{acctid}<ACCTTYPE>CHECKING</BANKACCTFROM>
<BANKTRANLIST><DTSTART>20260101<DTEND>20260301
{body}
</BANKTRANLIST><LEDGERBAL><BALAMT>{ending_balance}<DTASOF>20260301</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


def _run_thread(path, gl):
    out = {}
    thread = ofx_import.OFXImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, r=r))
    thread.error_signal.connect(lambda m: out.update(err=m))
    thread.run()
    assert "err" not in out, out
    return out


def _draft_line(gl, tx):
    """The ledger line the importer staged a merchant draft against."""
    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT line_id FROM sql_merchant_draft WHERE tx_id = ?", (tx.id,))
        row = cur.fetchone()
    finally:
        conn.close()
    assert row, f"no merchant draft staged for transaction {tx.id}"
    line_id = row[0]
    return next(line for line in tx.lines if line.id == line_id)


def test_liability_payment_learns_the_category_not_the_card_account(tmp_path):
    path = tmp_path / "card.ofx"
    path.write_text(_cc_ofx_text([
        ("PAYMENT", "20260201120000", "100.00", "C2", "PAYMENT"),
    ], -100), encoding="utf-8")
    gl = _fresh(tmp_path / "payment.db")
    card_name = ofx_import.inspect_ofx_account(str(path))["suggested_name"]

    _run_thread(path, gl)

    payment = next(tx for tx in gl.transactions if tx.description == "PAYMENT")
    # The payment debits the card at line 0; the category (clearing transfer)
    # is line 1. The draft must be staged against line 1.
    assert payment.lines[0].account_name == card_name
    draft_line = _draft_line(gl, payment)
    assert draft_line.account_name == "Uncategorized Transfer", (
        f"merchant draft points at the card account: {draft_line.account_name}")

    # Confirming the draft is what writes the learned category; it must learn
    # the category account, never the card account name.
    ok, msg = gl.confirm_merchant_draft(payment.id, draft_line.id, draft_line.account_name)
    assert ok, msg
    conn, cur = gl._connect()
    try:
        categories = [row[0] for row in
                      cur.execute("SELECT category FROM sql_merchant_pattern").fetchall()]
    finally:
        conn.close()
    assert "Uncategorized Transfer" in categories, categories
    assert card_name not in categories, categories


def test_deposit_learns_income_not_the_bank_account(tmp_path):
    path = tmp_path / "bank.ofx"
    path.write_text(_bank_ofx_text([
        ("DEP", "20260201120000", "500.00", "D1", "PAYROLL"),
    ], 500), encoding="utf-8")
    gl = _fresh(tmp_path / "deposit.db")
    account_name = ofx_import.inspect_ofx_account(str(path))["suggested_name"]

    _run_thread(path, gl)

    deposit = next(tx for tx in gl.transactions if tx.description == "PAYROLL")
    # A deposit debits the bank account at line 0 and credits income at line 1.
    assert deposit.lines[0].account_name == account_name
    draft_line = _draft_line(gl, deposit)
    assert draft_line.account_name == "Uncategorized Income", (
        f"merchant draft points at the bank account: {draft_line.account_name}")

    ok, msg = gl.confirm_merchant_draft(deposit.id, draft_line.id, draft_line.account_name)
    assert ok, msg
    conn, cur = gl._connect()
    try:
        categories = [row[0] for row in
                      cur.execute("SELECT category FROM sql_merchant_pattern").fetchall()]
    finally:
        conn.close()
    assert "Uncategorized Income" in categories, categories
    assert account_name not in categories, categories
