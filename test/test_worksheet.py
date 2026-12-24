"""Local AI Slice 1: the Qt-free pre-write worksheet.

Covers the design's "Tests and seams" list for ``worksheet.py`` and
``import_rules.py``: prepare never writes, the state matrix and classification
precedence, the date/amount/edit rules, the statement-fingerprint id,
census/coverage, the one writer for new statement rows (accepted rows and
declined Possible matches), cancel between rows, merge_summaries and both
shapes of the review dict.
"""
from __future__ import annotations

import hashlib
import logging
import os
from decimal import Decimal as D

import pytest

import worksheet
from import_rules import (
    attach_statement_ids,
    normalize_amount,
    normalize_statement_date,
    preflight_row,
)
from ledger import GeneralLedger
from worksheet import (
    ALREADY_IMPORTED,
    NEEDS_CHECK,
    POSSIBLE_MATCH,
    READY,
    REJECTED,
    UNVERIFIED,
    FileRecord,
    PostSummary,
    StagedRow,
    WorksheetData,
    apply_amount_edit,
    build_review_dict,
    default_selected_keys,
    merge_summaries,
    post_worksheet_rows,
    postable_keys,
    prepare_worksheet,
    primary_action,
    recompute_statement_total,
    validate_after_edit,
)

DIAG = {"skipped_lines": [], "balance_mismatches": []}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _file(tmp_path, name, content=None):
    path = tmp_path / name
    path.write_bytes(content if content is not None else f"bytes of {name}".encode())
    return str(path)


def _key(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:16]


class _Source:
    """Fake row source keyed by basename; entries are (rows, diagnostics) or an
    Exception. Rows are copied per call so attach_statement_ids never leaks
    between prepares."""

    def __init__(self, entries):
        self.entries = entries
        self.calls = []

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        name = os.path.basename(str(path))
        self.calls.append({
            "path": str(path), "name": name, "ledger": ledger,
            "bank": bank, "statement_type": statement_type,
        })
        entry = self.entries[name]
        if isinstance(entry, Exception):
            raise entry
        rows, diagnostics = entry
        if callable(rows):
            rows = rows()
        return [dict(row) if isinstance(row, dict) else row for row in rows], dict(diagnostics)


def _outflow(description="Shop", amount="20.00", date="2026-01-05",
             category="Groceries", contra="Checking Account", **extra):
    value = abs(D(str(amount)))
    tx = {
        "date": date,
        "description": description,
        "amount": -value,
        "lines": [(category, value, D("0.00")), (contra, D("0.00"), value)],
        "contra_account": contra,
        "direction": "outflow",
    }
    tx.update(extra)
    return tx


def _inflow(description="Payroll", amount="100.00", date="2026-01-05",
            contra="Checking Account", income="Uncategorized Income", **extra):
    value = abs(D(str(amount)))
    tx = {
        "date": date,
        "description": description,
        "amount": value,
        "lines": [(contra, value, D("0.00")), (income, D("0.00"), value)],
        "contra_account": contra,
        "direction": "inflow",
    }
    tx.update(extra)
    return tx


def _pre_post(gl, date, description, amount, imported_id=None, reconcile=False,
              category="Groceries", contra="Checking Account"):
    value = abs(D(str(amount)))
    ok, message = gl.record_transaction(
        date, description,
        [(category, value, "0"), (contra, "0", value)],
        imported_id=imported_id)
    assert ok, message
    tx = gl.transactions[-1]
    if reconcile:
        gl.mark_reconciled(tx.id, True)
    return tx


def _by_key(data):
    return {row.row_key: row for row in data.rows}


def _state(row):
    return row.state


# ---------------------------------------------------------------------------
# prepare never writes
# ---------------------------------------------------------------------------

def test_prepare_never_writes_the_ledger(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "nowrite.db")
    path = _file(tmp_path, "statement.pdf", b"clean statement")
    source = _Source({"statement.pdf": (
        [_outflow("Shop", "20.00", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"},
    )})
    calls = []

    def forbidden(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("prepare_worksheet must not write the ledger")

    monkeypatch.setattr(gl, "record_transaction", forbidden)
    monkeypatch.setattr(gl, "record_statement_balance", forbidden)

    data = prepare_worksheet([path], gl, source)

    assert calls == [], "prepare called a ledger writer"
    assert gl.transactions == []
    assert data.rows[0].state == READY
    assert isinstance(data.prepare_ms, int) and data.prepare_ms >= 0
    assert data.run_id


# ---------------------------------------------------------------------------
# state matrix and classification precedence
# ---------------------------------------------------------------------------

def test_state_matrix_and_classification(tmp_path):
    gl = _fresh(tmp_path / "matrix.db")
    path = _file(tmp_path, "mix.pdf", b"mix statement")
    file_key = _key(path)

    # Reconciled row whose statement id the bad-date-free row re-imports as
    # Already imported.
    _pre_post(gl, "2026-01-05", "Already row", "7.00",
              imported_id=f"{file_key}::2026-01-05::Already row::-7.00::0",
              reconcile=True)
    # Unreconciled row the matcher offers to merge.
    existing = _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20")

    rows = [
        _outflow("Ready row", "5.00", date="2026-01-06", balance_check="ok"),
        _outflow("Unverified row", "6.00", date="2026-01-07"),
        _outflow("Check row", "7.00", date="2026-01-08",
                 balance_check="mismatch", balance_check_detail="off by 5.00"),
        _outflow("Missing account row", "8.00", date="2026-01-09",
                 contra="Not An Account"),
        _outflow("Bad date row", "9.00", date="05/01/2026"),
        _outflow("Already row", "7.00", date="2026-01-05", balance_check="ok"),
        _outflow("Coffee Shop", "45.20", date="2026-01-05", balance_check="ok"),
    ]
    source = _Source({"mix.pdf": (
        rows,
        {
            "rows_on_document": 7,
            "oracle": "balance_chain",
            "skipped_lines": [{"line": "page footer", "reason": "no date at the start"}],
            "balance_mismatches": [
                {"date": "2026-01-08", "description": "Check row", "detail": "off by 5.00"}],
        },
    )})
    before = len(gl.transactions)

    data = prepare_worksheet([path], gl, source)

    assert len(gl.transactions) == before, "prepare wrote to the ledger"
    assert [row.row_key for row in data.rows] == [
        "0:0", "0:1", "0:2", "0:3", "0:4", "0:5", "0:6"]
    assert [_state(row) for row in data.rows] == [
        READY, UNVERIFIED, NEEDS_CHECK, REJECTED, REJECTED,
        ALREADY_IMPORTED, POSSIBLE_MATCH,
    ]
    by_key = _by_key(data)
    assert by_key["0:3"].reasons == ("Missing account: Not An Account",)
    assert by_key["0:4"].reasons == ("Date could not be read: '05/01/2026'",)
    assert by_key["0:0"].reasons == () and by_key["0:1"].reasons == ()
    assert by_key["0:2"].reasons == ()

    # Every row carries its id and the file key; Already imported and Possible
    # match keep the id computed at prepare.
    for row in data.rows:
        assert row.imported_id
        assert row.tx["imported_id"] == row.imported_id
        assert row.tx["file_key"] == file_key
        assert row.parsed_tx is row.tx
    assert by_key["0:5"].imported_id == (
        f"{file_key}::2026-01-05::Already row::-7.00::0")
    assert by_key["0:6"].imported_id == (
        f"{file_key}::2026-01-05::Coffee Shop::-45.20::0")

    # The matcher entry rides on the Possible match row with all six keys.
    match = by_key["0:6"].match
    assert set(match) == {
        "parsed_tx", "pending_id", "tier", "date_diff_days",
        "merchant_similarity", "match_type",
    }
    assert match["parsed_tx"] is by_key["0:6"].parsed_tx
    assert match["pending_id"] == existing.id
    assert match["tier"] == "green"
    assert match["match_type"] == "bank_to_bank"

    record = data.files[0]
    assert record.file_index == 0
    assert record.file_name == "mix.pdf"
    assert record.sha256 == hashlib.sha256(b"mix statement").hexdigest()
    assert record.error is None
    assert record.rows_parsed == 7
    assert record.rows_on_document == 7
    assert record.lines_skipped == 1
    assert record.shortfall == 0
    assert record.oracle == "balance_chain"

    # Diagnostics are copied from the parser with the file name attached.
    assert data.skipped_lines == [
        {"file": "mix.pdf", "line": "page footer", "reason": "no date at the start"}]
    assert data.balance_mismatches == [
        {"file": "mix.pdf", "date": "2026-01-08", "description": "Check row",
         "detail": "off by 5.00"}]
    assert source.calls[0]["bank"] is None
    assert source.calls[0]["statement_type"] == "auto"


def test_imported_id_check_overrides_a_row_rule_failure(tmp_path):
    gl = _fresh(tmp_path / "precedence.db")
    path = _file(tmp_path, "bad.pdf", b"bad date statement")
    file_key = _key(path)
    # The statement id of the unreadable-date row: '?' plus the raw date text.
    statement_id = f"{file_key}::?05/01/2026::Bad date::-12.00::0"
    _pre_post(gl, "2026-01-05", "Bad date", "12.00",
              imported_id=statement_id, reconcile=True)
    source = _Source({"bad.pdf": (
        [_outflow("Bad date", "12.00", date="05/01/2026")],
        {"rows_on_document": 1, "oracle": "balance_chain"},
    )})

    data = prepare_worksheet([path], gl, source)

    row = data.rows[0]
    assert row.state == ALREADY_IMPORTED
    assert row.reasons == ()
    assert row.imported_id == statement_id


def test_matcher_precedes_the_imported_id_check(tmp_path):
    gl = _fresh(tmp_path / "match_first.db")
    path = _file(tmp_path, "match.pdf", b"match statement")
    file_key = _key(path)
    statement_id = f"{file_key}::2026-01-05::Coffee Shop::-45.20::0"
    # The same row is already in the ledger unreconciled: the matcher claims it
    # before the id check, so it is a Possible match (not Already imported).
    _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20",
              imported_id=statement_id, reconcile=False)
    source = _Source({"match.pdf": (
        [_outflow("Coffee Shop", "45.20", date="2026-01-05", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"},
    )})

    data = prepare_worksheet([path], gl, source)

    row = data.rows[0]
    assert row.state == POSSIBLE_MATCH
    assert row.match["parsed_tx"]["imported_id"] == statement_id
    assert row.imported_id == statement_id


# ---------------------------------------------------------------------------
# cancel during prepare
# ---------------------------------------------------------------------------

def test_cancel_stops_before_the_next_file(tmp_path):
    gl = _fresh(tmp_path / "cancel_file.db")
    files = [
        _file(tmp_path, "one.pdf", b"one statement"),
        _file(tmp_path, "two.pdf", b"two statement"),
    ]
    source = _Source({
        "one.pdf": ([_outflow("One", "1.00")], {}),
        "two.pdf": ([_outflow("Two", "2.00")], {}),
    })
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 1

    data = prepare_worksheet(files, gl, source, cancel=cancel)

    assert data.cancelled is True
    assert [record.file_name for record in data.files] == ["one.pdf"]
    assert [row.tx["description"] for row in data.rows] == ["One"]
    assert [call["name"] for call in source.calls] == ["one.pdf"]
    assert calls["n"] == 2, "cancel() must be checked once before each file"
    assert gl.transactions == []


def test_cancel_before_the_first_file_returns_empty_data(tmp_path):
    gl = _fresh(tmp_path / "cancel_first.db")
    path = _file(tmp_path, "one.pdf", b"one statement")
    source = _Source({"one.pdf": ([_outflow("One", "1.00")], {})})

    data = prepare_worksheet([path], gl, source, cancel=lambda: True)

    assert data.cancelled is True
    assert data.files == []
    assert data.rows == []
    assert source.calls == []


# ---------------------------------------------------------------------------
# census and oracle
# ---------------------------------------------------------------------------

def test_census_shortfall_and_under_count(tmp_path):
    gl = _fresh(tmp_path / "census.db")
    short = _file(tmp_path, "short.pdf", b"short statement")
    under = _file(tmp_path, "under.pdf", b"under statement")
    source = _Source({
        "short.pdf": (
            [_outflow("A", "1.00", date="2026-01-02"), _outflow("B", "2.00", date="2026-01-03")],
            {"rows_on_document": 5, "oracle": "balance_chain"}),
        "under.pdf": (
            [_outflow("C", "3.00", date="2026-01-04"), _outflow("D", "4.00", date="2026-01-05")],
            {"rows_on_document": 1, "oracle": "balance_chain"}),
    })

    data = prepare_worksheet([short, under], gl, source)

    short_record, under_record = data.files
    assert (short_record.rows_parsed, short_record.rows_on_document,
            short_record.shortfall) == (2, 5, 3)
    # An oracle under-count is not a shortfall; the dialog renders it without a
    # gate, so the file record keeps shortfall 0.
    assert (under_record.rows_parsed, under_record.rows_on_document,
            under_record.shortfall) == (2, 1, 0)


def test_missing_count_and_missing_oracle_load_unchanged(tmp_path):
    gl = _fresh(tmp_path / "nocount.db")
    no_count = _file(tmp_path, "nocount.pdf", b"no count statement")
    no_oracle = _file(tmp_path, "nooracle.pdf", b"no oracle statement")
    source = _Source({
        # No rows_on_document / oracle keys at all, as existing fixtures provide.
        "nocount.pdf": ([_outflow("A", "1.00", balance_check="ok")], dict(DIAG)),
        # A Tangerine bank file whose opening balance was not found: it still
        # has a count, but no oracle, so its rows are Unverified.
        "nooracle.pdf": (
            [_outflow("B", "2.00", date="2026-01-06", balance_check="ok")],
            {"rows_on_document": 1}),
    })

    data = prepare_worksheet([no_count, no_oracle], gl, source)

    first, second = data.files
    assert first.rows_on_document is None
    assert first.shortfall is None
    assert first.oracle == "none"
    assert second.rows_on_document == 1
    assert second.shortfall == 0
    assert second.oracle == "none"
    # Even balance_check == "ok" is not Ready without a balance_chain oracle.
    assert [row.state for row in data.rows] == [UNVERIFIED, UNVERIFIED]


# ---------------------------------------------------------------------------
# preflight
# ---------------------------------------------------------------------------

def test_preflight_rejects_missing_account_including_a_case_variant(tmp_path):
    gl = _fresh(tmp_path / "missing.db")
    path = _file(tmp_path, "missing.pdf", b"missing accounts")
    source = _Source({"missing.pdf": ([
        _outflow("Not an account", "8.00", contra="Not An Account"),
        # resolve_account_name would resolve 'groceries'; the ledger's exact
        # membership test refuses the case variant, and so does preflight.
        _outflow("Case variant", "9.00", date="2026-01-06", category="groceries"),
    ], {"rows_on_document": 2, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)

    first, second = data.rows
    assert first.state == REJECTED
    assert first.reasons == ("Missing account: Not An Account",)
    assert second.state == REJECTED
    assert second.reasons == ("Missing account: groceries",)


def test_preflight_rejects_no_fx_rate(tmp_path):
    gl = _fresh(tmp_path / "fx.db")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    path = _file(tmp_path, "fx.pdf", b"foreign statement")
    source = _Source({"fx.pdf": ([
        _outflow("US store", "10.00", date="2025-06-01", contra="US Bank"),
    ], {"rows_on_document": 1, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)

    row = data.rows[0]
    assert row.state == REJECTED
    assert len(row.reasons) == 1
    assert "No USD->CAD rate" in row.reasons[0]
    assert row.imported_id  # a Cannot post row still has its statement id


def test_preflight_rejects_a_locked_period(tmp_path):
    gl = _fresh(tmp_path / "locked.db")
    ok, message = gl.lock_period("Groceries", "2026-01-31")
    assert ok, message
    path = _file(tmp_path, "locked.pdf", b"locked statement")
    source = _Source({"locked.pdf": ([
        _outflow("Locked row", "10.00", date="2026-01-05"),
        _outflow("Open row", "11.00", date="2026-02-05"),
    ], {"rows_on_document": 2, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)

    locked_row, open_row = data.rows
    assert locked_row.state == REJECTED
    expected = gl.period_lock_violation(
        "2026-01-05", ["Groceries", "Checking Account"])
    assert locked_row.reasons == (expected,)
    assert open_row.state == UNVERIFIED


def test_preflight_malformed_rows(tmp_path):
    gl = _fresh(tmp_path / "shape.db")
    path = _file(tmp_path, "shape.pdf", b"shape statement")
    not_a_dict = ["not", "a", "row"]
    bad_lines = {
        "date": "2026-01-05", "description": "Bad shape", "amount": D("5.00"),
        "lines": "not a list", "contra_account": "Checking Account",
    }
    source = _Source({"shape.pdf": (
        [bad_lines, not_a_dict],
        {"rows_on_document": 2, "oracle": "balance_chain"},
    )})

    data = prepare_worksheet([path], gl, source)

    bad_row, plain_row = data.rows
    assert bad_row.state == REJECTED
    assert bad_row.reasons == ("Row could not be read.",)
    assert plain_row.state == REJECTED
    assert plain_row.reasons == ("Row could not be read.",)
    # Both still carry a statement id.
    assert bad_row.imported_id.startswith(f"{_key(path)}::")
    assert plain_row.imported_id

    # preflight_row itself returns the shape reason before touching the ledger.
    assert preflight_row({"lines": "nope"}, gl, "2026-01-05") == (
        None, ("Row could not be read.",))
    assert preflight_row("not a dict", gl, "2026-01-05") == (
        None, ("Row could not be read.",))


def test_bad_date_foreign_currency_row_on_a_locked_account_reports_only_date(tmp_path):
    gl = _fresh(tmp_path / "bad_date_fx.db")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    ok, message = gl.lock_period("US Bank", "2026-01-31")
    assert ok, message
    path = _file(tmp_path, "bad_date_fx.pdf", b"bad date foreign")
    row = {
        "date": "05/01/2026", "description": "Foreign locked", "amount": D("10.00"),
        "lines": [("Groceries", D("10.00"), D("0.00")),
                  ("US Bank", D("0.00"), D("10.00"))],
        "contra_account": "US Bank", "statement_currency": "CAD",
    }
    source = _Source({"bad_date_fx.pdf": (
        [row], {"rows_on_document": 1, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)

    rejected = data.rows[0]
    assert rejected.state == REJECTED
    assert rejected.reasons == ("Date could not be read: '05/01/2026'",)


# ---------------------------------------------------------------------------
# identity and dates
# ---------------------------------------------------------------------------

def test_dates_and_ids(tmp_path):
    gl = _fresh(tmp_path / "dates.db")
    path = _file(tmp_path, "dates.pdf", b"dates statement")
    file_key = _key(path)
    rows = [
        _outflow("Odd row", "12.00", date="05/01/2026"),
        _outflow("Spaced row", "13.00", date=" 05/01/2026 "),
        _outflow("No date row", "14.00", date=None),
        _outflow("Empty date row", "15.00", date=""),
        _outflow("Good row", "16.00", date="2026-01-05"),
    ]
    source = _Source({"dates.pdf": (
        rows, {"rows_on_document": 5, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)

    ids = [row.imported_id for row in data.rows]
    assert ids[0] == f"{file_key}::?05/01/2026::Odd row::-12.00::0"
    # The stripped raw date text is part of the id.
    assert ids[1] == f"{file_key}::?05/01/2026::Spaced row::-13.00::0"
    assert ids[2] == f"{file_key}::?::No date row::-14.00::0"
    assert ids[3] == f"{file_key}::?::Empty date row::-15.00::0"
    assert ids[4] == f"{file_key}::2026-01-05::Good row::-16.00::0"
    assert [row.state for row in data.rows] == [
        REJECTED, REJECTED, REJECTED, REJECTED, UNVERIFIED]
    assert data.rows[0].reasons == ("Date could not be read: '05/01/2026'",)
    assert data.rows[1].reasons == ("Date could not be read: ' 05/01/2026 '",)
    assert data.rows[2].reasons == ("Date could not be read: None",)
    assert data.rows[3].reasons == ("Date could not be read: ''",)


def test_float_and_decimal_amounts_produce_the_same_id(tmp_path):
    gl = _fresh(tmp_path / "float_id.db")
    path = _file(tmp_path, "float.pdf", b"float amount statement")
    file_key = _key(path)
    expected = f"{file_key}::2026-01-05::COFFEE::45.20::0"

    def float_row():
        return [{
            "date": "2026-01-05", "description": "COFFEE", "amount": 45.2,
            "lines": [("Groceries", 45.2, 0.0), ("Checking Account", 0.0, 45.2)],
            "contra_account": "Checking Account",
        }]

    source = _Source({"float.pdf": (
        float_row, {"rows_on_document": 1, "oracle": "balance_chain"})})
    float_data = prepare_worksheet([path], gl, source)
    assert float_data.rows[0].imported_id == expected
    # The parser's float is normalised to Decimal before validation/id/counting.
    assert float_data.rows[0].tx["amount"] == D("45.20")
    assert isinstance(float_data.rows[0].tx["amount"], D)

    decimal_source = _Source({"float.pdf": (
        [_inflow("COFFEE", "45.20", date="2026-01-05")],
        {"rows_on_document": 1, "oracle": "balance_chain"})})
    decimal_data = prepare_worksheet([path], gl, decimal_source)
    assert decimal_data.rows[0].imported_id == expected
    assert decimal_data.rows[0].imported_id == float_data.rows[0].imported_id


def test_attach_statement_ids_is_public_and_sets_file_key_on_every_row(tmp_path):
    rows = [
        {"date": "05/01/2026", "description": "Odd", "amount": "12.5"},
        {"date": None, "description": None, "amount": None},
        {"date": "2026-01-05", "description": "Good", "amount": 3},
    ]
    counts = {}
    attach_statement_ids(rows, "abc123", counts)

    assert [row["imported_id"] for row in rows] == [
        "abc123::?05/01/2026::Odd::12.50::0",
        "abc123::?::::::0",
        "abc123::2026-01-05::Good::3.00::0",
    ]
    assert all(row["file_key"] == "abc123" for row in rows)
    # Missing/garbage fields never raise and never fall back to today's date.
    assert "2026-" not in rows[1]["imported_id"].replace("?::", "")


def test_normalize_amount_rules():
    assert normalize_amount(45.2) == D("45.20")
    assert normalize_amount(45) == D("45")
    assert normalize_amount(D("45.20")) == D("45.20")
    assert normalize_amount("45.20") == D("45.20")
    assert normalize_amount(" -45.20 ") == D("-45.20")
    for bad in (None, True, False, "", "abc", "NaN", "Infinity", float("nan"),
                float("inf"), float("-inf"), object()):
        assert normalize_amount(bad) is None, bad


def test_normalize_statement_date_is_the_shared_normaliser():
    assert normalize_statement_date("2026-01-05") == "2026-01-05"
    assert normalize_statement_date("05/01/2026") is None
    assert normalize_statement_date(None) is None


# ---------------------------------------------------------------------------
# edit rules
# ---------------------------------------------------------------------------

def test_validate_after_edit_oracle_matrix(tmp_path):
    gl = _fresh(tmp_path / "validate.db")
    chain = FileRecord(0, "chain.pdf", "sha", None, 0, 0, 0, 0, "balance_chain")
    none = FileRecord(0, "none.pdf", "sha", None, 0, 0, 0, 0, "none")

    def valid(flag=None):
        tx = _outflow("Shop", "20.00", date="2026-01-05")
        if flag is not None:
            tx["balance_check"] = flag
        return tx

    assert validate_after_edit(valid("ok"), gl, chain) == (READY, ())
    assert validate_after_edit(valid("mismatch"), gl, chain) == (NEEDS_CHECK, ())
    assert validate_after_edit(valid("unverified"), gl, chain) == (UNVERIFIED, ())
    assert validate_after_edit(valid(None), gl, chain) == (UNVERIFIED, ())
    # A mismatch stays Needs a check even without an oracle (mismatch x none).
    assert validate_after_edit(valid("ok"), gl, none) == (UNVERIFIED, ())
    assert validate_after_edit(valid("mismatch"), gl, none) == (NEEDS_CHECK, ())
    assert validate_after_edit(valid("ok"), gl, None) == (UNVERIFIED, ())
    # Row rules run first and win over the coverage states.
    missing = _outflow("Missing", "20.00", date="2026-01-05",
                       contra="Not An Account", balance_check="ok")
    assert validate_after_edit(missing, gl, chain) == (
        REJECTED, ("Missing account: Not An Account",))
    bad_date = _outflow("Bad date", "20.00", date="05/01/2026",
                        balance_check="mismatch")
    assert validate_after_edit(bad_date, gl, chain) == (
        REJECTED, ("Date could not be read: '05/01/2026'",))


def test_apply_amount_edit_rebuilds_the_simple_two_line_row(tmp_path):
    tx = {
        "date": "2026-01-05", "description": "Shop", "amount": D("-20.00"),
        "balance_check": "ok", "direction": "outflow",
        "imported_id": "abc::id", "file_key": "abc",
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
    }
    original = dict(tx)
    edited = apply_amount_edit(tx, D("25.00"))

    assert edited is not tx
    assert edited["amount"] == D("-25.00")
    assert edited["lines"] == [
        ("Groceries", D("25.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("25.00")),
    ]
    assert "balance_check" not in edited
    assert edited["imported_id"] == "abc::id"
    assert edited["file_key"] == "abc"
    # The source dict is untouched.
    assert tx == original and tx["balance_check"] == "ok"


def test_apply_amount_edit_keeps_an_inflow_positive():
    tx = _inflow("Payroll", "100.00", date="2026-01-05",
                 balance_check="ok")
    edited = apply_amount_edit(tx, D("50.00"))

    assert edited["amount"] == D("50.00")
    assert edited["direction"] == "inflow"
    assert edited["lines"] == [
        ("Checking Account", D("50.00"), D("0.00")),
        ("Uncategorized Income", D("0.00"), D("50.00")),
    ]
    assert "balance_check" not in edited


def test_apply_amount_edit_uses_direction_when_the_parsed_amount_is_unreadable():
    base = {
        "date": "2026-01-05", "description": "Mystery", "amount": "abc",
        "balance_check": "unverified",
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
        "contra_account": "Checking Account",
    }
    outflow = apply_amount_edit(dict(base, direction="outflow"), D("30.00"))
    assert outflow["amount"] == D("-30.00")
    assert outflow["lines"] == [
        ("Groceries", D("30.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("30.00")),
    ]

    inflow = apply_amount_edit(dict(base, direction="inflow"), D("30.00"))
    assert inflow["amount"] == D("30.00")
    assert inflow["lines"] == [
        ("Groceries", D("30.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("30.00")),
    ]

    # Missing direction defaults to an outflow.
    defaulted = apply_amount_edit(dict(base), D("30.00"))
    assert defaulted["amount"] == D("-30.00")


def test_an_amount_edit_makes_the_row_unverified_but_postable(tmp_path):
    gl = _fresh(tmp_path / "amount_edit.db")
    chain = FileRecord(0, "chain.pdf", "sha", None, 0, 0, 0, 0, "balance_chain")
    tx = _outflow("Shop", "20.00", date="2026-01-05", balance_check="ok")
    assert validate_after_edit(tx, gl, chain) == (READY, ())

    edited = apply_amount_edit(tx, D("25.00"))
    assert validate_after_edit(edited, gl, chain) == (UNVERIFIED, ())

    mismatch = _outflow("Shop", "20.00", date="2026-01-05",
                        balance_check="mismatch")
    assert validate_after_edit(mismatch, gl, chain) == (NEEDS_CHECK, ())
    assert validate_after_edit(
        apply_amount_edit(mismatch, D("25.00")), gl, chain) == (UNVERIFIED, ())

    # A date edit keeps balance_check, so the row stays Ready in a chain file.
    date_edited = _outflow("Shop", "20.00", date="05/01/2026",
                           balance_check="ok")
    date_edited["date"] = "2026-01-05"
    assert validate_after_edit(date_edited, gl, chain) == (READY, ())


def test_amount_and_description_rules(tmp_path):
    gl = _fresh(tmp_path / "amount_rules.db")
    path = _file(tmp_path, "amounts.pdf", b"amount rules")
    base = {
        "date": "2026-01-05", "description": "Bad amount", "amount": None,
        "lines": [("Groceries", D("1.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("1.00"))],
        "contra_account": "Checking Account",
    }
    rows = [
        dict(base, amount=float("nan")),
        dict(base, amount=float("inf")),
        dict(base, amount=True),
        dict(base, amount="abc"),
        dict(base, amount=None),
        dict(base, amount=0),
        dict(base, amount=D("5.00"), description=""),
        dict(base, amount=D("5.00"), description="   "),
        dict(base, amount=D("5.00"), description=None),
        # Stopping at the first failing stage: only the date reason is given.
        dict(base, date="05/01/2026", amount="abc", description=""),
    ]
    source = _Source({"amounts.pdf": (
        rows, {"rows_on_document": len(rows), "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)

    assert [row.state for row in data.rows] == [REJECTED] * len(rows)
    assert data.rows[0].reasons == ("Amount could not be read: nan",)
    assert data.rows[1].reasons == ("Amount could not be read: inf",)
    assert data.rows[2].reasons == ("Amount could not be read: True",)
    assert data.rows[3].reasons == ("Amount could not be read: 'abc'",)
    assert data.rows[4].reasons == ("Amount could not be read: None",)
    assert data.rows[5].reasons == ("Amount must not be zero.",)
    assert data.rows[6].reasons == ("Description is empty.",)
    assert data.rows[7].reasons == ("Description is empty.",)
    assert data.rows[8].reasons == ("Description is empty.",)
    assert data.rows[9].reasons == ("Date could not be read: '05/01/2026'",)


# ---------------------------------------------------------------------------
# posting: the one writer for new statement rows
# ---------------------------------------------------------------------------

def test_default_selected_postable_and_primary_action(tmp_path):
    gl = _fresh(tmp_path / "selection.db")
    path = _file(tmp_path, "select.pdf", b"select statement")
    _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20")
    rows = [
        _outflow("Ready row", "5.00", date="2026-01-06", balance_check="ok"),
        _outflow("Unverified row", "6.00", date="2026-01-07"),
        _outflow("Check row", "7.00", date="2026-01-08", balance_check="mismatch"),
        _outflow("Missing row", "8.00", date="2026-01-09", contra="Not An Account"),
        _outflow("Coffee Shop", "45.20", date="2026-01-05", balance_check="ok"),
    ]
    source = _Source({"select.pdf": (
        rows, {"rows_on_document": 5, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)
    keys = [row.row_key for row in data.rows]
    assert keys == ["0:0", "0:1", "0:2", "0:3", "0:4"]

    assert default_selected_keys(data) == ["0:0", "0:1"]
    assert postable_keys(data) == ["0:0", "0:1", "0:2"]
    selected = default_selected_keys(data)

    assert primary_action(data, selected) == ("post", ["0:0", "0:1"])
    assert primary_action(data, ["0:2"]) == ("post", ["0:2"])
    # The returned keys follow the data rows order, and non-postable keys are
    # ignored.
    assert primary_action(data, ["0:2", "0:0", "0:3", "0:4", "bogus"]) == (
        "post", ["0:0", "0:2"])
    # Nothing postable checked, but a Possible match exists -> Review.
    assert primary_action(data, []) == ("review", [])
    assert primary_action(data, ["0:3", "0:4"]) == ("review", [])

    # Dropping a row removes it from both key sets.
    data.rows[0].dropped = True
    assert default_selected_keys(data) == ["0:1"]
    assert postable_keys(data) == ["0:1", "0:2"]
    assert primary_action(data, ["0:0", "0:1"]) == ("post", ["0:1"])

    # Without a Possible match and nothing checked -> Done.
    data.rows[4].state = ALREADY_IMPORTED
    assert primary_action(data, []) == ("done", [])
    # Zero rows -> no action.
    empty = WorksheetData("run", [], [], [], [], 0)
    assert primary_action(empty, []) == (None, [])
    assert default_selected_keys(empty) == []
    assert postable_keys(empty) == []


def test_post_worksheet_rows_posts_only_accepted_and_eligible_rows(tmp_path):
    gl = _fresh(tmp_path / "posting.db")
    path = _file(tmp_path, "posting.pdf", b"posting statement")
    existing = _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20")
    rows = [
        _outflow("Ready row", "5.00", date="2026-01-06",
                 balance_check="ok", statement_balance=D("5.00")),
        _outflow("Unverified row", "6.00", date="2026-01-07"),
        _outflow("Check row", "7.00", date="2026-01-08", balance_check="mismatch"),
        _outflow("Missing row", "8.00", date="2026-01-09", contra="Not An Account"),
        _outflow("Dropped row", "4.00", date="2026-01-10", balance_check="ok"),
        _outflow("Coffee Shop", "45.20", date="2026-01-05", balance_check="ok",
                 statement_balance=D("45.20")),
    ]
    source = _Source({"posting.pdf": (
        rows, {"rows_on_document": 6, "oracle": "balance_chain"})})

    data = prepare_worksheet([path], gl, source)
    by_key = _by_key(data)
    by_key["0:4"].dropped = True
    all_keys = [row.row_key for row in data.rows]

    # Every key is offered, including non-postable, dropped and Possible match
    # rows; only the eligible accepted states may post.
    post = post_worksheet_rows(data, all_keys, gl)
    new_descriptions = {tx.description for tx in gl.transactions if tx.id != existing.id}
    assert post.accepted == 6
    assert post.imported == 3
    assert post.refused == []
    assert post.rejected_match_posts == 0
    assert post.cancelled is False
    assert post.run_id == data.run_id
    assert new_descriptions == {"Ready row", "Unverified row", "Check row"}
    assert len(gl.transactions) == 1 + 3

    # The normal row's statement balance was recorded under the file name.
    balances = {item["source"]: item for item in gl.get_statement_balances("Checking Account")}
    assert "posting.pdf" in balances
    assert balances["posting.pdf"]["date"] == "2026-01-06"

    # A Possible match row posts only on the declined-match path, through the
    # same writer, and is counted separately.
    declined = post_worksheet_rows(
        data, ["0:5"], gl, allow_possible_match=True)
    assert declined.accepted == 1
    assert declined.imported == 1
    assert declined.rejected_match_posts == 1
    assert declined.refused == []
    assert len(gl.transactions) == 5
    coffee = [tx for tx in gl.transactions if tx.description == "Coffee Shop"]
    assert len(coffee) == 2  # the pending row plus the declined-match post
    declined_row = next(tx for tx in coffee if tx.id != existing.id)
    assert declined_row.imported_id == by_key["0:5"].imported_id
    declined_balances = [
        item for item in gl.get_statement_balances("Checking Account")
        if item["source"] == "rejected_match"
    ]
    assert len(declined_balances) == 1
    assert declined_balances[0]["date"] == "2026-01-05"


def test_post_rebuilds_lines_from_the_current_tx(tmp_path):
    gl = _fresh(tmp_path / "edited_post.db")
    path = _file(tmp_path, "edit.pdf", b"edit statement")
    source = _Source({"edit.pdf": (
        [_outflow("Shop", "20.00", date="2026-01-05", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    row = data.rows[0]

    edited = apply_amount_edit(row.tx, D("25.00"))
    edited["date"] = "2026-01-06"
    row.tx = edited
    row.state, row.reasons = validate_after_edit(edited, gl, data.files[0])
    row.edited = True
    assert row.state == UNVERIFIED
    assert row.imported_id == f"{_key(path)}::2026-01-05::Shop::-20.00::0"

    post = post_worksheet_rows(data, [row.row_key], gl)

    assert post.imported == 1
    record = gl.transactions[-1]
    assert record.date == "2026-01-06"
    assert record.description == "Shop"
    assert record.imported_id == row.imported_id
    assert [(line.account_name, line.dr, line.cr) for line in record.lines] == [
        ("Groceries", D("25.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("25.00")),
    ]


def test_bad_date_row_edited_and_posted_reimports_as_already_imported(tmp_path):
    """CUJ 4: fix the bad date, post, reconcile, re-import the same PDF."""
    gl = _fresh(tmp_path / "cuj4.db")
    path = _file(tmp_path, "cuj4.pdf", b"cuj4 statement")
    file_key = _key(path)
    rows = [
        _outflow("Bad date row", "9.00", date="05/01/2026", balance_check="ok"),
        _outflow("Good row", "5.00", date="2026-01-06", balance_check="ok"),
    ]
    entry = (rows, {"rows_on_document": 2, "oracle": "balance_chain"})
    source = _Source({"cuj4.pdf": entry})
    data = prepare_worksheet([path], gl, source)
    bad, good = data.rows
    assert bad.state == REJECTED
    assert good.state == READY
    original_bad_id = bad.imported_id
    original_bad_parsed_date = bad.parsed_tx["date"]
    assert original_bad_id == f"{file_key}::?05/01/2026::Bad date row::-9.00::0"

    edited = dict(bad.tx)
    edited["date"] = "2026-01-05"
    state, reasons = validate_after_edit(edited, gl, data.files[0])
    assert (state, reasons) == (READY, ())
    bad.tx = edited
    bad.state = state
    bad.reasons = reasons
    bad.edited = True

    # The id and the parsed row are never recomputed on an edit.
    assert bad.imported_id == original_bad_id
    assert bad.parsed_tx["date"] == original_bad_parsed_date
    assert bad.edited is True

    post = post_worksheet_rows(data, [bad.row_key, good.row_key], gl)
    assert post.accepted == 2 and post.imported == 2 and post.refused == []

    posted_bad = next(tx for tx in gl.transactions
                      if tx.imported_id == original_bad_id)
    assert posted_bad.date == "2026-01-05"
    assert posted_bad.imported_id == original_bad_id

    # Once the rows are reviewed (reconciled), the matcher steps aside and the
    # id check recognises them, including the row whose raw date is unreadable.
    for record in gl.transactions:
        gl.mark_reconciled(record.id, True)
    again = prepare_worksheet([path], gl, _Source({"cuj4.pdf": entry}))
    assert [row.state for row in again.rows] == [ALREADY_IMPORTED, ALREADY_IMPORTED]
    assert again.rows[0].imported_id == original_bad_id
    assert again.rows[0].reasons == ()
    assert again.rows[1].imported_id == good.imported_id
    assert len(gl.transactions) == 2


def test_refusal_continues_with_the_other_rows(tmp_path):
    gl = _fresh(tmp_path / "refusal.db")
    path = _file(tmp_path, "refusal.pdf", b"refusal statement")
    unbalanced = _outflow("Out of balance", "20.00", date="2026-01-05",
                          balance_check="ok")
    unbalanced["lines"] = [
        ("Groceries", D("20.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("15.00")),
    ]
    source = _Source({"refusal.pdf": (
        [unbalanced, _outflow("Fine row", "5.00", date="2026-01-06", balance_check="ok")],
        {"rows_on_document": 2, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    keys = [row.row_key for row in data.rows]

    post = post_worksheet_rows(data, keys, gl)

    assert post.accepted == 2
    assert post.imported == 1
    assert post.cancelled is False
    assert len(post.refused) == 1
    refusal = post.refused[0]
    assert set(refusal) == {"file", "row_key", "date", "description", "reason"}
    assert refusal["file"] == "refusal.pdf"
    assert refusal["row_key"] == "0:0"
    assert refusal["date"] == "2026-01-05"
    assert refusal["description"] == "Out of balance"
    assert "out of balance" in refusal["reason"]
    assert [tx.description for tx in gl.transactions] == ["Fine row"]


def test_unexpected_row_exception_is_refused_and_other_rows_continue(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "explode.db")
    path = _file(tmp_path, "explode.pdf", b"explode statement")
    source = _Source({"explode.pdf": (
        [_outflow("Explodes", "5.00", date="2026-01-05", balance_check="ok"),
         _outflow("Fine row", "6.00", date="2026-01-06", balance_check="ok")],
        {"rows_on_document": 2, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    original = gl.record_transaction

    def flaky(date, description, lines, **kwargs):
        if description == "Explodes":
            raise RuntimeError("boom")
        return original(date, description, lines, **kwargs)

    monkeypatch.setattr(gl, "record_transaction", flaky)
    post = post_worksheet_rows(data, [row.row_key for row in data.rows], gl)

    assert post.accepted == 2
    assert post.imported == 1
    assert post.refused == [{
        "file": "explode.pdf", "row_key": "0:0", "date": "2026-01-05",
        "description": "Explodes", "reason": "boom",
    }]
    assert [tx.description for tx in gl.transactions] == ["Fine row"]


def test_cancel_between_rows_keeps_already_posted_rows(tmp_path):
    gl = _fresh(tmp_path / "cancel_post.db")
    path = _file(tmp_path, "cancel.pdf", b"cancel statement")
    rows = [
        _outflow(f"Row {n}", f"{n}.00", date=f"2026-01-0{n}", balance_check="ok")
        for n in (1, 2, 3)
    ]
    source = _Source({"cancel.pdf": (
        rows, {"rows_on_document": 3, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    keys = [row.row_key for row in data.rows]

    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 1

    post = post_worksheet_rows(data, keys, gl, cancel=cancel)

    assert post.accepted == 3
    assert post.imported == 1
    assert post.cancelled is True
    assert [tx.description for tx in gl.transactions] == ["Row 1"]
    assert calls["n"] == 2


def test_cancel_before_the_first_row_posts_nothing(tmp_path):
    gl = _fresh(tmp_path / "cancel_before.db")
    path = _file(tmp_path, "cancel.pdf", b"cancel statement")
    source = _Source({"cancel.pdf": (
        [_outflow("Row 1", "1.00", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)

    post = post_worksheet_rows(
        data, [row.row_key for row in data.rows], gl, cancel=lambda: True)

    assert post.accepted == 1
    assert post.imported == 0
    assert post.cancelled is True
    assert post.refused == []
    assert gl.transactions == []


def test_statement_balance_without_a_contra_account_warns_and_still_posts(tmp_path, caplog):
    gl = _fresh(tmp_path / "balance_warn.db")
    path = _file(tmp_path, "balance.pdf", b"balance statement")
    row = _outflow("Balance only", "3.00", date="2026-01-05",
                   balance_check="ok", statement_balance=D("-3.00"))
    del row["contra_account"]
    source = _Source({"balance.pdf": (
        [row], {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)

    with caplog.at_level(logging.WARNING, logger="worksheet"):
        post = post_worksheet_rows(data, [data.rows[0].row_key], gl)

    assert post.imported == 1
    assert "has a statement balance but no contra account" in caplog.text
    assert gl.get_statement_balances("Checking Account") == []


# ---------------------------------------------------------------------------
# merge_summaries and the review dict
# ---------------------------------------------------------------------------

def test_merge_summaries_sums_accepted_and_counts_declined_posts():
    base = PostSummary(
        run_id="run-1", accepted=2, imported=2,
        refused=[{"file": "a.pdf", "row_key": "0:0", "date": "2026-01-05",
                  "description": "base", "reason": "base refused"}],
        rejected_match_posts=0, cancelled=False, post_ms=3)
    declined = PostSummary(
        run_id="run-1", accepted=3, imported=1,
        refused=[{"file": "a.pdf", "row_key": "0:7", "date": "2026-01-06",
                  "description": "declined", "reason": "declined refused"}],
        rejected_match_posts=1, cancelled=True, post_ms=4)

    merged = merge_summaries(base, declined)

    assert merged.run_id == "run-1"
    assert merged.accepted == 5          # total intended: 2 worksheet + 3 declined
    assert merged.imported == 3          # actually written: 2 + 1
    assert merged.rejected_match_posts == 1  # the declined-match portion of posted
    assert merged.refused == base.refused + declined.refused
    assert merged.cancelled is True      # ORed
    assert merged.post_ms == 7           # summed

    # Declined-only run: accepted is the declined total, not 0 from the base.
    empty = PostSummary("run-2", 0, 0, [], 0, False, 2)
    only_declined = PostSummary("run-2", 3, 2, [], 2, False, 5)
    summed = merge_summaries(empty, only_declined)
    assert summed.accepted == 3
    assert summed.imported == 2
    assert summed.rejected_match_posts == 2
    assert summed.cancelled is False
    assert summed.post_ms == 7


def _review_scenario(tmp_path):
    gl = _fresh(tmp_path / "review.db")
    good = _file(tmp_path, "good.pdf", b"good statement")
    bad = _file(tmp_path, "bad.pdf", b"bad statement")
    file_key = _key(good)
    _pre_post(gl, "2026-01-05", "Already row", "7.00",
              imported_id=f"{file_key}::2026-01-05::Already row::-7.00::0",
              reconcile=True)
    _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20")
    rows = [
        _outflow("Unverified row", "6.00", date="2026-01-07"),
        _outflow("Ready row", "5.00", date="2026-01-06", balance_check="ok"),
        _outflow("Kept bad row", "8.00", date="2026-01-09", contra="Not An Account"),
        _outflow("Dropped bad row", "9.00", date="2026-01-10", contra="Nope"),
        _outflow("Already row", "7.00", date="2026-01-05", balance_check="ok"),
        _outflow("Coffee Shop", "45.20", date="2026-01-05", balance_check="ok"),
        _outflow("Refused row", "10.00", date="2026-01-11"),
    ]
    source = _Source({
        "good.pdf": (rows, {
            "rows_on_document": 7,
            "oracle": "balance_chain",
            "skipped_lines": [{"line": "skipped!", "reason": "why"}],
            "balance_mismatches": [],
        }),
        "bad.pdf": RuntimeError("statement parser exploded"),
    })
    data = prepare_worksheet([good, bad], gl, source)
    by_key = _by_key(data)
    by_key["0:3"].dropped = True
    return gl, data


def test_build_review_dict_split_and_legacy(tmp_path, monkeypatch):
    gl, data = _review_scenario(tmp_path)
    original = gl.record_transaction

    def refuse_refused_row(date, description, lines, **kwargs):
        if description == "Refused row":
            return False, "ledger said no"
        return original(date, description, lines, **kwargs)

    monkeypatch.setattr(gl, "record_transaction", refuse_refused_row)
    selected = default_selected_keys(data)
    assert selected == ["0:0", "0:1", "0:6"]
    post = post_worksheet_rows(data, selected, gl)

    assert post.accepted == 3
    assert post.imported == 2
    assert post.refused == [{
        "file": "good.pdf", "row_key": "0:6", "date": "2026-01-11",
        "description": "Refused row", "reason": "ledger said no",
    }]
    assert post.cancelled is False

    by_key = _by_key(data)
    split = build_review_dict(data, post)
    legacy = build_review_dict(data, post, legacy=True)

    expected_not_posted = [
        {"file": "good.pdf", "date": "2026-01-09",
         "description": "Kept bad row", "reason": "Missing account: Not An Account"},
        {"file": "bad.pdf", "date": "", "description": "file could not be read",
         "reason": "statement parser exploded"},
    ]

    # --- split shape -----------------------------------------------------
    assert set(split) == {
        "skipped_lines", "balance_mismatches", "unverified_count",
        "suggested_matches", "skipped_duplicates", "accepted", "cancelled",
        "error", "rejected_by_ledger", "not_posted",
    }
    assert split["skipped_lines"] == [
        {"file": "good.pdf", "line": "skipped!", "reason": "why"}]
    assert split["balance_mismatches"] == []
    # State-based: both Unverified rows count, even the refused one.
    assert split["unverified_count"] == 2
    assert split["skipped_duplicates"] == 1
    assert split["accepted"] == 3
    assert split["cancelled"] is False
    assert split["error"] == "statement parser exploded"
    assert split["rejected_by_ledger"] == post.refused
    assert split["not_posted"] == expected_not_posted
    # Dropped and Already imported rows are not in not_posted.
    assert all("Dropped bad row" not in entry["description"]
               for entry in split["not_posted"])
    assert all("Already row" not in entry["description"]
               for entry in split["not_posted"])

    # Exactly one suggestion, with the six matcher keys and no "file" key.
    assert len(split["suggested_matches"]) == 1
    match = split["suggested_matches"][0]
    assert match is by_key["0:5"].match
    assert set(match) == {
        "parsed_tx", "pending_id", "tier", "date_diff_days",
        "merchant_similarity", "match_type",
    }
    assert "file" not in match
    assert match["parsed_tx"]["imported_id"] == (
        f"{_key(str(tmp_path / 'good.pdf'))}::2026-01-05::Coffee Shop::-45.20::0")

    # --- legacy shape ----------------------------------------------------
    assert "not_posted" not in legacy
    assert legacy["rejected_by_ledger"] == post.refused + expected_not_posted
    assert [entry["reason"] for entry in legacy["rejected_by_ledger"]] == [
        "ledger said no", "Missing account: Not An Account",
        "statement parser exploded",
    ]
    assert legacy["skipped_lines"] == split["skipped_lines"]
    assert legacy["balance_mismatches"] == split["balance_mismatches"]
    assert legacy["unverified_count"] == 2
    assert legacy["skipped_duplicates"] == 1
    assert legacy["accepted"] == 3
    assert legacy["cancelled"] is False
    assert legacy["error"] == "statement parser exploded"

    legacy_match = legacy["suggested_matches"][0]
    assert legacy_match["file"] == "good.pdf"
    assert set(legacy_match) == {
        "parsed_tx", "pending_id", "tier", "date_diff_days",
        "merchant_similarity", "match_type", "file",
    }
    # Adding "file" for the legacy shape never mutates the staged match.
    assert "file" not in by_key["0:5"].match
    assert legacy_match is not by_key["0:5"].match


def test_build_review_dict_uses_post_cancelled_and_no_error(tmp_path):
    gl = _fresh(tmp_path / "review_cancel.db")
    path = _file(tmp_path, "one.pdf", b"one statement")
    source = _Source({"one.pdf": (
        [_outflow("One", "5.00", date="2026-01-05")],
        {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    post = post_worksheet_rows(data, [data.rows[0].row_key], gl,
                               cancel=lambda: True)

    split = build_review_dict(data, post)
    legacy = build_review_dict(data, post, legacy=True)

    assert split["cancelled"] is True and legacy["cancelled"] is True
    assert split["error"] is None and legacy["error"] is None
    assert split["not_posted"] == [] and legacy["rejected_by_ledger"] == []
    assert split["accepted"] == 1 and split["unverified_count"] == 1


# ===========================================================================
# Local AI Slice 2b-1: statement_total (prepare, recompute, post guard) and
# the base-currency guard through the worksheet
# ===========================================================================

TOTAL_121 = (
    "Statement total does not match the rows read: printed 121.00, "
    "rows sum to 120.00."
)
TOTAL_UNCHECKABLE = (
    "Statement total could not be checked: a row could not be read."
)
GUARD_EUR_CAD = (
    "This statement is in EUR, but the ledger's base currency is CAD. "
    "Posting would label the amounts with the wrong currency."
)
GUARD_CAD_USD = (
    "This statement is in CAD, but the ledger's base currency is USD. "
    "Posting would label the amounts with the wrong currency."
)


def _charge(description="COFFEE SHOP", amount="20.00", date="2025-11-05",
            **extra):
    """A credit-card charge row: positive amount, outflow, contra Credit Card.

    This is the shape ``raw_rows_to_import_lines`` produces for a credit-card
    statement: a positive printed charge becomes a positive amount and posts
    as an outflow.  A positive amount is what a printed purchase total sums.
    """
    value = abs(D(str(amount)))
    tx = {
        "date": date,
        "description": description,
        "amount": value,
        "lines": [("Uncategorized Expense", value, D("0.00")),
                  ("Credit Card", D("0.00"), value)],
        "contra_account": "Credit Card",
        "direction": "outflow",
    }
    tx.update(extra)
    return tx


def _three_charges(amounts=("20.00", "30.00", "70.00")):
    descriptions = ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS")
    dates = ("2025-11-05", "2025-11-08", "2025-11-12")
    return [
        _charge(description, amount, date=date)
        for description, amount, date in zip(descriptions, amounts, dates)
    ]


def _total_diag(declared="120.00", rows_on_document=3, **extra):
    diag = {
        "skipped_lines": [],
        "balance_mismatches": [],
        "oracle": "statement_total",
        "declared_total": D(str(declared)),
        "rows_on_document": rows_on_document,
    }
    diag.update(extra)
    return diag


class _NamedSource(_Source):
    """A scripted source carrying a producer name, like the real row sources."""

    producer_name = "deterministic"


class _ProducerSource(_Source):
    producer_name = "deterministic"


class _UnnamedSource(_Source):
    pass


# --- prepare: FileRecord fields and the stated-total override -------------

def test_prepare_statement_total_matched_stores_fields_and_keeps_unverified(tmp_path):
    gl = _fresh(tmp_path / "total_matched.db")
    path = _file(tmp_path, "card.pdf", b"card matched total")
    source = _Source({"card.pdf": (
        _three_charges(),
        _total_diag("120.00", producer="template:generic_credit_card_columns"),
    )})

    data = prepare_worksheet([path], gl, source)

    record = data.files[0]
    assert record.oracle == "statement_total"
    assert record.declared_total == D("120.00")
    assert record.rows_total == D("120.00")
    assert record.statement_total_ok is True
    assert record.producer == "template:generic_credit_card_columns"
    assert record.failure_code is None
    # A matching whole-file total is a sum check, never per-row proof.
    assert [row.state for row in data.rows] == [UNVERIFIED, UNVERIFIED, UNVERIFIED]
    assert all(row.reasons == () for row in data.rows)
    assert all(row.total_rejected is False for row in data.rows)
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]
    assert postable_keys(data) == ["0:0", "0:1", "0:2"]


def test_prepare_statement_total_mismatch_makes_every_postable_row_cannot_post(
        tmp_path):
    gl = _fresh(tmp_path / "total_mismatch.db")
    path = _file(tmp_path, "card.pdf", b"card mismatch total")
    source = _Source({"card.pdf": (
        _three_charges(), _total_diag("121.00"))})

    data = prepare_worksheet([path], gl, source)

    record = data.files[0]
    assert record.oracle == "statement_total"
    assert record.declared_total == D("121.00")
    assert record.rows_total == D("120.00")
    assert record.statement_total_ok is False
    for row in data.rows:
        assert row.state == REJECTED
        assert row.reasons == (TOTAL_121,)
        assert row.total_rejected is True
    assert postable_keys(data) == []
    assert default_selected_keys(data) == []


def test_prepare_statement_total_mismatch_leaves_own_rule_failures_alone(tmp_path):
    gl = _fresh(tmp_path / "total_own_rule.db")
    path = _file(tmp_path, "card.pdf", b"card own-rule + total")
    rows = _three_charges() + [
        _charge("BAD DATE ROW", "10.00", date="05/01/2026")]
    source = _Source({"card.pdf": (
        rows, _total_diag("121.00", rows_on_document=4))})

    data = prepare_worksheet([path], gl, source)

    record = data.files[0]
    # All non-dropped rows have Decimal amounts, so the sum is 130.00.
    assert record.rows_total == D("130.00")
    assert record.statement_total_ok is False
    reason = (
        "Statement total does not match the rows read: printed 121.00, "
        "rows sum to 130.00."
    )
    for row in data.rows[:3]:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    bad = data.rows[3]
    assert bad.state == REJECTED
    assert bad.reasons == ("Date could not be read: '05/01/2026'",)
    assert bad.total_rejected is False


def test_prepare_statement_total_never_ready_even_with_balance_check_ok(tmp_path):
    gl = _fresh(tmp_path / "total_never_ready.db")
    path = _file(tmp_path, "card.pdf", b"card balance flags under total")
    rows = [
        _charge("CLEAN", "20.00", date="2025-11-05", balance_check="ok"),
        _charge("MISMATCH", "30.00", date="2025-11-06",
                balance_check="mismatch", balance_check_detail="off by 5.00"),
        _charge("PLAIN", "70.00", date="2025-11-07", balance_check="unverified"),
    ]
    source = _Source({"card.pdf": (rows, _total_diag("120.00"))})

    data = prepare_worksheet([path], gl, source)

    # A matching sum never creates Ready: only a balance_chain row with
    # balance_check == "ok" is Ready.  A row that also carries a balance
    # mismatch stays Needs a check.
    states = [row.state for row in data.rows]
    assert states == [UNVERIFIED, NEEDS_CHECK, UNVERIFIED]
    assert all(row.total_rejected is False for row in data.rows)
    assert data.files[0].statement_total_ok is True


def test_prepare_statement_total_with_an_unreadable_amount_is_uncheckable(tmp_path):
    gl = _fresh(tmp_path / "total_incomplete.db")
    path = _file(tmp_path, "card.pdf", b"card unreadable amount")
    rows = [
        _charge("GOOD ROW", "20.00", date="2025-11-05"),
        _charge("BAD AMOUNT", "10.00", date="2025-11-06"),
    ]
    rows[1]["amount"] = "not-a-number"
    source = _Source({"card.pdf": (
        rows, _total_diag("30.00", rows_on_document=2))})

    data = prepare_worksheet([path], gl, source)

    record = data.files[0]
    # rows_total is the sum of the readable non-dropped amounts, and the file
    # is not complete, so the total could not be checked.
    assert record.rows_total == D("20.00")
    assert record.statement_total_ok is False
    good, bad = data.rows
    assert good.state == REJECTED
    assert good.reasons == (TOTAL_UNCHECKABLE,)
    assert good.total_rejected is True
    assert bad.state == REJECTED
    assert bad.reasons == ("Amount could not be read: 'not-a-number'",)
    assert bad.total_rejected is False


def test_prepare_declared_total_without_statement_total_oracle_falls_back(tmp_path):
    gl = _fresh(tmp_path / "total_fallback.db")
    # oracle == "statement_total" with no (or an unreadable) declared total
    # falls back to "none": no whole-file check is performed or claimed.
    for declared in (None, "not-a-number", ""):
        path = _file(tmp_path, f"card_{declared}.pdf", f"bytes {declared}".encode())
        diagnostics = {
            "skipped_lines": [], "balance_mismatches": [],
            "oracle": "statement_total", "declared_total": declared,
        }
        source = _Source({os.path.basename(path): (
            _three_charges(), diagnostics)})
        data = prepare_worksheet([path], gl, source)
        record = data.files[0]
        assert record.oracle == "none", declared
        assert record.declared_total is None
        assert record.rows_total is None
        assert record.statement_total_ok is None
        assert [row.state for row in data.rows] == [UNVERIFIED] * 3
        assert all(row.total_rejected is False for row in data.rows)


def test_prepare_unknown_oracle_falls_back_to_none(tmp_path):
    gl = _fresh(tmp_path / "oracle_unknown.db")
    path = _file(tmp_path, "weird.pdf", b"unknown oracle")
    source = _Source({"weird.pdf": (
        [_outflow("Shop", "20.00", balance_check="ok")],
        {"oracle": "magic", "rows_on_document": 1})})
    data = prepare_worksheet([path], gl, source)
    record = data.files[0]
    assert record.oracle == "none"
    assert record.statement_total_ok is None
    assert [row.state for row in data.rows] == [UNVERIFIED]


def test_prepare_producer_comes_from_diagnostics_then_producer_name(tmp_path):
    gl = _fresh(tmp_path / "producer.db")
    # diagnostics producer wins.
    from_diag = _file(tmp_path, "from_diag.pdf", b"from diag")
    source = _ProducerSource({"from_diag.pdf": (
        [_outflow("A", "1.00")],
        {"rows_on_document": 1, "oracle": "none",
         "producer": "template:generic_bank_columns"})})
    data = prepare_worksheet([from_diag], gl, source)
    assert data.files[0].producer == "template:generic_bank_columns"

    # Otherwise the row source's producer_name is the fallback.
    from_source = _file(tmp_path, "from_source.pdf", b"from source")
    source = _NamedSource({"from_source.pdf": (
        [_outflow("B", "2.00")], {"rows_on_document": 1, "oracle": "none"})})
    data = prepare_worksheet([from_source], gl, source)
    assert data.files[0].producer == "deterministic"

    # A scripted source with neither leaves producer None.
    from_none = _file(tmp_path, "from_none.pdf", b"from none")
    source = _UnnamedSource({"from_none.pdf": (
        [_outflow("C", "3.00")], {"rows_on_document": 1, "oracle": "none"})})
    data = prepare_worksheet([from_none], gl, source)
    assert data.files[0].producer is None


def test_prepare_total_does_not_override_already_imported_or_possible_match(tmp_path):
    gl = _fresh(tmp_path / "total_untouchable.db")
    path = _file(tmp_path, "mix.pdf", b"mix total")
    file_key = _key(path)
    _pre_post(
        gl, "2025-11-05", "Already row", "7.00",
        imported_id=f"{file_key}::2025-11-05::Already row::7.00::0",
        reconcile=True)
    _pre_post(gl, "2025-11-05", "Coffee Shop", "45.20")
    rows = [
        _charge("Normal row", "20.00", date="2025-11-06"),
        _charge("Bad date row", "10.00", date="05/01/2026"),
        _charge("Already row", "7.00", date="2025-11-05"),
        _charge("Coffee Shop", "45.20", date="2025-11-05"),
    ]
    source = _Source({"mix.pdf": (rows, _total_diag("99.00", rows_on_document=4))})

    data = prepare_worksheet([path], gl, source)

    normal, bad_date, already, possible = data.rows
    reason = (
        "Statement total does not match the rows read: printed 99.00, "
        "rows sum to 82.20."
    )
    assert data.files[0].rows_total == D("82.20")
    assert data.files[0].statement_total_ok is False
    assert (normal.state, normal.reasons, normal.total_rejected) == (
        REJECTED, (reason,), True)
    assert (bad_date.state, bad_date.reasons, bad_date.total_rejected) == (
        REJECTED, ("Date could not be read: '05/01/2026'",), False)
    assert (already.state, already.reasons, already.total_rejected) == (
        ALREADY_IMPORTED, (), False)
    assert (possible.state, possible.reasons, possible.total_rejected) == (
        POSSIBLE_MATCH, (), False)


# --- recompute_statement_total --------------------------------------------

def test_recompute_matched_to_mismatch_flips_every_postable_row(tmp_path):
    gl = _fresh(tmp_path / "recompute_flip.db")
    path = _file(tmp_path, "card.pdf", b"flip")
    source = _Source({"card.pdf": (_three_charges(), _total_diag("120.00"))})
    data = prepare_worksheet([path], gl, source)
    assert data.files[0].statement_total_ok is True
    assert recompute_statement_total(data, 0) is True

    # Edit one row so the sum no longer matches.  Every postable row of the
    # file becomes Cannot post, not only the edited one.
    row = data.rows[0]
    row.tx = apply_amount_edit(row.tx, D("30.00"))
    state, reasons = validate_after_edit(row.tx, gl, data.files[0])
    assert (state, reasons) == (UNVERIFIED, ())
    row.state, row.reasons = state, reasons
    row.total_rejected = False

    assert recompute_statement_total(data, 0) is False
    reason = (
        "Statement total does not match the rows read: printed 120.00, "
        "rows sum to 130.00."
    )
    for staged in data.rows:
        assert staged.state == REJECTED
        assert staged.reasons == (reason,)
        assert staged.total_rejected is True
    record = data.files[0]
    assert record.rows_total == D("130.00")
    assert record.statement_total_ok is False
    assert postable_keys(data) == []
    assert default_selected_keys(data) == []


def test_recompute_mismatch_to_matched_restores_every_total_rejected_row(tmp_path):
    gl = _fresh(tmp_path / "recompute_restore.db")
    path = _file(tmp_path, "card.pdf", b"restore")
    source = _Source({"card.pdf": (_three_charges(), _total_diag("121.00"))})
    data = prepare_worksheet([path], gl, source)
    assert [row.state for row in data.rows] == [REJECTED] * 3
    assert all(row.total_rejected for row in data.rows)

    # Fix the mis-read row so the sum equals the printed total.
    row = data.rows[0]
    row.tx = apply_amount_edit(row.tx, D("21.00"))
    state, reasons = validate_after_edit(row.tx, gl, data.files[0])
    assert (state, reasons) == (UNVERIFIED, ())
    row.state, row.reasons = state, reasons
    row.total_rejected = False

    assert recompute_statement_total(data, 0) is True
    for staged in data.rows:
        assert staged.state == UNVERIFIED
        assert staged.reasons == ()
        assert staged.total_rejected is False
    record = data.files[0]
    assert record.rows_total == D("121.00")
    assert record.statement_total_ok is True
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]


def test_recompute_drop_to_match_then_un_drop_to_mismatch(tmp_path):
    gl = _fresh(tmp_path / "recompute_drop.db")
    path = _file(tmp_path, "card.pdf", b"drop")
    rows = _three_charges(("20.00", "30.00", "50.00")) + [
        _charge("EXTRA ROW", "10.00", date="2025-11-13")]
    source = _Source({"card.pdf": (rows, _total_diag("100.00", rows_on_document=4))})
    data = prepare_worksheet([path], gl, source)
    assert [row.state for row in data.rows] == [REJECTED] * 4
    assert data.files[0].rows_total == D("110.00")

    # Drop the row that does not belong: the remaining sum equals the total.
    extra = data.rows[3]
    extra.dropped = True
    assert recompute_statement_total(data, 0) is True
    assert data.files[0].rows_total == D("100.00")
    assert data.files[0].statement_total_ok is True
    # The dropped total_rejected row becomes Unverified (still dropped,
    # unchecked) and the remaining rows become Unverified too.
    assert extra.state == UNVERIFIED
    assert extra.dropped is True
    assert extra.total_rejected is False
    assert extra.reasons == ()
    for row in data.rows[:3]:
        assert row.state == UNVERIFIED
        assert row.total_rejected is False
        assert row.reasons == ()
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]

    # Tick the dropped row back on: the sum no longer matches, so every
    # postable row of the file becomes Cannot post again.
    extra.dropped = False
    assert recompute_statement_total(data, 0) is False
    reason = (
        "Statement total does not match the rows read: printed 100.00, "
        "rows sum to 110.00."
    )
    for row in data.rows:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    assert data.files[0].rows_total == D("110.00")
    assert data.files[0].statement_total_ok is False
    assert default_selected_keys(data) == []


def test_recompute_leaves_own_rule_failures_and_untouchables_alone(tmp_path):
    gl = _fresh(tmp_path / "recompute_untouched.db")
    path = _file(tmp_path, "mix.pdf", b"mix")
    file_key = _key(path)
    _pre_post(
        gl, "2025-11-05", "Already row", "7.00",
        imported_id=f"{file_key}::2025-11-05::Already row::7.00::0",
        reconcile=True)
    _pre_post(gl, "2025-11-05", "Coffee Shop", "45.20")
    rows = [
        _charge("Normal row", "20.00", date="2025-11-06"),
        _charge("Bad date row", "10.00", date="05/01/2026"),
        _charge("Already row", "7.00", date="2025-11-05"),
        _charge("Coffee Shop", "45.20", date="2025-11-05"),
    ]
    source = _Source({"mix.pdf": (rows, _total_diag("99.00", rows_on_document=4))})
    data = prepare_worksheet([path], gl, source)
    normal, bad_date, already, possible = data.rows
    reason = (
        "Statement total does not match the rows read: printed 99.00, "
        "rows sum to 82.20."
    )

    assert recompute_statement_total(data, 0) is False
    assert (bad_date.state, bad_date.reasons, bad_date.total_rejected) == (
        REJECTED, ("Date could not be read: '05/01/2026'",), False)
    assert (already.state, already.reasons, already.total_rejected) == (
        ALREADY_IMPORTED, (), False)
    assert (possible.state, possible.reasons, possible.total_rejected) == (
        POSSIBLE_MATCH, (), False)
    assert (normal.state, normal.reasons, normal.total_rejected) == (
        REJECTED, (reason,), True)

    # Fix the bad date: the row now passes its own rules, so it is postable
    # and the mismatch puts it in Cannot post with the total reason.
    fixed = dict(bad_date.tx)
    fixed["date"] = "2025-11-05"
    state, reasons = validate_after_edit(fixed, gl, data.files[0])
    assert (state, reasons) == (UNVERIFIED, ())
    bad_date.tx = fixed
    bad_date.state, bad_date.reasons = state, reasons
    bad_date.total_rejected = False
    assert recompute_statement_total(data, 0) is False
    assert (bad_date.state, bad_date.reasons, bad_date.total_rejected) == (
        REJECTED, (reason,), True)
    assert already.state == ALREADY_IMPORTED
    assert possible.state == POSSIBLE_MATCH


def test_recompute_matched_resets_total_rejected_but_not_own_rule_failures(tmp_path):
    gl = _fresh(tmp_path / "recompute_mixed.db")
    path = _file(tmp_path, "card.pdf", b"mixed")
    rows = [
        _charge("GOOD ONE", "20.00", date="2025-11-05"),
        _charge("GOOD TWO", "30.00", date="2025-11-06"),
        _charge("BAD DATE", "10.00", date="05/01/2026"),
    ]
    source = _Source({"card.pdf": (rows, _total_diag("60.00", rows_on_document=3))})
    data = prepare_worksheet([path], gl, source)
    good_one, good_two, bad_date = data.rows
    # 10.00 + 20.00 + 30.00 == 60.00: the total matches; the bad-date row
    # still fails its own rule and is not total_rejected.
    assert data.files[0].statement_total_ok is True
    assert (bad_date.state, bad_date.reasons, bad_date.total_rejected) == (
        REJECTED, ("Date could not be read: '05/01/2026'",), False)
    assert [good_one.state, good_two.state] == [UNVERIFIED, UNVERIFIED]

    # Break the sum: the two postable rows become Cannot post; the own-rule
    # failure keeps its own reason.
    good_one.tx = apply_amount_edit(good_one.tx, D("25.00"))
    good_one.state, good_one.reasons = validate_after_edit(
        good_one.tx, gl, data.files[0])
    assert recompute_statement_total(data, 0) is False
    reason = (
        "Statement total does not match the rows read: printed 60.00, "
        "rows sum to 65.00."
    )
    for row in (good_one, good_two):
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    assert (bad_date.state, bad_date.reasons, bad_date.total_rejected) == (
        REJECTED, ("Date could not be read: '05/01/2026'",), False)

    # Restore the sum: the two total_rejected rows become Unverified; the
    # own-rule failure is still Cannot post with its own reason.
    good_one.tx = apply_amount_edit(good_one.tx, D("20.00"))
    good_one.state, good_one.reasons = validate_after_edit(
        good_one.tx, gl, data.files[0])
    assert recompute_statement_total(data, 0) is True
    assert [good_one.state, good_two.state] == [UNVERIFIED, UNVERIFIED]
    assert not good_one.total_rejected and not good_two.total_rejected
    assert (bad_date.state, bad_date.reasons, bad_date.total_rejected) == (
        REJECTED, ("Date could not be read: '05/01/2026'",), False)


def test_recompute_fix_an_unreadable_amount_to_match_and_to_mismatch(tmp_path):
    gl = _fresh(tmp_path / "recompute_incomplete.db")
    path = _file(tmp_path, "card.pdf", b"incomplete")
    rows = _three_charges(("20.00", "30.00", "70.00"))[:2]  # 20.00 + 30.00
    rows[1]["amount"] = "not-a-number"
    source = _Source({"card.pdf": (rows, _total_diag("30.00", rows_on_document=2))})
    data = prepare_worksheet([path], gl, source)
    good, unreadable = data.rows
    assert data.files[0].rows_total == D("20.00")
    assert data.files[0].statement_total_ok is False
    assert (good.state, good.reasons, good.total_rejected) == (
        REJECTED, (TOTAL_UNCHECKABLE,), True)
    assert (unreadable.state, unreadable.reasons, unreadable.total_rejected) == (
        REJECTED, ("Amount could not be read: 'not-a-number'",), False)

    # Fix the unreadable amount: 20.00 + 10.00 == 30.00 matches the total.
    fixed = dict(unreadable.tx)
    fixed["amount"] = D("10.00")
    state, reasons = validate_after_edit(fixed, gl, data.files[0])
    assert (state, reasons) == (UNVERIFIED, ())
    unreadable.tx = fixed
    unreadable.state, unreadable.reasons = state, reasons
    unreadable.total_rejected = False
    assert recompute_statement_total(data, 0) is True
    assert data.files[0].rows_total == D("30.00")
    assert data.files[0].statement_total_ok is True
    assert [good.state, unreadable.state] == [UNVERIFIED, UNVERIFIED]
    assert good.total_rejected is False and unreadable.total_rejected is False
    assert good.reasons == () and unreadable.reasons == ()
    assert default_selected_keys(data) == ["0:0", "0:1"]


def test_recompute_matched_row_with_a_balance_mismatch_becomes_needs_check(tmp_path):
    gl = _fresh(tmp_path / "recompute_needs_check.db")
    path = _file(tmp_path, "card.pdf", b"needs check")
    rows = [
        _charge("MISMATCH ROW", "20.00", date="2025-11-05",
                balance_check="mismatch", balance_check_detail="off by 5.00"),
        _charge("PLAIN ROW", "30.00", date="2025-11-06"),
    ]
    source = _Source({"card.pdf": (rows, _total_diag("50.00", rows_on_document=2))})
    data = prepare_worksheet([path], gl, source)
    mismatch_row, plain_row = data.rows
    assert [mismatch_row.state, plain_row.state] == [NEEDS_CHECK, UNVERIFIED]
    assert data.files[0].statement_total_ok is True

    # Break the sum, then restore it; the balance-mismatch row takes
    # _coverage_state again on recompute: Needs a check, not Unverified/Ready.
    plain_row.tx = apply_amount_edit(plain_row.tx, D("35.00"))
    plain_row.state, plain_row.reasons = validate_after_edit(
        plain_row.tx, gl, data.files[0])
    assert recompute_statement_total(data, 0) is False
    assert [mismatch_row.state, plain_row.state] == [REJECTED, REJECTED]
    assert mismatch_row.total_rejected is True

    plain_row.tx = apply_amount_edit(plain_row.tx, D("30.00"))
    plain_row.state, plain_row.reasons = validate_after_edit(
        plain_row.tx, gl, data.files[0])
    assert recompute_statement_total(data, 0) is True
    assert [mismatch_row.state, plain_row.state] == [NEEDS_CHECK, UNVERIFIED]
    assert mismatch_row.total_rejected is False
    assert mismatch_row.reasons == ()


def test_recompute_returns_none_for_files_without_a_statement_total(tmp_path):
    gl = _fresh(tmp_path / "recompute_none.db")
    chain = _file(tmp_path, "chain.pdf", b"chain")
    plain = _file(tmp_path, "plain.pdf", b"plain")
    source = _Source({
        "chain.pdf": (
            [_outflow("Chain row", "5.00", balance_check="ok")],
            {"oracle": "balance_chain", "rows_on_document": 1}),
        "plain.pdf": (
            [_outflow("Plain row", "6.00")],
            {"oracle": "none", "rows_on_document": 1}),
    })
    data = prepare_worksheet([chain, plain], gl, source)
    before = [(row.state, row.reasons, row.total_rejected) for row in data.rows]

    assert recompute_statement_total(data, 0) is None
    assert recompute_statement_total(data, 1) is None
    assert [(row.state, row.reasons, row.total_rejected) for row in data.rows] == before
    assert data.files[0].statement_total_ok is None
    assert data.files[1].statement_total_ok is None
    assert data.files[0].rows_total is None
    assert data.files[1].rows_total is None


# --- post guard ------------------------------------------------------------

def test_post_guard_refuses_a_stale_accepted_set_and_other_files_proceed(tmp_path):
    gl = _fresh(tmp_path / "post_guard.db")
    a = _file(tmp_path, "a.pdf", b"a total")
    b = _file(tmp_path, "b.pdf", b"b chain")
    source = _Source({
        "a.pdf": (
            _three_charges(),
            _total_diag("120.00", producer="template:generic_credit_card_columns")),
        "b.pdf": (
            [_outflow("Other file row", "5.00", date="2026-01-06",
                      balance_check="ok")],
            {"oracle": "balance_chain", "rows_on_document": 1}),
    })
    data = prepare_worksheet([a, b], gl, source)
    a_rows = [row for row in data.rows if row.file_index == 0]
    b_row = next(row for row in data.rows if row.file_index == 1)
    assert [row.state for row in a_rows] == [UNVERIFIED] * 3
    assert b_row.state == READY
    assert data.files[0].statement_total_ok is True

    # A stale accepted set: the sum changed after the dialog computed the
    # keys, so the post-time backstop must refuse the whole total file.
    a_rows[0].tx = apply_amount_edit(a_rows[0].tx, D("30.00"))
    accepted = [row.row_key for row in data.rows]
    post = post_worksheet_rows(data, accepted, gl)

    reason = (
        "Statement total does not match the rows read: printed 120.00, "
        "rows sum to 130.00."
    )
    assert post.accepted == 4
    assert post.imported == 1
    assert post.refused == [
        {"file": "a.pdf", "row_key": "0:0", "date": "2025-11-05",
         "description": "COFFEE SHOP", "reason": reason},
        {"file": "a.pdf", "row_key": "0:1", "date": "2025-11-08",
         "description": "GROCERY STORE", "reason": reason},
        {"file": "a.pdf", "row_key": "0:2", "date": "2025-11-12",
         "description": "TRANSIT PASS", "reason": reason},
    ]
    # Only the other file's row was posted.
    assert [tx.description for tx in gl.transactions] == ["Other file row"]
    # The guard's recompute left the refused file's rows consistent.
    for row in a_rows:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    record_a = data.files[0]
    assert record_a.rows_total == D("130.00")
    assert record_a.statement_total_ok is False
    assert b_row.state == READY
    assert data.files[1].statement_total_ok is None


def test_post_worksheet_rows_posts_a_matched_total_file(tmp_path):
    gl = _fresh(tmp_path / "post_total_ok.db")
    path = _file(tmp_path, "card.pdf", b"matched total posting")
    source = _Source({"card.pdf": (
        _three_charges(), _total_diag("120.00"))})
    data = prepare_worksheet([path], gl, source)

    post = post_worksheet_rows(data, [row.row_key for row in data.rows], gl)

    assert post.accepted == 3
    assert post.imported == 3
    assert post.refused == []
    assert [tx.description for tx in gl.transactions] == [
        "COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"]
    assert data.files[0].statement_total_ok is True
    assert data.files[0].rows_total == D("120.00")
    assert [row.state for row in data.rows] == [UNVERIFIED] * 3


def test_post_worksheet_rows_never_posts_a_mismatched_total_file(tmp_path):
    gl = _fresh(tmp_path / "post_total_refused.db")
    path = _file(tmp_path, "card.pdf", b"mismatch posting")
    source = _Source({"card.pdf": (
        _three_charges(), _total_diag("121.00"))})
    data = prepare_worksheet([path], gl, source)
    assert [row.state for row in data.rows] == [REJECTED] * 3

    # The dialog would refuse the file itself (no postable keys); even if
    # every key is passed, the guard never posts a mismatched total file and
    # does not report the already-Cannot-post rows as accepted refusals.
    post = post_worksheet_rows(data, [row.row_key for row in data.rows], gl)
    assert post.accepted == 3
    assert post.imported == 0
    assert post.refused == []
    assert gl.transactions == []
    assert [row.state for row in data.rows] == [REJECTED] * 3
    assert all(row.total_rejected for row in data.rows)


def test_post_guard_skips_a_file_whose_rows_were_dropped_after_a_match(tmp_path):
    gl = _fresh(tmp_path / "post_total_dropped.db")
    path = _file(tmp_path, "card.pdf", b"dropped after match")
    source = _Source({"card.pdf": (
        _three_charges(), _total_diag("120.00"))})
    data = prepare_worksheet([path], gl, source)
    # The dialog dropped a row and recomputed: the remaining sum (50.00) no
    # longer matches the printed 120.00, so every row is Cannot post.
    data.rows[2].dropped = True
    assert recompute_statement_total(data, 0) is False
    # Dropped rows are untouched in the not-matched branch: the dropped row
    # keeps Unverified and is not posted; the remaining postable rows become
    # Cannot post.
    assert [row.state for row in data.rows] == [REJECTED, REJECTED, UNVERIFIED]
    assert data.rows[2].dropped is True
    assert data.rows[2].total_rejected is False

    post = post_worksheet_rows(data, [row.row_key for row in data.rows], gl)
    assert post.imported == 0
    assert post.refused == []
    assert gl.transactions == []


# --- the base-currency guard through the worksheet -------------------------

def test_cad_ledger_eur_row_is_cannot_post_with_the_currency_guard_reason(tmp_path):
    gl = _fresh(tmp_path / "cad_base_eur_row.db")
    path = _file(tmp_path, "eur.pdf", b"eur statement")
    source = _Source({"eur.pdf": (
        [_outflow("EUR row", "20.00", date="2025-11-05",
                  balance_check="ok", statement_currency="EUR")],
        {"oracle": "balance_chain", "rows_on_document": 1})})

    data = prepare_worksheet([path], gl, source)

    row = data.rows[0]
    assert row.state == REJECTED
    assert row.reasons == (GUARD_EUR_CAD,)
    assert row.total_rejected is False
    assert default_selected_keys(data) == []
    assert postable_keys(data) == []
    # The row is refused before it can post; nothing is written.
    post = post_worksheet_rows(data, [row.row_key], gl)
    assert post.imported == 0
    assert post.refused == []
    assert gl.transactions == []


def test_eur_ledger_keeps_eur_rows_ready_with_the_statement_currency(tmp_path):
    gl = GeneralLedger(str(tmp_path / "eur_base.db"), "00" * 32)
    assert gl.set_base_currency("EUR")[0]
    path = _file(tmp_path, "eur_ok.pdf", b"eur statement on eur ledger")
    source = _Source({"eur_ok.pdf": (
        [_outflow("EUR row", "20.00", date="2025-11-05",
                  balance_check="ok", statement_currency="EUR")],
        {"oracle": "balance_chain", "rows_on_document": 1})})

    data = prepare_worksheet([path], gl, source)

    row = data.rows[0]
    assert row.state == READY
    assert row.reasons == ()
    assert row.tx["statement_currency"] == "EUR"
    post = post_worksheet_rows(data, [row.row_key], gl)
    assert post.imported == 1
    assert post.refused == []
    assert [tx.description for tx in gl.transactions] == ["EUR row"]


def test_cad_statement_on_a_usd_ledger_is_cannot_post_with_the_guard_reason(
        tmp_path):
    gl = GeneralLedger(str(tmp_path / "usd_base.db"), "00" * 32)
    assert gl.set_base_currency("USD")[0]
    path = _file(tmp_path, "cad.pdf", b"cad statement on usd ledger")
    source = _Source({"cad.pdf": (
        [_outflow("CAD row", "20.00", date="2025-11-05",
                  statement_currency="CAD")],
        {"oracle": "none", "rows_on_document": 1})})

    data = prepare_worksheet([path], gl, source)

    row = data.rows[0]
    assert row.state == REJECTED
    assert row.reasons == (GUARD_CAD_USD,)
    assert row.total_rejected is False
    assert postable_keys(data) == []
    assert post_worksheet_rows(data, [row.row_key], gl).imported == 0
    assert gl.transactions == []
