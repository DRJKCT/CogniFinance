"""Slice 1 #2: edit_transaction returns its replacement id; the merge uses it.

P1-1: the corrected replacement row must not carry reverses_tx_id -- only the
offsetting reversal row does. Consumers (home_data.py:235, money_data.py:148,
reconciliation_matcher.py:65) hide any row tagged that way, so a tagged
replacement disappears from Home/Money and the matcher pools.
"""
from datetime import date, datetime

from PySide6.QtWidgets import QWidget

import home_data
import import_manager
import money_data
import ofx_import
from ledger import GeneralLedger
from reconciliation_matcher import _matchable
from ui_helpers import get_signed_display_amount


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _manual(gl, date, description, amount):
    ok, msg = gl.record_transaction(
        date, description,
        [("Checking Account", str(amount), "0"), ("Groceries", "0", str(amount))])
    assert ok, msg
    return next(tx for tx in gl.transactions if tx.description == description)


def test_edit_transaction_returns_the_replacement_id(tmp_path):
    gl = _fresh(tmp_path / "edit.db")
    tx = _manual(gl, "2026-01-01", "manual", 10)

    ok, msg, new_id = gl.edit_transaction(
        tx.id, "2026-01-02", "edited", [(line.id, line.account_name, line.dr, line.cr)
                                        for line in tx.lines])

    assert ok, msg
    assert new_id is not None
    assert any(t.id == new_id and t.description == "edited" for t in gl.transactions)


def test_merge_reconciles_the_replacement_not_an_unrelated_row(tmp_path):
    gl = _fresh(tmp_path / "merge.db")
    first = _manual(gl, "2026-01-01", "manual A", 10)
    pending = _manual(gl, "2026-02-01", "manual B", 20)
    first_id = first.id
    pending_id = pending.id

    manager = import_manager.ImportManager(gl, QWidget())
    manager._process_confirmed_matches([{
        "pending_id": pending_id,
        "parsed_tx": {"date": "2026-02-02", "description": "bank text"},
        "match_type": "mobile_to_bank",
    }])

    replacement = next(tx for tx in gl.transactions
                       if tx.description == "bank text" and not tx.is_voided)
    assert replacement.reconciled is True

    untouched = next(tx for tx in gl.transactions if tx.id == first_id)
    assert untouched.reconciled is False

    original = next(tx for tx in gl.transactions if tx.id == pending_id)
    assert original.is_voided is True


def test_edit_marks_only_the_reversal_row_as_a_reversal(tmp_path):
    gl = _fresh(tmp_path / "reversal_tag.db")
    tx = _manual(gl, "2026-01-01", "manual", 10)

    ok, msg, new_id = gl.edit_transaction(
        tx.id, "2026-01-02", "edited",
        [(line.id, line.account_name, line.dr, line.cr) for line in tx.lines])
    assert ok, msg
    assert new_id is not None

    original = next(t for t in gl.transactions if t.id == tx.id)
    replacement = next(t for t in gl.transactions if t.id == new_id)
    reversal = next(t for t in gl.transactions
                    if (t.description or "").startswith("Reversal (edited):"))

    assert original.is_voided is True
    assert reversal.reverses_tx_id == tx.id and reversal.is_voided is False
    assert replacement.reverses_tx_id is None, (
        "the corrected row must not be tagged as a reversal")

    # The predicates the Home/Money/matcher consumers use must keep the row.
    assert _matchable(replacement) is True

    money = money_data.build_money_data(
        gl, date(2026, 1, 2), get_signed_display_amount, period="all")
    assert new_id in [row.tx_id for day in money.days for row in day.rows]

    home = home_data.build_home_data(
        gl, datetime(2026, 1, 2, 12, 0), get_signed_display_amount)
    descriptions = [row.description for row in home.recent]
    assert "edited" in descriptions
    assert "manual" not in descriptions


# ---------------------------------------------------------------------------
# P1-2: a merged row must record the incoming statement fitid, so re-parsing
# the same statement dedupes against it instead of importing it again.
# ---------------------------------------------------------------------------

def _ofx_text(txns, curdef="CAD", acctid="987654321"):
    body = "".join(
        f"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{d}<TRNAMT>{a}<FITID>{fid}<NAME>{name}</STMTTRN>"
        for d, a, fid, name in txns)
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
</BANKTRANLIST><LEDGERBAL><BALAMT>0.00<DTASOF>20260301</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


def _run_ofx(path, gl):
    result = {}
    thread = ofx_import.OFXImportThread([str(path)], gl)
    thread.finished_signal.connect(lambda n, review: result.update(n=n, review=review))
    thread.error_signal.connect(lambda message: result.update(error=message))
    thread.run()
    return result


def _merge_suggestion(gl, path, pending_id, expected_match_type):
    """Parse the statement, return its single suggested match for pending."""
    _txns, _new_accounts, suggestions = ofx_import.parse_ofx_to_ledger_transactions(
        str(path), gl)
    matches = [m for m in suggestions if m["pending_id"] == pending_id]
    assert len(matches) == 1, suggestions
    assert matches[0]["match_type"] == expected_match_type
    return matches[0]


def test_mobile_merge_records_the_incoming_fitid_and_reparse_adds_nothing(tmp_path):
    gl = _fresh(tmp_path / "mobile_fitid.db")
    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP",
        [("Groceries", "45.20", "0"), ("Checking Account", "0", "45.20")],
        imported_id="android_123")
    assert ok, msg
    pending = next(t for t in gl.transactions if t.imported_id == "android_123")

    path = tmp_path / "statement_mobile.ofx"
    path.write_text(_ofx_text([("20260105120000", "-45.20", "B1", "COFFEE SHOP")]),
                    encoding="utf-8")
    account = ofx_import.inspect_ofx_account(str(path))["suggested_name"]
    match = _merge_suggestion(gl, path, pending.id, "mobile_to_bank")

    manager = import_manager.ImportManager(gl, QWidget())
    manager._process_confirmed_matches([match])
    merged = next(t for t in gl.transactions
                  if t.description == "COFFEE SHOP" and not t.is_voided)
    # FITIDs are namespaced by the account they belong to.
    assert merged.imported_id == f"{account}::B1"

    count_before = len(gl.transactions)
    result = _run_ofx(path, gl)
    assert "error" not in result, result
    assert result["n"] == 0
    assert result["review"]["suggested_matches"] == []
    assert len(gl.transactions) == count_before


def test_bank_merge_records_the_incoming_fitid_and_reparse_adds_nothing(tmp_path):
    gl = _fresh(tmp_path / "bank_fitid.db")
    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP",
        [("Groceries", "45.20", "0"), ("Checking Account", "0", "45.20")],
        imported_id="OLD-PDF-1")
    assert ok, msg
    pending = next(t for t in gl.transactions if t.imported_id == "OLD-PDF-1")

    path = tmp_path / "statement_bank.ofx"
    path.write_text(_ofx_text([("20260105120000", "-45.20", "B2", "COFFEE SHOP")]),
                    encoding="utf-8")
    account = ofx_import.inspect_ofx_account(str(path))["suggested_name"]
    match = _merge_suggestion(gl, path, pending.id, "bank_to_bank")

    manager = import_manager.ImportManager(gl, QWidget())
    manager._process_confirmed_matches([match])
    merged = next(t for t in gl.transactions
                  if t.description == "COFFEE SHOP" and not t.is_voided)
    assert merged.imported_id == f"{account}::B2"

    count_before = len(gl.transactions)
    result = _run_ofx(path, gl)
    assert "error" not in result, result
    assert result["n"] == 0
    assert result["review"]["suggested_matches"] == []
    assert len(gl.transactions) == count_before


# ---------------------------------------------------------------------------
# P1-5: a bank_to_bank merge must not silently ignore a failed void of the
# duplicate row. A reconciled duplicate cannot be voided; the merge has to
# fail loudly instead of leaving two reconciled rows.
# ---------------------------------------------------------------------------

def test_bank_merge_fails_loudly_when_the_duplicate_is_reconciled(tmp_path):
    """The confirmation dict below is exactly what SuggestedMatchesDialog hands
    _process_confirmed_matches: the parsed statement line (fitid B3) matched an
    unreconciled ledger row, while a reconciled ledger row already carries B3."""
    gl = _fresh(tmp_path / "reconciled_duplicate.db")
    lines = [("Groceries", "45.20", "0"), ("Checking Account", "0", "45.20")]
    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP", lines, imported_id="B3")
    assert ok, msg
    duplicate = next(t for t in gl.transactions if t.imported_id == "B3")
    gl.mark_reconciled(duplicate.id, True)

    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP (pending)", lines, imported_id="OTHER-1")
    assert ok, msg
    pending = next(t for t in gl.transactions if t.imported_id == "OTHER-1")
    cleared_before = gl.cleared_balance_as_of("Checking Account", "2026-01-31")

    manager = import_manager.ImportManager(gl, QWidget())
    errors = manager._process_confirmed_matches([{
        "pending_id": pending.id,
        "parsed_tx": {
            "date": "2026-01-05",
            "description": "STMT TEXT",
            "imported_id": "B3",
            "amount": "-45.20",
        },
        "match_type": "bank_to_bank",
    }])

    # The reconciled duplicate is the only reconciled row left: the merge did
    # not create a second one, and the cleared balance did not move.
    reconciled_ids = [t.id for t in gl.transactions if t.reconciled and not t.is_voided]
    assert reconciled_ids == [duplicate.id]
    assert gl.cleared_balance_as_of("Checking Account", "2026-01-31") == cleared_before

    # The pending row was left alone, and the failure is reported loudly.
    still_pending = next(t for t in gl.transactions if t.id == pending.id)
    assert still_pending.reconciled is False
    assert still_pending.description == "COFFEE SHOP (pending)"
    assert errors, "a failed merge must be reported, not swallowed"
    assert any("reconciled" in error.lower() for error in errors), errors


def test_bank_merge_still_voids_an_unreconciled_duplicate(tmp_path):
    """The failure guard must not break the normal bank_to_bank consolidation:
    an unreconciled duplicate is voided first, then the merged row is the only
    reconciled row left carrying the statement fitid."""
    from decimal import Decimal as D

    gl = _fresh(tmp_path / "duplicate_consolidated.db")
    lines = [("Groceries", "45.20", "0"), ("Checking Account", "0", "45.20")]
    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP", lines, imported_id="B4")
    assert ok, msg
    duplicate = next(t for t in gl.transactions if t.imported_id == "B4")

    ok, msg = gl.record_transaction(
        "2026-01-05", "COFFEE SHOP (pending)", lines, imported_id="OTHER-2")
    assert ok, msg
    pending = next(t for t in gl.transactions if t.imported_id == "OTHER-2")

    manager = import_manager.ImportManager(gl, QWidget())
    errors = manager._process_confirmed_matches([{
        "pending_id": pending.id,
        "parsed_tx": {
            "date": "2026-01-05",
            "description": "STMT TEXT",
            "imported_id": "B4",
            "amount": "-45.20",
        },
        "match_type": "bank_to_bank",
    }])

    assert errors == []
    assert next(t for t in gl.transactions if t.id == duplicate.id).is_voided is True
    merged = next(t for t in gl.transactions
                  if t.imported_id == "B4" and not t.is_voided)
    assert merged.id != duplicate.id
    assert merged.reconciled is True
    assert merged.description == "STMT TEXT"
    assert [t.id for t in gl.transactions if t.reconciled and not t.is_voided] == [merged.id]
    assert gl.cleared_balance_as_of("Checking Account", "2026-01-31") == D("-45.20")


# ---------------------------------------------------------------------------
# P1-3: a voided original and its reversal are a closed pair. They must not be
# offered in the reconciliation list, and mark_reconciled must refuse them.
# ---------------------------------------------------------------------------

def test_voided_pair_is_excluded_from_reconciliation_and_not_reconcilable(tmp_path):
    gl = _fresh(tmp_path / "voided_reconcile.db")
    keep = _manual(gl, "2026-01-06", "keep", 30)
    gl.mark_reconciled(keep.id, True)
    voided = _manual(gl, "2026-01-05", "void me", 10)
    ok, msg = gl.void_transaction(voided.id)
    assert ok, msg
    reversal = next(t for t in gl.transactions if t.reverses_tx_id == voided.id)

    listed = gl.get_transactions_for_account(
        "Checking Account", "2026-01-01", "2026-01-31")
    listed_ids = [t.id for t in listed]
    assert voided.id not in listed_ids
    assert reversal.id not in listed_ids
    assert keep.id in listed_ids
    assert all(not t.is_voided and t.reverses_tx_id is None for t in listed)

    cleared_before = gl.cleared_balance_as_of("Checking Account", "2026-01-31")
    assert gl.mark_reconciled(voided.id, True) is False
    assert gl.mark_reconciled(reversal.id, True) is False
    refreshed = next(t for t in gl.transactions if t.id == voided.id)
    assert refreshed.reconciled is False
    assert gl.cleared_balance_as_of("Checking Account", "2026-01-31") == cleared_before
