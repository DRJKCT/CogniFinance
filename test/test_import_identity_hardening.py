"""P3 card t_c9u9nj8z: import identity hardening.

Three gaps:
  a. The rejected-match re-post fallback id was ``rejected::date::desc::amount``
     with no statement fingerprint, so the same row rejected from two different
     PDF statements collided (the second re-post was refused as a duplicate id).
  b. OFX FITIDs were recorded verbatim, so a second account whose FITIDs
     collide with the first account's silently skipped all of its rows.
  c. Duplicate skips were counted by the PDF thread but never shown to the
     user; OFX duplicate skips were not even counted.
"""
import hashlib
from decimal import Decimal as D

from PySide6.QtWidgets import QWidget

import import_manager
import ofx_import
import pdf_import
from ledger import GeneralLedger

PARSED = {
    "date": "2026-01-05",
    "description": "COFFEE SHOP",
    "amount": D("45.20"),
    "lines": [("Groceries", D("45.20"), D("0.00")),
              ("Checking Account", D("0.00"), D("45.20"))],
    "contra_account": "Checking Account",
}
DIAG = {"skipped_lines": [], "balance_mismatches": [], "unverified_count": 0}


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _install_parser(monkeypatch):
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, gl, **kwargs: ([dict(PARSED)], dict(DIAG)))


def _run_pdf(gl, path):
    out = {}
    thread = pdf_import.PDFImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()
    assert "error" not in out, out
    return out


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


def _run_ofx(gl, path):
    out = {}
    thread = ofx_import.OFXImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()
    assert "error" not in out, out
    return out


def _capture_information(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        import_manager.QMessageBox, "information",
        lambda parent, title, text, *args, **kwargs: captured.update(
            title=title, text=text))
    return captured


def _rejected_rows(gl):
    return [tx for tx in gl.transactions
            if tx.imported_id and tx.imported_id.startswith("rejected::")]


# ---------------------------------------------------------------------------
# (a) rejected-match re-post ids carry the statement fingerprint
# ---------------------------------------------------------------------------

def test_rejected_match_repost_id_includes_the_pdf_file_key(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "rejected_ids.db")
    # An existing unreconciled row with the same date/description/amount makes
    # the parsed statement row a suggested match; the user rejecting it is what
    # reaches _process_rejected_matches.
    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP",
        [("Groceries", "45.20", "0"), ("Checking Account", "0", "45.20")])
    assert ok, msg
    _install_parser(monkeypatch)
    manager = import_manager.ImportManager(gl, QWidget())

    def rejection_tx(path):
        result = _run_pdf(gl, path)
        matches = result["review"]["suggested_matches"]
        assert len(matches) == 1, result["review"]
        parsed = matches[0]["parsed_tx"]
        # The thread must carry the statement file key on the parsed row so the
        # rejected-match fallback can fingerprint its id.
        expected_key = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        assert parsed.get("file_key") == expected_key
        # Model a parsed row that reached the fallback without a stable id.
        fallback = dict(parsed)
        fallback.pop("imported_id", None)
        return fallback, expected_key

    path_a = tmp_path / "statement_a.pdf"
    path_a.write_bytes(b"%PDF-1.4 statement A")
    tx_a, key_a = rejection_tx(path_a)
    assert manager._process_rejected_matches([tx_a], source="pdf") == 1
    posted_a = _rejected_rows(gl)[-1]
    assert posted_a.imported_id == (
        f"rejected::{key_a}::2026-01-05::COFFEE SHOP::45.20")

    path_b = tmp_path / "statement_b.pdf"
    path_b.write_bytes(b"%PDF-1.4 statement B")
    tx_b, key_b = rejection_tx(path_b)
    assert key_b != key_a
    assert manager._process_rejected_matches([tx_b], source="pdf") == 1
    ids = {tx.imported_id for tx in _rejected_rows(gl)}
    # Same date/description/amount from two statements: the file key keeps the
    # ids distinct instead of the second re-post colliding with the first.
    assert ids == {
        f"rejected::{key_a}::2026-01-05::COFFEE SHOP::45.20",
        f"rejected::{key_b}::2026-01-05::COFFEE SHOP::45.20",
    }, ids


# ---------------------------------------------------------------------------
# (b) OFX FITIDs are namespaced per account
# ---------------------------------------------------------------------------

def test_ofx_fitids_are_namespaced_per_account(tmp_path):
    gl = _fresh(tmp_path / "fitid_namespace.db")
    path_a = tmp_path / "account_a.ofx"
    path_a.write_text(_bank_ofx_text(
        [("DEBIT", "20260105120000", "-10.00", "SAME", "STORE A")], -10,
        acctid="111111111"), encoding="utf-8")
    path_b = tmp_path / "account_b.ofx"
    path_b.write_text(_bank_ofx_text(
        [("DEBIT", "20260106120000", "-20.00", "SAME", "STORE B")], -20,
        acctid="222222222"), encoding="utf-8")
    account_a = ofx_import.inspect_ofx_account(str(path_a))["suggested_name"]
    account_b = ofx_import.inspect_ofx_account(str(path_b))["suggested_name"]
    assert account_a != account_b

    first = _run_ofx(gl, path_a)
    assert first["n"] == 1, first
    # Colliding FITID on a different account must not be mistaken for a
    # duplicate of the first account's row.
    second = _run_ofx(gl, path_b)
    assert second["n"] == 1, second

    assert sorted(tx.imported_id for tx in gl.transactions) == [
        f"{account_a}::SAME", f"{account_b}::SAME"]


# ---------------------------------------------------------------------------
# (c) duplicate skips are counted and reported
# ---------------------------------------------------------------------------

def test_pdf_duplicate_skips_are_counted_and_reported(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "pdf_dupes.db")
    path = tmp_path / "statement.pdf"
    path.write_bytes(b"%PDF-1.4 statement")
    _install_parser(monkeypatch)

    first = _run_pdf(gl, path)
    assert first["n"] == 1
    posted = next(tx for tx in gl.transactions if tx.imported_id)
    gl.mark_reconciled(posted.id, True)

    again = _run_pdf(gl, path)
    assert again["n"] == 0
    assert again["review"]["skipped_duplicates"] == 1, again["review"]

    captured = _capture_information(monkeypatch)
    import_manager.ImportManager(gl, QWidget())._on_pdf_finished(0, again["review"])
    text = captured["text"].lower()
    assert "1" in text and "already imported" in text, captured["text"]


def test_ofx_duplicate_fitid_skips_are_counted_and_reported(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "ofx_dupes.db")
    path = tmp_path / "statement.ofx"
    path.write_text(_bank_ofx_text(
        [("DEBIT", "20260105120000", "-10.00", "D1", "STORE")], -10),
        encoding="utf-8")

    first = _run_ofx(gl, path)
    assert first["n"] == 1
    again = _run_ofx(gl, path)
    assert again["n"] == 0
    assert again["review"]["skipped_duplicates"] == 1, again["review"]

    captured = _capture_information(monkeypatch)
    import_manager.ImportManager(gl, QWidget())._on_ofx_finished(0, again["review"])
    text = captured["text"].lower()
    assert "1" in text and "already imported" in text, captured["text"]
