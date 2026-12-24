"""Local AI Slice 1: the offscreen PySide6 pre-write import worksheet dialog.

Covers the design's "Tests and seams" list for
``import_worksheet_dialog.py``: verdict/coverage/census copy (single file,
multi-file clauses, mixed-oracle aggregate rules, shortfall, under-count),
default checks per state, uncheckable Cannot post rows, the shortfall gate,
select-all scope and restore, Edit/Drop gates, Drop/restore, accepted keys and
Close, the primary action per N and D, exception-first order with the
(file_index, row_index) tie-break, 500-row construction, footer notices, dark
mode, the row edit dialog contract, and the Edit handoff/re-validation.
"""
from __future__ import annotations

from decimal import Decimal as D

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

import import_worksheet_dialog
from import_worksheet_dialog import (
    ImportWorksheetDialog,
    WorksheetRowEditDialog,
    row_account_label,
    row_date_text,
    row_signed_amount,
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
    StagedRow,
    WorksheetData,
    apply_amount_edit,
)

ACCEPTED = QDialog.DialogCode.Accepted
REJECTED_DIALOG = QDialog.DialogCode.Rejected


# ---------------------------------------------------------------------------
# builders
# ---------------------------------------------------------------------------

def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _tx(description="Shop", amount="-20.00", date="2026-01-05",
        category="Groceries", contra="Checking Account", **extra):
    """A simple two-line parsed row with the category account named."""
    signed = D(str(amount))
    value = abs(signed)
    if signed >= 0:
        lines = [(contra, value, D("0.00")), ("Uncategorized Income", D("0.00"), value)]
        category_account = "Uncategorized Income"
        direction = "inflow"
    else:
        lines = [(category, value, D("0.00")), (contra, D("0.00"), value)]
        category_account = category
        direction = "outflow"
    tx = {
        "date": date,
        "description": description,
        "amount": signed,
        "lines": lines,
        "contra_account": contra,
        "category_account": category_account,
        "direction": direction,
    }
    tx.update(extra)
    return tx


def _match(parsed_tx, pending_id=99):
    return {
        "parsed_tx": parsed_tx,
        "pending_id": pending_id,
        "tier": "green",
        "date_diff_days": 0,
        "merchant_similarity": 1.0,
        "match_type": "bank_to_bank",
    }


def _make_row(file_index=0, row_index=0, state=READY, dropped=False,
              amount="-20.00", description=None, tx=None, reasons=(),
              match=None):
    desc = description if description is not None else f"Row {file_index}-{row_index}"
    if tx is None:
        tx = _tx(desc, amount)
    name = "a.pdf" if file_index == 0 else f"file{file_index}.pdf"
    imported_id = f"id-{file_index}-{row_index}"
    # Prepared rows carry their statement id and file key on the row dict too.
    tx.setdefault("imported_id", imported_id)
    tx.setdefault("file_key", "filekey")
    return StagedRow(
        row_key=f"{file_index}:{row_index}",
        file_index=file_index,
        file_name=name,
        tx=tx,
        parsed_tx=dict(tx),
        imported_id=imported_id,
        state=state,
        reasons=tuple(reasons),
        dropped=dropped,
        match=match,
    )


def _make_file(file_index=0, name=None, rows_parsed=0, rows_on_document=0,
               lines_skipped=0, shortfall=None, oracle="balance_chain",
               error=None, sha256=None, failure_code=None, producer=None,
               declared_total=None, rows_total=None, statement_total_ok=None):
    name = name or ("a.pdf" if file_index == 0 else f"file{file_index}.pdf")
    if shortfall is None and rows_on_document is not None:
        shortfall = max(0, rows_on_document - rows_parsed)
    return FileRecord(
        file_index=file_index,
        file_name=name,
        sha256=sha256 or ("a" * 64),
        error=error,
        rows_parsed=rows_parsed,
        rows_on_document=rows_on_document,
        lines_skipped=lines_skipped,
        shortfall=shortfall,
        oracle=oracle,
        failure_code=failure_code,
        producer=producer,
        declared_total=declared_total,
        rows_total=rows_total,
        statement_total_ok=statement_total_ok,
    )


def _make_data(rows, files=None, run_id="run-1"):
    if files is None:
        indices = sorted({row.file_index for row in rows}) or [0]
        files = []
        for index in indices:
            file_rows = [row for row in rows if row.file_index == index]
            files.append(_make_file(
                file_index=index,
                rows_parsed=len(file_rows),
                rows_on_document=len(file_rows),
                oracle="balance_chain",
            ))
    return WorksheetData(
        run_id=run_id, files=files, rows=rows, skipped_lines=[],
        balance_mismatches=[], prepare_ms=3)


def _dialog(data, ledger=None, **kwargs):
    if ledger is None:
        ledger = _fresh_for_dialog()
    return ImportWorksheetDialog(data, ledger, **kwargs)


_DIALOG_LEDGER = None


def _fresh_for_dialog():
    # The dialog itself never writes; a bare double with the attributes the
    # edit handoff needs is enough for the non-edit tests. A real ledger is
    # built per test where validate_after_edit runs.
    global _DIALOG_LEDGER
    if _DIALOG_LEDGER is None:
        import tempfile
        from pathlib import Path

        directory = Path(tempfile.mkdtemp(prefix="worksheet-dialog-"))
        _DIALOG_LEDGER = GeneralLedger(str(directory / "dialog.db"), "00" * 32)
        _DIALOG_LEDGER.set_base_currency("CAD")
    return _DIALOG_LEDGER


def _table_row(dialog, description):
    table = dialog.rows_table
    for index in range(table.rowCount()):
        item = table.item(index, 3)
        if item is not None and item.text() == description:
            return index
    raise AssertionError(f"no table row for description {description!r}")


def _staged(dialog, description):
    for row in dialog.data.rows:
        if isinstance(row.tx, dict) and row.tx.get("description") == description:
            return row
    raise AssertionError(f"no staged row for description {description!r}")


def _check_item(dialog, description):
    return dialog.rows_table.item(_table_row(dialog, description), 0)


def _state_text(dialog, description):
    return dialog.rows_table.item(_table_row(dialog, description), 1).text()


def _check_state(dialog, description):
    return _check_item(dialog, description).checkState() == Qt.CheckState.Checked


def _set_check_state(dialog, description, checked):
    _check_item(dialog, description).setCheckState(
        Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)


def _select(dialog, description):
    dialog.rows_table.selectRow(_table_row(dialog, description))


def _table_descriptions(dialog):
    table = dialog.rows_table
    return [table.item(index, 3).text() for index in range(table.rowCount())]


# ===========================================================================
# verdict / coverage / census copy
# ===========================================================================

def test_clean_single_file_copy_and_defaults():
    rows = [_make_row(0, i, READY, description=f"Row {i}", amount=f"-{i + 5}.00")
            for i in range(3)]
    data = _make_data(rows)
    dialog = _dialog(data)

    assert dialog.count_label.text() == "3 rows read · 3 ready"
    assert dialog.coverage_label.text() == "Balance check passed for all 3 rows."
    assert dialog.census_label.text() == "3 of 3 rows on the document were read."
    assert dialog.status_label.text() == (
        "Posting does not mark rows as reviewed; posted rows still appear in Review.")
    assert dialog.primary_button.text() == "Post 3 rows"
    assert dialog.primary_button.isEnabled()
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]
    assert dialog.action() == ("post", ["0:0", "0:1", "0:2"])
    assert dialog.shortfall_checkbox.isHidden()
    assert dialog.select_all_checkbox.isChecked()


def test_verdict_counts_are_disjoint_and_use_singulars():
    rows = [
        _make_row(0, 0, READY, description="ready"),
        _make_row(0, 1, UNVERIFIED, description="unverified"),
        _make_row(0, 2, NEEDS_CHECK, description="needs"),
        _make_row(0, 3, REJECTED, description="cannot",
                  reasons=("Missing account: Not An Account",)),
        _make_row(0, 4, ALREADY_IMPORTED, description="already"),
        _make_row(0, 5, POSSIBLE_MATCH, description="possible",
                  match=_match({"description": "possible"})),
        _make_row(0, 6, READY, description="dropped", dropped=True),
    ]
    dialog = _dialog(_make_data(rows))

    assert dialog.count_label.text() == (
        "7 rows read · 1 ready · 1 unverified · 1 needs a check · "
        "1 cannot be posted · 1 already imported · 1 possible duplicate · 1 dropped")
    # A dropped row is listed under Dropped, not under its state.
    assert _state_text(dialog, "dropped") == "Dropped"
    # A dropped row is not proven; coverage uses non-dropped rows.
    assert dialog.coverage_label.text() == "Balance check passed for 1 of 6 rows."
    assert dialog.census_label.text() == "7 of 7 rows on the document were read."


def test_verdict_plural_forms():
    rows = [
        _make_row(0, 0, READY, description="ready 1"),
        _make_row(0, 1, READY, description="ready 2"),
        _make_row(0, 2, UNVERIFIED, description="unverified 1"),
        _make_row(0, 3, UNVERIFIED, description="unverified 2"),
        _make_row(0, 4, NEEDS_CHECK, description="needs 1"),
        _make_row(0, 5, NEEDS_CHECK, description="needs 2"),
        _make_row(0, 6, REJECTED, description="cannot 1",
                  reasons=("Description is empty.",)),
        _make_row(0, 7, REJECTED, description="cannot 2",
                  reasons=("Description is empty.",)),
        _make_row(0, 8, ALREADY_IMPORTED, description="already 1"),
        _make_row(0, 9, ALREADY_IMPORTED, description="already 2"),
        _make_row(0, 10, POSSIBLE_MATCH, description="possible 1",
                  match=_match({"description": "possible 1"})),
        _make_row(0, 11, POSSIBLE_MATCH, description="possible 2",
                  match=_match({"description": "possible 2"})),
        _make_row(0, 12, READY, description="dropped", dropped=True),
    ]
    dialog = _dialog(_make_data(rows))

    assert dialog.count_label.text() == (
        "13 rows read · 2 ready · 2 unverified · 2 need a check · "
        "2 cannot be posted · 2 already imported · 2 possible duplicates · "
        "1 dropped")


def test_single_file_coverage_variants():
    # 2 Ready + 1 Unverified in a balance_chain file: 2 of 3 proven.
    rows = [
        _make_row(0, 0, READY, description="ready 1"),
        _make_row(0, 1, READY, description="ready 2"),
        _make_row(0, 2, UNVERIFIED, description="unverified"),
    ]
    dialog = _dialog(_make_data(rows))
    assert dialog.coverage_label.text() == "Balance check passed for 2 of 3 rows."

    # A mismatch row is postable but not proven.
    rows = [
        _make_row(0, 0, READY, description="ready 1"),
        _make_row(0, 1, READY, description="ready 2"),
        _make_row(0, 2, NEEDS_CHECK, description="needs"),
    ]
    dialog = _dialog(_make_data(rows))
    assert dialog.coverage_label.text() == "Balance check passed for 2 of 3 rows."

    # No oracle: the limit sentence, not a denominator.  (2b-1: the check is
    # per file, not per format, so the sentence no longer says "for this
    # format".)
    rows = [
        _make_row(0, 0, UNVERIFIED, description="unverified 1"),
        _make_row(0, 1, UNVERIFIED, description="unverified 2"),
    ]
    data = _make_data(rows, files=[_make_file(
        0, "card.pdf", rows_parsed=2, rows_on_document=None, oracle="none")])
    dialog = _dialog(data)
    assert dialog.coverage_label.text() == (
        "No independent balance check; rows are postable but unverified.")


def test_single_file_census_variants():
    # Shortfall 1 (singular).
    rows = [_make_row(0, 0, READY, description="Row 0", amount="-5.00"),
            _make_row(0, 1, READY, description="Row 1", amount="-6.00")]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=2, rows_on_document=3, shortfall=1)])
    dialog = _dialog(data)
    assert dialog.census_label.text() == (
        "2 of 3 rows on the document were read; 1 row could not be read.")
    assert not dialog.shortfall_checkbox.isHidden()
    assert not dialog.primary_button.isEnabled()

    # Shortfall 2 (plural).
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=2, rows_on_document=4, shortfall=2)])
    dialog = _dialog(data)
    assert dialog.census_label.text() == (
        "2 of 4 rows on the document were read; 2 rows could not be read.")

    # Oracle under-count: rendered without a gate.
    rows = [_make_row(0, i, READY, description=f"Row {i}", amount=f"-{i + 5}.00")
            for i in range(3)]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=3, rows_on_document=2, shortfall=0)])
    dialog = _dialog(data)
    assert dialog.census_label.text() == (
        "3 rows were read; the document count is 2.")
    assert dialog.shortfall_checkbox.isHidden()
    assert dialog.primary_button.isEnabled()

    # Skipped lines are appended with the summed count.
    data = _make_data(rows[:2], files=[_make_file(
        0, "a.pdf", rows_parsed=2, rows_on_document=2, lines_skipped=3,
        shortfall=0)])
    dialog = _dialog(data)
    assert dialog.census_label.text() == (
        "2 of 2 rows on the document were read. "
        "3 line(s) were skipped as non-transactions.")

    # No count: completeness cannot be checked; skipped lines still reported.
    data = _make_data(rows[:2], files=[_make_file(
        0, "card.pdf", rows_parsed=2, rows_on_document=None, lines_skipped=1,
        shortfall=None, oracle="none")])
    dialog = _dialog(data)
    assert dialog.census_label.text() == (
        "Completeness cannot be checked for this format. "
        "1 line(s) were skipped as non-transactions.")


def test_shortfall_checkbox_gates_post_until_acknowledged():
    rows = [_make_row(0, 0, READY, description="Row 0", amount="-5.00"),
            _make_row(0, 1, READY, description="Row 1", amount="-6.00")]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=2, rows_on_document=3, shortfall=1)])
    dialog = _dialog(data)

    assert not dialog.shortfall_checkbox.isHidden()
    assert dialog.shortfall_checkbox.text() == (
        "I understand some rows are missing and want to post the rows that were read.")
    assert dialog.primary_button.text() == "Post 2 rows"
    assert not dialog.primary_button.isEnabled()

    dialog.primary_button.click()
    assert dialog.result() != ACCEPTED, "Post must stay gated while unacknowledged"

    dialog.shortfall_checkbox.setChecked(True)
    assert dialog.primary_button.isEnabled()
    dialog.primary_button.click()

    assert dialog.result() == ACCEPTED
    assert dialog.action() == ("post", ["0:0", "0:1"])
    assert dialog.accepted_keys() == ["0:0", "0:1"]


def test_shortfall_does_not_gate_review_or_done():
    rows = [_make_row(0, 0, POSSIBLE_MATCH, description="possible",
                      match=_match({"description": "possible"}))]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=1, rows_on_document=2, shortfall=1)])
    dialog = _dialog(data)

    assert not dialog.shortfall_checkbox.isHidden()
    assert dialog.primary_button.text() == "Review 1 possible duplicate"
    assert dialog.primary_button.isEnabled()
    assert dialog.action() == ("review", [])
    dialog.primary_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.action() == ("review", [])

    # Done is not gated either.
    rows = [_make_row(0, 0, ALREADY_IMPORTED, description="already")]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=1, rows_on_document=2, shortfall=1)])
    dialog = _dialog(data)
    assert dialog.primary_button.text() == "Done"
    assert dialog.primary_button.isEnabled()
    assert dialog.action() == ("done", [])


# ===========================================================================
# default checks, select-all, edit/drop gates
# ===========================================================================

def test_default_checks_per_state_and_cannot_post_uncheckable():
    rows = [
        _make_row(0, 0, READY, description="ready"),
        _make_row(0, 1, UNVERIFIED, description="unverified"),
        _make_row(0, 2, NEEDS_CHECK, description="needs"),
        _make_row(0, 3, REJECTED, description="cannot",
                  reasons=("Missing account: Not An Account",)),
        _make_row(0, 4, ALREADY_IMPORTED, description="already"),
        _make_row(0, 5, POSSIBLE_MATCH, description="possible",
                  match=_match({"description": "possible"})),
        _make_row(0, 6, READY, description="dropped", dropped=True),
    ]
    dialog = _dialog(_make_data(rows))

    assert _check_state(dialog, "ready") is True
    assert _check_state(dialog, "unverified") is True
    assert _check_state(dialog, "needs") is False
    assert _check_state(dialog, "cannot") is False
    assert _check_state(dialog, "already") is False
    assert _check_state(dialog, "possible") is False
    assert _check_state(dialog, "dropped") is False
    assert dialog.accepted_keys() == ["0:0", "0:1"]

    # Cannot post, Already imported and Possible match rows cannot be ticked.
    for description in ("cannot", "already", "possible"):
        flags = _check_item(dialog, description).flags()
        assert not (flags & Qt.ItemFlag.ItemIsUserCheckable), description
    for description in ("ready", "unverified", "needs", "dropped"):
        flags = _check_item(dialog, description).flags()
        assert flags & Qt.ItemFlag.ItemIsUserCheckable, description

    # The reason is shown verbatim on the Cannot post row (second line of the
    # State cell and its tooltip).
    state_item = dialog.rows_table.item(_table_row(dialog, "cannot"), 1)
    assert state_item.text() == (
        "Cannot post\nMissing account: Not An Account")
    assert state_item.toolTip() == "Missing account: Not An Account"

    # Trying to tick an uncheckable row through the item leaves it unselected.
    _set_check_state(dialog, "cannot", True)
    assert _check_state(dialog, "cannot") is False
    assert "0:3" not in dialog.accepted_keys()


def test_select_all_scope_restores_dropped_and_excludes_needs_check():
    rows = [
        _make_row(0, 0, READY, description="ready 1"),
        _make_row(0, 1, UNVERIFIED, description="unverified dropped", dropped=True),
        _make_row(0, 2, NEEDS_CHECK, description="needs"),
        _make_row(0, 3, READY, description="ready 2"),
        _make_row(0, 4, REJECTED, description="cannot",
                  reasons=("Missing account: Nope",)),
    ]
    dialog = _dialog(_make_data(rows))

    assert dialog.select_all_checkbox.text() == "Select all Ready and Unverified rows"
    # The dropped Unverified row is unchecked, so select-all starts unchecked.
    assert dialog.select_all_checkbox.isChecked() is False
    assert dialog.accepted_keys() == ["0:0", "0:3"]

    dialog.select_all_checkbox.setChecked(True)

    assert _staged(dialog, "unverified dropped").dropped is False
    assert _check_state(dialog, "ready 1") is True
    assert _check_state(dialog, "unverified dropped") is True
    assert _check_state(dialog, "ready 2") is True
    # Never a Needs a check row, and never a Cannot post row.
    assert _check_state(dialog, "needs") is False
    assert _check_state(dialog, "cannot") is False
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:3"]
    assert _state_text(dialog, "unverified dropped") == "Unverified"
    assert dialog.select_all_checkbox.isChecked() is True

    # Unchecking select-all unchecks Ready/Unverified rows and leaves the
    # Needs a check row alone.
    dialog.select_all_checkbox.setChecked(False)
    assert dialog.accepted_keys() == []
    assert _check_state(dialog, "needs") is False
    assert _staged(dialog, "unverified dropped").dropped is False

    # A ticked Needs a check row joins accepted_keys and does not change the
    # verdict (checked is not a state).
    before = dialog.count_label.text()
    _set_check_state(dialog, "needs", True)
    assert dialog.accepted_keys() == ["0:2"]
    assert dialog.count_label.text() == before


def test_edit_and_drop_gates():
    rows = [
        _make_row(0, 0, READY, description="ready"),
        _make_row(0, 1, NEEDS_CHECK, description="needs"),
        _make_row(0, 2, REJECTED, description="cannot",
                  reasons=("Missing account: Nope",)),
        _make_row(0, 3, ALREADY_IMPORTED, description="already"),
        _make_row(0, 4, POSSIBLE_MATCH, description="possible",
                  match=_match({"description": "possible"})),
        _make_row(0, 5, READY, description="dropped", dropped=True),
    ]
    dialog = _dialog(_make_data(rows))

    # Nothing selected: both row actions are disabled.
    assert dialog.edit_button.isEnabled() is False
    assert dialog.drop_button.isEnabled() is False

    for description, edit_ok, drop_ok in [
        ("ready", True, True),
        ("needs", True, True),
        ("cannot", True, True),
        ("already", False, False),
        ("possible", False, False),
        ("dropped", True, True),
    ]:
        _select(dialog, description)
        assert dialog.edit_button.isEnabled() is edit_ok, description
        assert dialog.drop_button.isEnabled() is drop_ok, description

    dialog.rows_table.clearSelection()
    assert dialog.edit_button.isEnabled() is False
    assert dialog.drop_button.isEnabled() is False


# ===========================================================================
# drop flag and restore
# ===========================================================================

def test_drop_flag_and_drop_button_toggle():
    rows = [
        _make_row(0, 0, READY, description="ready a", amount="-5.00"),
        _make_row(0, 1, READY, description="ready b", amount="-6.00"),
        _make_row(0, 2, NEEDS_CHECK, description="needs", amount="-7.00"),
        _make_row(0, 3, REJECTED, description="cannot", amount="-8.00",
                  reasons=("Missing account: Nope",)),
        _make_row(0, 4, ALREADY_IMPORTED, description="already", amount="-7.00"),
    ]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=5, rows_on_document=5)])
    dialog = _dialog(data)

    # Drop a Ready row.
    _select(dialog, "ready a")
    dialog.drop_button.click()
    assert _staged(dialog, "ready a").dropped is True
    assert _check_state(dialog, "ready a") is False
    assert _state_text(dialog, "ready a") == "Dropped"
    assert dialog.accepted_keys() == ["0:1"]
    assert dialog.count_label.text() == (
        "5 rows read · 1 ready · 1 needs a check · 1 cannot be posted · "
        "1 already imported · 1 dropped")
    assert dialog.coverage_label.text() == "Balance check passed for 1 of 4 rows."
    assert dialog.primary_button.text() == "Post 1 row"
    # The dropped row is still selected and can be restored with the button.
    assert dialog.drop_button.isEnabled() is True
    assert dialog.edit_button.isEnabled() is True

    # Restore a Ready row with the Drop button: it comes back checked.
    dialog.drop_button.click()
    assert _staged(dialog, "ready a").dropped is False
    assert _check_state(dialog, "ready a") is True
    assert _state_text(dialog, "ready a") == "Ready"
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.primary_button.text() == "Post 2 rows"
    # Non-dropped rows: ready a, ready b, needs, cannot, already = 5; proven = 2.
    assert dialog.coverage_label.text() == "Balance check passed for 2 of 5 rows."

    # Drop a Cannot post row: excluded from the Cannot post count and from
    # not_posted (no summary here), counted under Dropped; restoring needs no
    # check.
    _select(dialog, "cannot")
    dialog.drop_button.click()
    assert _staged(dialog, "cannot").dropped is True
    assert _state_text(dialog, "cannot") == "Dropped"
    assert dialog.count_label.text() == (
        "5 rows read · 2 ready · 1 needs a check · 1 already imported · 1 dropped")
    dialog.drop_button.click()
    assert _staged(dialog, "cannot").dropped is False
    assert _state_text(dialog, "cannot") == (
        "Cannot post\nMissing account: Nope")
    assert _check_state(dialog, "cannot") is False

    # A dropped Needs a check row is restored unchecked (it still needs a tick
    # to post).
    _select(dialog, "needs")
    dialog.drop_button.click()
    assert _staged(dialog, "needs").dropped is True
    assert _state_text(dialog, "needs") == "Dropped"
    dialog.drop_button.click()
    assert _staged(dialog, "needs").dropped is False
    assert _state_text(dialog, "needs") == "Needs a check"
    assert _check_state(dialog, "needs") is False
    assert dialog.accepted_keys() == ["0:0", "0:1"]


def test_restore_dropped_ready_by_checking_its_checkbox():
    rows = [
        _make_row(0, 0, READY, description="ready a", amount="-5.00", dropped=True),
        _make_row(0, 1, READY, description="ready b", amount="-6.00"),
    ]
    dialog = _dialog(_make_data(rows))

    assert _state_text(dialog, "ready a") == "Dropped"
    assert _check_state(dialog, "ready a") is False
    assert dialog.accepted_keys() == ["0:1"]
    assert dialog.count_label.text() == "2 rows read · 1 ready · 1 dropped"

    _set_check_state(dialog, "ready a", True)

    assert _staged(dialog, "ready a").dropped is False
    assert _check_state(dialog, "ready a") is True
    assert _state_text(dialog, "ready a") == "Ready"
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.count_label.text() == "2 rows read · 2 ready"
    assert dialog.coverage_label.text() == "Balance check passed for all 2 rows."
    assert dialog.primary_button.text() == "Post 2 rows"

    # The deferred re-sort moves the restored row into the Ready group
    # (absolute amount descending: ready b -6.00 before ready a -5.00).
    QApplication.processEvents()
    assert _table_descriptions(dialog) == ["ready b", "ready a"]


# ===========================================================================
# accepted keys, Close and the primary action
# ===========================================================================

def test_close_returns_no_action_and_primary_accepts():
    rows = [_make_row(0, 0, READY, description="a"),
            _make_row(0, 1, READY, description="b")]
    dialog = _dialog(_make_data(rows))
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.action() == ("post", ["0:0", "0:1"])

    dialog.cancel_button.click()
    assert dialog.result() == REJECTED_DIALOG
    assert dialog.action() == (None, [])

    dialog = _dialog(_make_data(rows))
    dialog.primary_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.action() == ("post", ["0:0", "0:1"])
    assert dialog.accepted_keys() == ["0:0", "0:1"]


def test_primary_action_is_post_review_or_done_per_n_and_d():
    # All Possible match -> Review D.
    rows = [_make_row(0, 0, POSSIBLE_MATCH, description="p1",
                      match=_match({"description": "p1"})),
            _make_row(0, 1, POSSIBLE_MATCH, description="p2",
                      match=_match({"description": "p2"}))]
    dialog = _dialog(_make_data(rows))
    assert dialog.primary_button.text() == "Review 2 possible duplicates"
    assert dialog.primary_button.isEnabled()
    assert dialog.action() == ("review", [])
    dialog.primary_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.action() == ("review", [])

    # A single Possible match uses the singular.
    rows = [_make_row(0, 0, POSSIBLE_MATCH, description="p1",
                      match=_match({"description": "p1"}))]
    dialog = _dialog(_make_data(rows))
    assert dialog.primary_button.text() == "Review 1 possible duplicate"

    # Checked Ready rows win over Possible matches; N > 0 -> Post N rows.
    rows = [_make_row(0, 0, READY, description="ready"),
            _make_row(0, 1, POSSIBLE_MATCH, description="p1",
                      match=_match({"description": "p1"})),
            _make_row(0, 2, POSSIBLE_MATCH, description="p2",
                      match=_match({"description": "p2"}))]
    dialog = _dialog(_make_data(rows))
    assert dialog.primary_button.text() == "Post 1 row"
    assert dialog.action() == ("post", ["0:0"])
    _set_check_state(dialog, "ready", False)
    assert dialog.primary_button.text() == "Review 2 possible duplicates"
    assert dialog.action() == ("review", [])

    # All Already imported -> Done.
    rows = [_make_row(0, 0, ALREADY_IMPORTED, description="a1"),
            _make_row(0, 1, ALREADY_IMPORTED, description="a2")]
    dialog = _dialog(_make_data(rows))
    assert dialog.primary_button.text() == "Done"
    assert dialog.primary_button.isEnabled()
    assert dialog.action() == ("done", [])
    dialog.primary_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.action() == ("done", [])

    # All Needs a check (unchecked) -> Done.
    rows = [_make_row(0, 0, NEEDS_CHECK, description="n1"),
            _make_row(0, 1, NEEDS_CHECK, description="n2")]
    dialog = _dialog(_make_data(rows))
    assert dialog.primary_button.text() == "Done"
    assert dialog.action() == ("done", [])

    # Only Cannot post rows -> Done.
    rows = [_make_row(0, 0, REJECTED, description="c1",
                      reasons=("Description is empty.",))]
    dialog = _dialog(_make_data(rows))
    assert dialog.primary_button.text() == "Done"
    assert dialog.action() == ("done", [])

    # Dropping every postable row leaves rows existing -> Done.
    rows = [_make_row(0, 0, READY, description="a"),
            _make_row(0, 1, READY, description="b")]
    dialog = _dialog(_make_data(rows))
    _select(dialog, "a")
    dialog.drop_button.click()
    _select(dialog, "b")
    dialog.drop_button.click()
    assert dialog.primary_button.text() == "Done"
    assert dialog.primary_button.isEnabled()
    assert dialog.action() == ("done", [])


def test_zero_rows_copy_and_close_only():
    data = _make_data([], files=[_make_file(
        0, "empty.pdf", rows_parsed=0, rows_on_document=0, shortfall=0,
        oracle="none")])
    dialog = _dialog(data)

    assert dialog.count_label.text() == (
        "No readable transactions were found. The PDF may be a scan without a text layer.")
    assert dialog.coverage_label.text() == ""
    assert dialog.census_label.text() == ""
    assert dialog.primary_button.isEnabled() is False
    assert dialog.cancel_button.isEnabled() is True
    assert dialog.action() == (None, [])
    assert dialog.shortfall_checkbox.isHidden()

    dialog.cancel_button.click()
    assert dialog.result() == REJECTED_DIALOG
    assert dialog.action() == (None, [])

    # Zero rows with a file error: the per-file error line(s), Close only.
    error_data = _make_data([], files=[_make_file(
        0, "scan.pdf", rows_parsed=0, rows_on_document=None, shortfall=None,
        oracle="none", error="Unable to detect bank. Please choose the bank manually.",
        sha256=None)])
    dialog = _dialog(error_data)
    assert dialog.count_label.text() == (
        "scan.pdf: Unable to detect bank. Please choose the bank manually.")
    assert dialog.coverage_label.text() == ""
    assert dialog.census_label.text() == ""
    assert dialog.primary_button.isEnabled() is False
    assert dialog.cancel_button.isEnabled() is True
    assert dialog.action() == (None, [])


# ===========================================================================
# multi-file copy
# ===========================================================================

def test_multi_file_all_known_census_and_coverage_clauses():
    rows = (
        [_make_row(0, i, READY, description=f"A{i}", amount=f"-{i + 1}.00")
         for i in range(5)]
        + [_make_row(1, i, READY, description=f"B{i}", amount=f"-{i + 1}.00")
           for i in range(3)]
    )
    files = [
        _make_file(0, "a.pdf", rows_parsed=5, rows_on_document=5, lines_skipped=1,
                   shortfall=0),
        _make_file(1, "b.pdf", rows_parsed=3, rows_on_document=3, lines_skipped=2,
                   shortfall=0),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text().splitlines() == [
        "Balance check passed for all 8 rows.",
        "a.pdf: balance check passed for all 5 rows",
        "b.pdf: balance check passed for all 3 rows",
    ]
    assert dialog.census_label.text().splitlines() == [
        "8 of 8 rows on the document were read. "
        "3 line(s) were skipped as non-transactions.",
        "a.pdf: 5 of 5 rows read",
        "b.pdf: 3 of 3 rows read",
    ]
    assert dialog.count_label.text() == "8 rows read · 8 ready"
    assert dialog.primary_button.text() == "Post 8 rows"
    assert dialog.shortfall_checkbox.isHidden()


def test_multi_file_shortfall_aggregate_and_gate():
    rows = (
        [_make_row(0, i, READY, description=f"A{i}", amount=f"-{i + 1}.00")
         for i in range(5)]
        + [_make_row(1, i, READY, description=f"B{i}", amount=f"-{i + 1}.00")
           for i in range(2)]
    )
    files = [
        _make_file(0, "a.pdf", rows_parsed=5, rows_on_document=5, shortfall=0),
        _make_file(1, "b.pdf", rows_parsed=2, rows_on_document=3, shortfall=1),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.census_label.text().splitlines() == [
        "7 of 8 rows on the document were read; 1 row could not be read.",
        "a.pdf: 5 of 5 rows read",
        "b.pdf: 2 of 3 rows read",
    ]
    assert dialog.coverage_label.text().splitlines() == [
        "Balance check passed for all 7 rows.",
        "a.pdf: balance check passed for all 5 rows",
        "b.pdf: balance check passed for all 2 rows",
    ]
    assert not dialog.shortfall_checkbox.isHidden()
    assert dialog.primary_button.text() == "Post 7 rows"
    assert not dialog.primary_button.isEnabled()


def test_multi_file_mixed_oracle_omits_the_aggregate_lines():
    rows = (
        [_make_row(0, i, READY, description=f"A{i}", amount=f"-{i + 1}.00")
         for i in range(5)]
        + [_make_row(1, i, UNVERIFIED, description=f"B{i}", amount=f"-{i + 1}.00")
           for i in range(3)]
    )
    files = [
        _make_file(0, "a.pdf", rows_parsed=5, rows_on_document=5,
                   lines_skipped=1, shortfall=0, oracle="balance_chain"),
        _make_file(1, "b.pdf", rows_parsed=3, rows_on_document=None,
                   lines_skipped=1, shortfall=None, oracle="none"),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    coverage = dialog.coverage_label.text()
    assert coverage.splitlines() == [
        "a.pdf: balance check passed for all 5 rows",
        "b.pdf: no independent balance check",
    ]
    assert "Balance check passed for all" not in coverage
    assert "No independent balance check; rows are postable" not in coverage

    census = dialog.census_label.text()
    assert census.splitlines() == [
        "a.pdf: 5 of 5 rows read",
        "b.pdf: completeness cannot be checked",
        "2 line(s) were skipped as non-transactions.",
    ]
    assert "rows on the document were read" not in census

    assert dialog.count_label.text() == "8 rows read · 5 ready · 3 unverified"
    # Ready + Unverified rows are both checked by default.
    assert dialog.primary_button.text() == "Post 8 rows"


def test_multi_file_all_no_oracle_and_error_suffix():
    # Every file has oracle "none": the no-oracle sentence plus per-file clauses.
    rows = [
        _make_row(0, 0, UNVERIFIED, description="A0"),
        _make_row(0, 1, UNVERIFIED, description="A1"),
        _make_row(1, 0, UNVERIFIED, description="B0"),
    ]
    files = [
        _make_file(0, "a.pdf", rows_parsed=2, rows_on_document=None,
                   shortfall=None, oracle="none"),
        _make_file(1, "b.pdf", rows_parsed=1, rows_on_document=None,
                   shortfall=None, oracle="none"),
    ]
    dialog = _dialog(_make_data(rows, files=files))
    assert dialog.coverage_label.text().splitlines() == [
        "No independent balance check; rows are postable but unverified.",
        "a.pdf: no independent balance check",
        "b.pdf: no independent balance check",
    ]
    assert dialog.census_label.text().splitlines() == [
        "a.pdf: completeness cannot be checked",
        "b.pdf: completeness cannot be checked",
    ]

    # One bad file in a multi-file run: the per-file census clause carries the
    # error; the aggregate lines are omitted (oracles differ / count unknown).
    rows = [_make_row(0, i, READY, description=f"A{i}", amount=f"-{i + 1}.00")
            for i in range(5)]
    files = [
        _make_file(0, "a.pdf", rows_parsed=5, rows_on_document=5, shortfall=0,
                   oracle="balance_chain"),
        _make_file(1, "bad.pdf", sha256="b" * 64, error="statement parser exploded",
                   rows_parsed=0, rows_on_document=None, shortfall=None,
                   oracle="none"),
    ]
    dialog = _dialog(_make_data(rows, files=files))
    assert dialog.coverage_label.text().splitlines() == [
        "a.pdf: balance check passed for all 5 rows",
        "bad.pdf: no independent balance check",
    ]
    assert dialog.census_label.text().splitlines() == [
        "a.pdf: 5 of 5 rows read",
        "bad.pdf: completeness cannot be checked — statement parser exploded",
    ]
    assert "rows on the document were read" not in dialog.census_label.text()
    assert dialog.count_label.text() == "5 rows read · 5 ready"


# ===========================================================================
# order, size, notices, dark mode, display helpers
# ===========================================================================

def test_exception_first_order_with_absolute_amount_and_row_tie_break():
    rows = [
        _make_row(0, 0, READY, description="ready A", amount="-5.00"),
        _make_row(0, 1, READY, description="ready B", amount="-5.00"),
        _make_row(0, 2, UNVERIFIED, description="unverified", amount="-6.00"),
        _make_row(0, 3, NEEDS_CHECK, description="needs", amount="-7.00"),
        _make_row(0, 4, POSSIBLE_MATCH, description="possible", amount="-45.20",
                  match=_match({"description": "possible"})),
        _make_row(0, 5, ALREADY_IMPORTED, description="already", amount="-7.00"),
        _make_row(0, 6, REJECTED, description="cannot nine a", amount="-9.00",
                  reasons=("Missing account: X",)),
        _make_row(0, 7, REJECTED, description="cannot three", amount="-3.00",
                  reasons=("Missing account: X",)),
        _make_row(1, 0, REJECTED, description="cannot nine b", amount="-9.00",
                  reasons=("Missing account: X",)),
        _make_row(1, 1, READY, description="dropped four", amount="-4.00",
                  dropped=True),
        _make_row(1, 2, READY, description="dropped eight", amount="-8.00",
                  dropped=True),
    ]
    files = [
        _make_file(0, "a.pdf", rows_parsed=8, rows_on_document=8, shortfall=0),
        _make_file(1, "b.pdf", rows_parsed=3, rows_on_document=3, shortfall=0),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert _table_descriptions(dialog) == [
        # Cannot post: abs amount descending; equal 9.00 ties by (file, row).
        "cannot nine a",
        "cannot nine b",
        "cannot three",
        # Needs a check, Possible match, Already imported, Unverified, Ready.
        "needs",
        "possible",
        "already",
        "unverified",
        # Ready: equal 5.00 ties by (file_index, row_index).
        "ready A",
        "ready B",
        # Dropped last: abs amount descending.
        "dropped eight",
        "dropped four",
    ]
    assert _state_text(dialog, "cannot nine a").splitlines()[0] == "Cannot post"
    assert _state_text(dialog, "needs") == "Needs a check"
    assert _state_text(dialog, "possible") == "Possible match"
    assert _state_text(dialog, "already") == "Already imported"
    assert _state_text(dialog, "unverified") == "Unverified"
    assert _state_text(dialog, "ready A") == "Ready"
    assert _state_text(dialog, "dropped eight") == "Dropped"


def test_five_hundred_rows_construct():
    rows = [_make_row(0, i, READY, description=f"Row {i}", amount=f"-{i + 1}.00")
            for i in range(500)]
    data = _make_data(rows, files=[_make_file(
        0, "big.pdf", rows_parsed=500, rows_on_document=500, shortfall=0)])
    dialog = _dialog(data)

    assert dialog.rows_table.rowCount() == 500
    assert dialog.count_label.text() == "500 rows read · 500 ready"
    assert dialog.primary_button.text() == "Post 500 rows"
    assert len(dialog.accepted_keys()) == 500
    # Sorted by absolute amount descending: Row 499 (-500.00) first.
    assert dialog.rows_table.item(0, 3).text() == "Row 499"
    assert dialog.rows_table.item(499, 3).text() == "Row 0"


def test_footer_notices_for_possible_matches():
    always = "Posting does not mark rows as reviewed; posted rows still appear in Review."
    rows = [_make_row(0, 0, READY, description="ready")]
    dialog = _dialog(_make_data(rows))
    assert dialog.status_label.text() == always

    rows = [_make_row(0, 0, POSSIBLE_MATCH, description="p1",
                      match=_match({"description": "p1"}))]
    dialog = _dialog(_make_data(rows))
    assert dialog.status_label.text() == (
        "1 possible duplicate is decided after posting; declining it posts that row.\n"
        + always)

    rows = [_make_row(0, 0, POSSIBLE_MATCH, description="p1",
                      match=_match({"description": "p1"})),
            _make_row(0, 1, POSSIBLE_MATCH, description="p2",
                      match=_match({"description": "p2"}))]
    dialog = _dialog(_make_data(rows))
    assert dialog.status_label.text() == (
        "2 possible duplicates are decided after posting; declining one posts that row.\n"
        + always)


def test_set_dark_mode():
    rows = [_make_row(0, 0, READY, description="ready")]
    dialog = _dialog(_make_data(rows))
    assert dialog.is_dark_mode is False
    assert dialog.styleSheet() == ""

    dialog.set_dark_mode(True)
    assert dialog.is_dark_mode is True
    assert dialog.styleSheet() != ""

    dialog.set_dark_mode(False)
    assert dialog.is_dark_mode is False
    assert dialog.styleSheet() == ""

    dark = _dialog(_make_data(rows), is_dark=True)
    assert dark.is_dark_mode is True
    assert dark.styleSheet() != ""


def test_row_display_helpers(tmp_path):
    ledger = _fresh(tmp_path / "helpers.db")       # CAD base currency
    outflow = _make_row(0, 0, READY, tx=_tx("Shop", "-20.00"))
    inflow = _make_row(0, 1, READY, tx=_tx("Payroll", "15.00"))

    # The helpers accept a staged row or its plain tx dict.
    assert row_account_label(outflow) == "Groceries / Checking Account"
    assert row_account_label(inflow) == "Uncategorized Income / Checking Account"
    assert row_account_label(_tx("Shop", "-20.00")) == "Groceries / Checking Account"
    # The signed amount comes from tx["amount"], never from the lines: a
    # positive amount on outflow-shaped lines still renders with a plus.
    positive_on_outflow_lines = _make_row(0, 2, READY, tx={
        "amount": D("15.00"),
        "lines": [("Groceries", D("15.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("15.00"))],
    })
    assert row_signed_amount(outflow, ledger) == "-$20.00"
    assert row_signed_amount(inflow, ledger) == "+$15.00"
    assert row_signed_amount(positive_on_outflow_lines, ledger) == "+$15.00"
    assert row_signed_amount(_tx("Shop", "-20.00"), ledger) == "-$20.00"
    # An unreadable amount is shown raw, not guessed from the lines.
    unreadable = _make_row(0, 3, REJECTED, tx=_tx("Mystery", "-20.00"))
    unreadable.tx["amount"] = "abc"
    assert row_signed_amount(unreadable, ledger) == "abc"
    assert row_signed_amount(unreadable.tx, ledger) == "abc"

    # Valid dates display normalised; unreadable ones show the raw text.
    assert row_date_text(_make_row(tx=_tx("a", "-1.00", date="05 Nov 2025"))) == "2025-11-05"
    assert row_date_text(_make_row(tx=_tx("b", "-1.00", date="2026-01-05"))) == "2026-01-05"
    assert row_date_text(_make_row(tx=_tx("c", "-1.00", date="05/01/2026"))) == "05/01/2026"
    assert row_date_text(_make_row(tx=_tx("d", "-1.00", date=None))) == ""


def test_row_account_label_is_derived_from_the_lines(tmp_path):
    """The category side comes from the row's lines, never from category_account
    metadata; contra_account is only the contra side."""
    ledger = _fresh(tmp_path / "labels.db")

    # 1) Plain outflow with NO category_account metadata: the line other than
    #    the contra account supplies the category side.
    plain = {
        "date": "2026-01-05", "description": "Shop", "amount": D("20.00"),
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
        "contra_account": "Checking Account",
    }
    assert "category_account" not in plain
    assert row_account_label(plain) == "Groceries / Checking Account"

    # 2) Income / two-line shape: the contra (Checking Account) is the first
    #    line; the income account is the category side.
    income = {
        "date": "2026-01-05", "description": "Payroll", "amount": D("15.00"),
        "lines": [("Checking Account", D("15.00"), D("0.00")),
                  ("Uncategorized Income", D("0.00"), D("15.00"))],
        "contra_account": "Checking Account",
    }
    assert "category_account" not in income
    assert row_account_label(income) == "Uncategorized Income / Checking Account"

    # 3) Multi-category row: every line account other than the contra, in line
    #    order, joined by ", ".
    split = {
        "date": "2026-01-05", "description": "Split", "amount": D("10.00"),
        "lines": [("Groceries", D("6.00"), D("0.00")),
                  ("Uncategorized Expense", D("4.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("10.00"))],
        "contra_account": "Checking Account",
    }
    assert "category_account" not in split
    assert row_account_label(split) == (
        "Groceries, Uncategorized Expense / Checking Account")

    # 4) No contra_account metadata at all: for the two-line shape the first
    #    line is the category and the last line is the contra.
    no_meta = {
        "date": "2026-01-05", "description": "Shop", "amount": D("20.00"),
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
    }
    assert "contra_account" not in no_meta
    assert row_account_label(no_meta) == "Groceries / Checking Account"

    # 5) Fallbacks: no category side -> the contra account alone; a single-line
    #    row with no metadata -> that account alone; nothing usable -> "".
    contra_only = {
        "contra_account": "Checking Account",
        "lines": [("Checking Account", D("20.00"), D("0.00"))],
    }
    assert row_account_label(contra_only) == "Checking Account"
    assert row_account_label(
        {"lines": [("Groceries", D("20.00"), D("0.00"))]}) == "Groceries"
    assert row_account_label({}) == ""
    assert row_account_label("not a dict") == ""

    # 6) category_account metadata is never read: the lines win even when the
    #    metadata disagrees.
    conflicting = {
        "category_account": "Wrong Category",
        "contra_account": "Checking Account",
        "lines": [("Groceries", D("20.00"), D("0.00")),
                  ("Checking Account", D("0.00"), D("20.00"))],
    }
    assert row_account_label(conflicting) == "Groceries / Checking Account"

    # 7) The dialog's Account/Category column uses the same lines-derived label
    #    for a row that has no category_account metadata.
    dialog = _dialog(_make_data([_make_row(0, 0, READY, tx=plain)]), ledger=ledger)
    assert dialog.rows_table.item(_table_row(dialog, "Shop"), 4).text() == (
        "Groceries / Checking Account")

    # 8) And a multi-category row renders its joined category side in the table.
    dialog = _dialog(_make_data([_make_row(0, 0, READY, tx=split)]), ledger=ledger)
    assert dialog.rows_table.item(_table_row(dialog, "Split"), 4).text() == (
        "Groceries, Uncategorized Expense / Checking Account")


def test_row_signed_amount_uses_the_ledger_base_currency(tmp_path):
    from types import SimpleNamespace

    gbp = _fresh(tmp_path / "gbp_helper.db")
    ok, message = gbp.set_base_currency("GBP")
    assert ok, message
    jpy = _fresh(tmp_path / "jpy_helper.db")
    ok, message = jpy.set_base_currency("JPY")
    assert ok, message

    row = _make_row(0, 0, READY, tx=_tx("Shop", "-20.00"))
    tx = _tx("Shop", "-20.00")

    # GBP: the ledger's base currency drives the symbol, not the default "$".
    assert row_signed_amount(row, gbp) == "-\u00a320.00"
    assert row_signed_amount(tx, gbp) == "-\u00a320.00"
    # JPY is a zero-decimal currency: no ".00" is appended; the rounded yen
    # amount is shown with a sign.
    assert row_signed_amount(row, jpy) == "-\u00a520"
    # A ledger-like object carrying only base_currency works too.
    assert row_signed_amount(row, SimpleNamespace(base_currency="GBP")) == "-\u00a320.00"
    # No ledger keeps the default dollar look.
    assert row_signed_amount(row) == "-$20.00"


def test_dialog_amount_column_uses_the_ledger_base_currency(tmp_path):
    # GBP ledger: "-£20.00" / "+£15.00", never the default "-$20.00".
    gbp = _fresh(tmp_path / "gbp_dialog.db")
    ok, message = gbp.set_base_currency("GBP")
    assert ok, message
    rows = [
        _make_row(0, 0, READY, description="Shop", amount="-20.00"),
        _make_row(0, 1, READY, description="Payroll", amount="15.00"),
    ]
    dialog = _dialog(_make_data(rows), ledger=gbp)
    shop = dialog.rows_table.item(_table_row(dialog, "Shop"), 5).text()
    payroll = dialog.rows_table.item(_table_row(dialog, "Payroll"), 5).text()
    assert shop == "-\u00a320.00"
    assert payroll == "+\u00a315.00"
    assert "$" not in shop and "$" not in payroll

    # JPY (zero-decimal) ledger: no two-decimal suffix; the column is in yen.
    jpy = _fresh(tmp_path / "jpy_dialog.db")
    ok, message = jpy.set_base_currency("JPY")
    assert ok, message
    rows = [
        _make_row(0, 0, READY, description="Shop", amount="-2000.00"),
        _make_row(0, 1, READY, description="Payroll", amount="1500.00"),
    ]
    dialog = _dialog(_make_data(rows), ledger=jpy)
    shop = dialog.rows_table.item(_table_row(dialog, "Shop"), 5).text()
    payroll = dialog.rows_table.item(_table_row(dialog, "Payroll"), 5).text()
    assert shop == "-\u00a52,000", shop
    assert payroll == "+\u00a51,500", payroll
    assert "." not in shop and "." not in payroll
    assert "$" not in shop and "$" not in payroll


# ===========================================================================
# WorksheetRowEditDialog: the edit field contract
# ===========================================================================

def _edit_row(description="Shop", amount="-20.00", date="2026-01-05",
              state=READY, reasons=(), **tx_extra):
    tx = _tx(description, amount, date=date, **tx_extra)
    return _make_row(0, 0, state, description=description, tx=tx, reasons=reasons)


def _chain_file():
    return FileRecord(0, "a.pdf", "a" * 64, None, 1, 1, 0, 0, "balance_chain")


def test_edit_dialog_layout_and_prefill(tmp_path):
    gl = _fresh(tmp_path / "edit_prefill.db")
    row = _edit_row("Bad date", "-9.00", date="05/01/2026", state=REJECTED,
                    reasons=("Date could not be read: '05/01/2026'",),
                    balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())

    assert dialog.windowTitle() == "Edit row"
    assert dialog.date_label.text() == "Date (YYYY-MM-DD)"
    assert dialog.description_label.text() == "Description"
    assert dialog.amount_label.text() == "Amount"
    assert dialog.apply_button.text() == "Apply"
    assert dialog.cancel_button.text() == "Cancel"
    assert dialog.date_edit.text() == "05/01/2026"
    assert dialog.description_edit.text() == "Bad date"
    assert dialog.amount_edit.text() == "9.00"      # positive magnitude
    assert dialog.amount_edit.isReadOnly() is False
    assert dialog.edited_tx is None

    # A valid statement date prefills as YYYY-MM-DD; a Tangerine "05 Nov 2025"
    # prefills normalised so a description-only edit keeps the date valid.
    tangerine = _edit_row("Coffee", "-5.00", date="05 Nov 2025")
    dlg = WorksheetRowEditDialog(None, tangerine, gl, file=_chain_file())
    assert dlg.date_edit.text() == "2025-11-05"


def test_edit_dialog_rejects_bad_dates(tmp_path):
    gl = _fresh(tmp_path / "edit_dates.db")
    for bad in ("2026-1-5", "Jan 5", "01-05", "2026-13-01", "2026-02-30",
                "", "2026/01/05"):
        row = _edit_row("Bad date", "-9.00", date="05/01/2026", state=REJECTED,
                        reasons=("Date could not be read: '05/01/2026'",),
                        balance_check="ok")
        dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
        dialog.date_edit.setText(bad)
        dialog.apply_button.click()
        assert dialog.result() != ACCEPTED, bad
        assert dialog.edited_tx is None, bad
        assert dialog.error_label.text() == "Enter a date as YYYY-MM-DD.", bad

    # A valid YYYY-MM-DD date is accepted and keeps balance_check.
    row = _edit_row("Bad date", "-9.00", date="05/01/2026", state=REJECTED,
                    reasons=("Date could not be read: '05/01/2026'",),
                    balance_check="ok")
    original_id = row.imported_id
    original_parsed = dict(row.parsed_tx)
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.date_edit.setText("2026-01-05")
    dialog.apply_button.click()

    assert dialog.result() == ACCEPTED
    edited = dialog.edited_tx
    assert edited is not None
    assert edited["date"] == "2026-01-05"
    assert edited["balance_check"] == "ok"
    assert edited["amount"] == D("-9.00")
    assert edited["description"] == "Bad date"
    assert edited["imported_id"] == original_id
    assert row.tx["date"] == "05/01/2026"          # the row itself is untouched
    assert row.parsed_tx == original_parsed


def test_edit_dialog_rejects_empty_descriptions_and_keeps_balance_check(tmp_path):
    gl = _fresh(tmp_path / "edit_desc.db")
    for bad in ("", "   "):
        row = _edit_row("Shop", "-20.00", state=READY, balance_check="ok")
        dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
        dialog.description_edit.setText(bad)
        dialog.apply_button.click()
        assert dialog.result() != ACCEPTED, repr(bad)
        assert dialog.edited_tx is None
        assert dialog.error_label.text() == "Description cannot be empty."

    row = _edit_row("Shop", "-20.00", state=READY, balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.description_edit.setText("  Renamed Shop  ")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    edited = dialog.edited_tx
    assert edited["description"] == "Renamed Shop"
    assert edited["date"] == "2026-01-05"
    assert edited["balance_check"] == "ok"       # a description edit keeps it
    assert edited["amount"] == D("-20.00")
    assert edited["imported_id"] == row.imported_id


def test_edit_dialog_amount_magnitude_sign_and_error(tmp_path):
    gl = _fresh(tmp_path / "edit_amount.db")

    for bad in ("abc", "0", "-5", "", "1.2.3"):
        row = _edit_row("Shop", "-20.00", state=READY, balance_check="ok")
        dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
        assert dialog.amount_edit.text() == "20.00"
        dialog.amount_edit.setText(bad)
        dialog.apply_button.click()
        assert dialog.result() != ACCEPTED, repr(bad)
        assert dialog.edited_tx is None, repr(bad)
        # parse_amount's own ValueError message is replaced by the fixed copy.
        assert dialog.error_label.text() == "Enter an amount like 20.00.", repr(bad)

    # Outflow: the sign is preserved; lines rebuilt; balance_check cleared.
    row = _edit_row("Shop", "-20.00", state=READY, balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.amount_edit.setText("25.00")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    edited = dialog.edited_tx
    assert edited["amount"] == D("-25.00")
    assert edited["lines"] == [
        ("Groceries", D("25.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("25.00")),
    ]
    assert "balance_check" not in edited
    assert edited["imported_id"] == row.imported_id
    assert edited["date"] == "2026-01-05"
    assert edited["description"] == "Shop"

    # Inflow: the positive sign is preserved; lines keep the same accounts and
    # direction (Checking debited, income credited).
    row = _edit_row("Payroll", "100.00", state=READY, balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    assert dialog.amount_edit.text() == "100.00"
    dialog.amount_edit.setText("50.00")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    edited = dialog.edited_tx
    assert edited["amount"] == D("50.00")
    assert edited["direction"] == "inflow"
    assert edited["lines"] == [
        ("Checking Account", D("50.00"), D("0.00")),
        ("Uncategorized Income", D("0.00"), D("50.00")),
    ]
    assert "balance_check" not in edited

    # The amount field is a user-style magnitude: commas and a dollar sign work.
    row = _edit_row("Rent", "-1000.00", state=READY, balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.amount_edit.setText("$1,234.50")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.edited_tx["amount"] == D("-1234.50")


def test_edit_dialog_unchanged_amount_keeps_balance_check(tmp_path):
    gl = _fresh(tmp_path / "edit_same.db")
    row = _edit_row("Shop", "-20.00", state=READY, balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    # Same magnitude written differently ("20" == 20.00): the amount did not
    # change, so balance_check stays and the row keeps its Ready coverage.
    dialog.amount_edit.setText("20")
    dialog.description_edit.setText("Shop renamed")
    dialog.apply_button.click()

    assert dialog.result() == ACCEPTED
    edited = dialog.edited_tx
    assert edited["amount"] == D("-20.00")
    assert edited["balance_check"] == "ok"
    assert edited["description"] == "Shop renamed"
    assert edited["lines"] == row.tx["lines"]


def test_edit_dialog_unreadable_amount_uses_direction(tmp_path):
    gl = _fresh(tmp_path / "edit_unreadable.db")
    base = _tx("Mystery", "-20.00")
    base["amount"] = "abc"
    base["direction"] = "outflow"
    row = _make_row(0, 0, REJECTED, description="Mystery", tx=base,
                    reasons=("Amount could not be read: 'abc'",))
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    assert dialog.amount_edit.text() == ""      # unreadable amount prefills empty
    dialog.amount_edit.setText("30.00")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.edited_tx["amount"] == D("-30.00")
    assert dialog.edited_tx["lines"] == [
        ("Groceries", D("30.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("30.00")),
    ]

    # Inflow direction: positive despite the unreadable parsed amount.
    inflow = _tx("Mystery inflow", "20.00")
    inflow["amount"] = "abc"
    inflow["direction"] = "inflow"
    row = _make_row(0, 1, REJECTED, description="Mystery inflow", tx=inflow,
                    reasons=("Amount could not be read: 'abc'",))
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.amount_edit.setText("30.00")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.edited_tx["amount"] == D("30.00")
    assert dialog.edited_tx["lines"] == [
        ("Checking Account", D("30.00"), D("0.00")),
        ("Uncategorized Income", D("0.00"), D("30.00")),
    ]

    # No direction at all: the default sign is outflow (negative).
    no_direction = dict(base)
    no_direction.pop("direction")
    row = _make_row(0, 2, REJECTED, description="Mystery", tx=no_direction,
                    reasons=("Amount could not be read: 'abc'",))
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.amount_edit.setText("30.00")
    dialog.apply_button.click()
    assert dialog.result() == ACCEPTED
    assert dialog.edited_tx["amount"] == D("-30.00")


def test_edit_dialog_multiline_row_allows_date_and_description_only(tmp_path):
    gl = _fresh(tmp_path / "edit_multiline.db")
    tx = {
        "date": "2026-01-05", "description": "Split purchase",
        "amount": D("-10.00"), "balance_check": "ok", "direction": "outflow",
        "category_account": "Groceries", "contra_account": "Checking Account",
        "lines": [
            ("Groceries", D("6.00"), D("0.00")),
            ("Uncategorized Expense", D("4.00"), D("0.00")),
            ("Checking Account", D("0.00"), D("10.00")),
        ],
    }
    row = _make_row(0, 0, READY, description="Split purchase", tx=tx)
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())

    assert dialog.amount_edit.isReadOnly() is True
    dialog.amount_edit.setText("99.00")       # a read-only field ignores the user
    dialog.description_edit.setText("Split renamed")
    dialog.date_edit.setText("2026-01-06")
    dialog.apply_button.click()

    assert dialog.result() == ACCEPTED
    edited = dialog.edited_tx
    assert edited["description"] == "Split renamed"
    assert edited["date"] == "2026-01-06"
    assert edited["amount"] == D("-10.00")
    assert edited["lines"] == tx["lines"]
    assert edited["balance_check"] == "ok"


def test_edit_dialog_cancel_returns_none_and_dark_mode(tmp_path):
    gl = _fresh(tmp_path / "edit_cancel.db")
    row = _edit_row("Shop", "-20.00", state=READY, balance_check="ok")
    dialog = WorksheetRowEditDialog(None, row, gl, file=_chain_file())
    dialog.description_edit.setText("Not applied")
    dialog.cancel_button.click()
    assert dialog.result() == REJECTED_DIALOG
    assert dialog.edited_tx is None
    assert row.tx["description"] == "Shop"

    dark = WorksheetRowEditDialog(None, row, gl, file=_chain_file(), is_dark=True)
    assert dark.is_dark_mode is True
    assert dark.styleSheet() != ""
    dark.set_dark_mode(False)
    assert dark.is_dark_mode is False


# ===========================================================================
# Edit handoff: the main dialog re-validates and updates state/checks/copy
# ===========================================================================

class _FakeEditDialog:
    calls = []
    next_tx = None
    next_result = ACCEPTED

    def __init__(self, parent, row, ledger, file=None, is_dark=False):
        type(self).calls.append({
            "parent": parent, "row": row, "ledger": ledger,
            "file": file, "is_dark": is_dark,
        })
        self.edited_tx = type(self).next_tx

    def exec(self):
        return type(self).next_result


def _install_edit_dialog(monkeypatch, tx=None, result=ACCEPTED):
    _FakeEditDialog.calls = []
    _FakeEditDialog.next_tx = tx
    _FakeEditDialog.next_result = result
    monkeypatch.setattr(
        import_worksheet_dialog, "WorksheetRowEditDialog", _FakeEditDialog)
    return _FakeEditDialog


def test_edit_handoff_bad_date_becomes_ready_and_checked(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "handoff_date.db")
    rows = [
        _make_row(0, 0, READY, description="Good row", amount="-5.00",
                  tx=_tx("Good row", "-5.00", balance_check="ok")),
        _make_row(0, 1, REJECTED, description="Bad date row", amount="-9.00",
                  tx=_tx("Bad date row", "-9.00", date="05/01/2026",
                         balance_check="ok"),
                  reasons=("Date could not be read: '05/01/2026'",)),
    ]
    files = [_make_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)

    bad = _staged(dialog, "Bad date row")
    original_id = bad.imported_id
    original_parsed = dict(bad.parsed_tx)
    fixed = dict(bad.tx)
    fixed["date"] = "2026-01-05"
    fake = _install_edit_dialog(monkeypatch, tx=fixed)

    assert dialog.count_label.text() == "2 rows read · 1 ready · 1 cannot be posted"
    assert dialog.accepted_keys() == ["0:0"]
    assert dialog.primary_button.text() == "Post 1 row"

    _select(dialog, "Bad date row")
    assert dialog.edit_button.isEnabled()
    dialog.edit_button.click()

    assert len(fake.calls) == 1
    assert fake.calls[0]["row"] is bad
    assert fake.calls[0]["ledger"] is gl
    assert fake.calls[0]["file"] is files[0]
    assert fake.calls[0]["is_dark"] is False

    assert bad.tx is fixed
    assert bad.state == READY
    assert bad.reasons == ()
    assert bad.edited is True
    # The id, row_key and parsed row never change on an edit.
    assert bad.imported_id == original_id
    assert bad.row_key == "0:1"
    assert bad.parsed_tx == original_parsed
    assert bad.parsed_tx["date"] == "05/01/2026"

    # The edited row is checked (Ready) and joins the accepted keys.
    assert _check_state(dialog, "Bad date row") is True
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.count_label.text() == "2 rows read · 2 ready"
    assert dialog.coverage_label.text() == "Balance check passed for all 2 rows."
    assert dialog.census_label.text() == "2 of 2 rows on the document were read."
    assert dialog.primary_button.text() == "Post 2 rows"
    assert _state_text(dialog, "Bad date row") == "Ready"


def test_edit_handoff_amount_edit_becomes_unverified_and_updates_coverage(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "handoff_amount.db")
    rows = [
        _make_row(0, 0, READY, description="Ready row", amount="-5.00",
                  tx=_tx("Ready row", "-5.00", balance_check="ok")),
        _make_row(0, 1, READY, description="Edited row", amount="-9.00",
                  tx=_tx("Edited row", "-9.00", balance_check="ok")),
    ]
    files = [_make_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.coverage_label.text() == "Balance check passed for all 2 rows."

    target = _staged(dialog, "Edited row")
    edited = apply_amount_edit(target.tx, D("25.00"))
    _install_edit_dialog(monkeypatch, tx=edited)

    _select(dialog, "Edited row")
    dialog.edit_button.click()

    assert target.state == UNVERIFIED
    assert target.reasons == ()
    assert target.edited is True
    assert target.tx is edited
    assert target.tx["amount"] == D("-25.00")
    assert "balance_check" not in target.tx
    assert target.imported_id == "id-0-1"

    # An amount edit clears balance_check, so the row is no longer proven; it
    # is still checked and still postable.
    assert _check_state(dialog, "Edited row") is True
    assert dialog.count_label.text() == "2 rows read · 1 ready · 1 unverified"
    assert dialog.coverage_label.text() == "Balance check passed for 1 of 2 rows."
    assert dialog.primary_button.text() == "Post 2 rows"
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert _state_text(dialog, "Edited row") == "Unverified"


def test_edit_handoff_needs_check_stays_unchecked_but_amount_edit_checks_it(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "handoff_needs.db")
    rows = [
        _make_row(0, 0, NEEDS_CHECK, description="Mismatch row", amount="-7.00",
                  tx=_tx("Mismatch row", "-7.00", balance_check="mismatch")),
        _make_row(0, 1, READY, description="Ready row", amount="-5.00",
                  tx=_tx("Ready row", "-5.00", balance_check="ok")),
    ]
    files = [_make_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)

    target = _staged(dialog, "Mismatch row")
    assert _check_state(dialog, "Mismatch row") is False
    assert dialog.accepted_keys() == ["0:1"]
    assert dialog.primary_button.text() == "Post 1 row"

    # A description-only edit keeps balance_check == "mismatch": the row stays
    # Needs a check and stays unchecked.
    renamed = dict(target.tx)
    renamed["description"] = "Mismatch renamed"
    _install_edit_dialog(monkeypatch, tx=renamed)
    _select(dialog, "Mismatch row")
    dialog.edit_button.click()

    assert target.state == NEEDS_CHECK
    assert target.tx["description"] == "Mismatch renamed"
    assert target.tx["balance_check"] == "mismatch"
    assert target.edited is True
    assert _check_state(dialog, "Mismatch renamed") is False
    assert dialog.accepted_keys() == ["0:1"]
    assert dialog.primary_button.text() == "Post 1 row"
    assert _state_text(dialog, "Mismatch renamed") == "Needs a check"

    # An amount edit clears balance_check -> Unverified, which is checked.
    edited = apply_amount_edit(target.tx, D("12.00"))
    _install_edit_dialog(monkeypatch, tx=edited)
    _select(dialog, "Mismatch renamed")
    dialog.edit_button.click()

    assert target.state == UNVERIFIED
    assert "balance_check" not in target.tx
    assert _check_state(dialog, "Mismatch renamed") is True
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.primary_button.text() == "Post 2 rows"
    assert dialog.coverage_label.text() == "Balance check passed for 1 of 2 rows."


def test_edit_handoff_dropped_row_stays_dropped_and_unchecked(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "handoff_dropped.db")
    rows = [
        _make_row(0, 0, READY, description="Dropped row", amount="-9.00",
                  tx=_tx("Dropped row", "-9.00", balance_check="ok"),
                  dropped=True),
        _make_row(0, 1, READY, description="Ready row", amount="-5.00",
                  tx=_tx("Ready row", "-5.00", balance_check="ok")),
    ]
    files = [_make_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)]
    dialog = _dialog(_make_data(rows, files=files), ledger=gl)
    target = _staged(dialog, "Dropped row")
    fixed = dict(target.tx)
    fixed["description"] = "Dropped renamed"
    _install_edit_dialog(monkeypatch, tx=fixed)

    assert dialog.accepted_keys() == ["0:1"]
    _select(dialog, "Dropped row")
    dialog.edit_button.click()

    assert target.dropped is True
    assert target.state == READY
    assert target.tx["description"] == "Dropped renamed"
    assert target.edited is True
    # Not dropped rows are checked; a dropped row stays unchecked even when
    # its new state is Ready.
    assert _check_state(dialog, "Dropped renamed") is False
    assert dialog.accepted_keys() == ["0:1"]
    assert dialog.count_label.text() == "2 rows read · 1 ready · 1 dropped"
    assert dialog.primary_button.text() == "Post 1 row"


def test_edit_handoff_rejected_edit_dialog_leaves_the_row_unchanged(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "handoff_cancel.db")
    rows = [_make_row(0, 0, READY, description="Ready row", amount="-5.00",
                      tx=_tx("Ready row", "-5.00", balance_check="ok"))]
    data = _make_data(rows, files=[_make_file(
        0, "a.pdf", rows_parsed=1, rows_on_document=1, shortfall=0)])
    dialog = _dialog(data, ledger=gl)
    target = _staged(dialog, "Ready row")
    original_tx = dict(target.tx)
    _install_edit_dialog(monkeypatch, tx={"date": "2026-01-06"},
                         result=REJECTED_DIALOG)

    _select(dialog, "Ready row")
    dialog.edit_button.click()

    assert target.tx == original_tx
    assert target.state == READY
    assert target.edited is False
    assert _check_state(dialog, "Ready row") is True
    assert dialog.accepted_keys() == ["0:0"]


def test_edit_handoff_passes_dark_mode_and_file(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "handoff_dark.db")
    rows = [_make_row(0, 0, READY, description="Ready row", amount="-5.00",
                      tx=_tx("Ready row", "-5.00", balance_check="ok"))]
    files = [_make_file(0, "a.pdf", rows_parsed=1, rows_on_document=1, shortfall=0)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl, is_dark=True)
    target = _staged(dialog, "Ready row")
    edited = dict(target.tx)
    edited["description"] = "Renamed"
    fake = _install_edit_dialog(monkeypatch, tx=edited)

    _select(dialog, "Ready row")
    dialog.edit_button.click()

    assert len(fake.calls) == 1
    assert fake.calls[0]["is_dark"] is True
    assert fake.calls[0]["file"] is files[0]
    assert fake.calls[0]["parent"] is dialog
    assert target.tx["description"] == "Renamed"


def test_drop_recomputes_verdict_coverage_census_and_primary():
    rows = [
        _make_row(0, 0, READY, description="ready a", amount="-5.00"),
        _make_row(0, 1, READY, description="ready b", amount="-6.00"),
        _make_row(0, 2, READY, description="ready c", amount="-7.00"),
    ]
    files = [_make_file(0, "a.pdf", rows_parsed=3, rows_on_document=3,
                        lines_skipped=0, shortfall=0)]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.count_label.text() == "3 rows read · 3 ready"
    assert dialog.coverage_label.text() == "Balance check passed for all 3 rows."
    assert dialog.census_label.text() == "3 of 3 rows on the document were read."
    assert dialog.primary_button.text() == "Post 3 rows"

    _select(dialog, "ready b")
    dialog.drop_button.click()

    assert dialog.count_label.text() == "3 rows read · 2 ready · 1 dropped"
    # Proven and denominator both exclude the dropped row.
    assert dialog.coverage_label.text() == "Balance check passed for all 2 rows."
    # Census is about the document parse, not the dropped flag.
    assert dialog.census_label.text() == "3 of 3 rows on the document were read."
    assert dialog.primary_button.text() == "Post 2 rows"
    assert dialog.accepted_keys() == ["0:0", "0:2"]


# ===========================================================================
# Local AI Slice 2b-1: statement-total coverage, recompute on every
# edit/drop/un-drop/Select all, and the tick-to-restore path
# ===========================================================================

COVERAGE_MATCHED_3 = (
    "Statement total matched all 3 rows. The total checks the sum only; "
    "rows are unverified."
)
COVERAGE_MISMATCH = (
    "Statement total did not match the rows read; nothing from the affected "
    "file can be posted."
)
COVERAGE_UNCHECKABLE = (
    "Statement total could not be checked because a row could not be read; "
    "nothing from the affected file can be posted."
)
TOTAL_MISMATCH_121 = (
    "Statement total does not match the rows read: printed 121.00, "
    "rows sum to 120.00."
)
TOTAL_UNCHECKABLE = (
    "Statement total could not be checked: a row could not be read."
)


def _charge_tx(description="COFFEE SHOP", amount="20.00", date="2025-11-05",
               **extra):
    """A credit-card charge row: positive amount, outflow, contra Credit Card.

    ``validate_after_edit`` accepts it against a CAD ledger; a printed
    purchase total is the sum of these positive amounts.
    """
    value = abs(D(str(amount)))
    tx = {
        "date": date,
        "description": description,
        "amount": value,
        "lines": [("Groceries", value, D("0.00")),
                  ("Credit Card", D("0.00"), value)],
        "contra_account": "Credit Card",
        "category_account": "Groceries",
        "direction": "outflow",
    }
    tx.update(extra)
    return tx


def _total_row(file_index=0, row_index=0, description="Row", amount="20.00",
               state=UNVERIFIED, dropped=False, date="2025-11-05", reasons=(),
               total_rejected=False, **extra):
    tx = _charge_tx(description, amount, date=date, **extra)
    row = _make_row(
        file_index, row_index, state, description=description, amount=amount,
        tx=tx, dropped=dropped, reasons=reasons)
    row.total_rejected = total_rejected
    return row


def _total_file(file_index=0, name=None, declared="120.00", rows_total=None,
                ok=True, rows_parsed=3, rows_on_document=None):
    name = name or ("a.pdf" if file_index == 0 else f"file{file_index}.pdf")
    if rows_total is None:
        rows_total = declared
    return _make_file(
        file_index, name, rows_parsed=rows_parsed,
        rows_on_document=(rows_parsed if rows_on_document is None
                          else rows_on_document),
        shortfall=0, oracle="statement_total",
        declared_total=None if declared is None else D(str(declared)),
        rows_total=None if rows_total is None else D(str(rows_total)),
        statement_total_ok=ok)


def _three_total_rows():
    specs = [
        ("COFFEE SHOP", "20.00", "2025-11-05"),
        ("GROCERY STORE", "30.00", "2025-11-08"),
        ("TRANSIT PASS", "70.00", "2025-11-12"),
    ]
    return [
        _total_row(0, index, description, amount, date=date)
        for index, (description, amount, date) in enumerate(specs)
    ]


def _rejected_total_rows(reason, amounts=("20.00", "30.00", "70.00")):
    specs = [
        ("COFFEE SHOP", amounts[0], "2025-11-05"),
        ("GROCERY STORE", amounts[1], "2025-11-08"),
        ("TRANSIT PASS", amounts[2], "2025-11-12"),
    ]
    return [
        _total_row(0, index, description, amount, state=REJECTED, date=date,
                   reasons=(reason,), total_rejected=True)
        for index, (description, amount, date) in enumerate(specs)
    ]


# --- coverage copy ---------------------------------------------------------

def test_statement_total_matched_single_file_coverage_and_defaults():
    rows = _three_total_rows()
    files = [_total_file(0, "card.pdf", declared="120.00", rows_total="120.00")]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text() == COVERAGE_MATCHED_3
    assert dialog.count_label.text() == "3 rows read · 3 unverified"
    # Rows stay Unverified and are checked by default.
    assert all(_check_state(dialog, d) for d in
               ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"))
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]
    assert dialog.primary_button.text() == "Post 3 rows"
    assert dialog.primary_button.isEnabled()


def test_statement_total_mismatch_single_file_coverage_refuses_the_file():
    rows = _rejected_total_rows(TOTAL_MISMATCH_121)
    files = [_total_file(0, "card.pdf", declared="121.00", rows_total="120.00",
                         ok=False)]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.count_label.text() == "3 rows read · 3 cannot be posted"
    assert _state_text(dialog, "COFFEE SHOP") == f"Cannot post\n{TOTAL_MISMATCH_121}"
    assert not any(_check_state(dialog, d) for d in
                   ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"))
    assert dialog.accepted_keys() == []
    assert dialog.primary_button.text() == "Done"
    assert dialog.primary_button.isEnabled()


def test_statement_total_uncheckable_single_file_coverage():
    good = _total_row(0, 0, "GOOD ROW", "20.00", state=REJECTED,
                      reasons=(TOTAL_UNCHECKABLE,), total_rejected=True)
    bad = _total_row(0, 1, "BAD ROW", "10.00", state=REJECTED,
                     reasons=("Amount could not be read: 'not-a-number'",))
    bad.tx["amount"] = "not-a-number"
    rows = [good, bad]
    files = [_total_file(0, "card.pdf", declared="30.00", rows_total="20.00",
                         ok=False, rows_parsed=2)]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text() == COVERAGE_UNCHECKABLE
    assert dialog.count_label.text() == "2 rows read · 2 cannot be posted"
    # The own-rule failure keeps its own reason; only the postable row carries
    # the total-uncheckable reason.
    assert _state_text(dialog, "GOOD ROW") == f"Cannot post\n{TOTAL_UNCHECKABLE}"
    assert _state_text(dialog, "BAD ROW") == (
        "Cannot post\nAmount could not be read: 'not-a-number'")
    assert dialog.accepted_keys() == []
    assert dialog.primary_button.text() == "Done"


def test_statement_total_multi_file_all_matched_aggregate_and_clauses():
    rows = [
        _total_row(0, 0, "A COFFEE", "20.00"),
        _total_row(0, 1, "A GROCERY", "30.00"),
        _total_row(1, 0, "B TRANSIT", "70.00"),
    ]
    files = [
        _total_file(0, "a.pdf", declared="50.00", rows_total="50.00",
                    rows_parsed=2),
        _total_file(1, "b.pdf", declared="70.00", rows_total="70.00",
                    rows_parsed=1),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text().splitlines() == [
        "Statement total matched all 3 rows. The total checks the sum only; "
        "rows are unverified.",
        "a.pdf: statement total matched all 2 rows (sum only; rows are unverified)",
        "b.pdf: statement total matched all 1 rows (sum only; rows are unverified)",
    ]
    assert dialog.accepted_keys() == ["0:0", "0:1", "1:0"]
    assert dialog.primary_button.text() == "Post 3 rows"


def test_statement_total_multi_file_matched_plus_mismatch_clauses():
    rows = [
        _total_row(0, 0, "A COFFEE", "20.00"),
        _total_row(0, 1, "A GROCERY", "30.00"),
        _total_row(1, 0, "B COFFEE", "20.00", state=REJECTED,
                   reasons=(TOTAL_MISMATCH_121,), total_rejected=True),
        _total_row(1, 1, "B GROCERY", "30.00", state=REJECTED,
                   reasons=(TOTAL_MISMATCH_121,), total_rejected=True),
        _total_row(1, 2, "B TRANSIT", "70.00", state=REJECTED,
                   reasons=(TOTAL_MISMATCH_121,), total_rejected=True),
    ]
    files = [
        _total_file(0, "a.pdf", declared="50.00", rows_total="50.00",
                    rows_parsed=2),
        _total_file(1, "b.pdf", declared="121.00", rows_total="120.00",
                    ok=False, rows_parsed=3),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text().splitlines() == [
        COVERAGE_MISMATCH,
        "a.pdf: statement total matched all 2 rows (sum only; rows are unverified)",
        "b.pdf: statement total did not match the rows read "
        "(printed 121.00, rows sum to 120.00)",
    ]
    # Only the matched file's rows are checked/postable.
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.primary_button.text() == "Post 2 rows"


def test_statement_total_multi_file_mismatch_and_uncheckable_clauses():
    b_bad = _total_row(1, 1, "B BAD", "10.00", state=REJECTED,
                       reasons=("Amount could not be read: 'not-a-number'",))
    b_bad.tx["amount"] = "not-a-number"
    rows = [
        _total_row(0, 0, "A COFFEE", "20.00", state=REJECTED,
                   reasons=("Statement total does not match the rows read: "
                            "printed 50.00, rows sum to 40.00.",),
                   total_rejected=True),
        _total_row(0, 1, "A GROCERY", "20.00", state=REJECTED,
                   reasons=("Statement total does not match the rows read: "
                            "printed 50.00, rows sum to 40.00.",),
                   total_rejected=True),
        _total_row(1, 0, "B GOOD", "20.00", state=REJECTED,
                   reasons=(TOTAL_UNCHECKABLE,), total_rejected=True),
        b_bad,
    ]
    files = [
        _total_file(0, "a.pdf", declared="50.00", rows_total="40.00", ok=False,
                    rows_parsed=2),
        _total_file(1, "b.pdf", declared="30.00", rows_total="20.00", ok=False,
                    rows_parsed=2),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text().splitlines() == [
        COVERAGE_UNCHECKABLE,
        "a.pdf: statement total did not match the rows read "
        "(printed 50.00, rows sum to 40.00)",
        "b.pdf: statement total could not be checked (a row could not be read)",
    ]
    assert dialog.accepted_keys() == []
    assert dialog.primary_button.text() == "Done"


def test_mixed_oracles_statement_total_and_balance_chain_and_none():
    rows = [
        _make_row(0, 0, READY, description="A ready 1", amount="-5.00"),
        _make_row(0, 1, READY, description="A ready 2", amount="-6.00"),
        _total_row(1, 0, "B COFFEE", "20.00"),
        _total_row(1, 1, "B GROCERY", "30.00"),
        _make_row(2, 0, UNVERIFIED, description="C unverified", amount="-7.00"),
    ]
    files = [
        _make_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0,
                   oracle="balance_chain"),
        _total_file(1, "b.pdf", declared="50.00", rows_total="50.00",
                    rows_parsed=2),
        _make_file(2, "c.pdf", rows_parsed=1, rows_on_document=None,
                   shortfall=None, oracle="none"),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    # Mixed oracles: no aggregate line; each file's clause carries its own
    # coverage.
    assert dialog.coverage_label.text().splitlines() == [
        "a.pdf: balance check passed for all 2 rows",
        "b.pdf: statement total matched all 2 rows (sum only; rows are unverified)",
        "c.pdf: no independent balance check",
    ]
    assert "Statement total matched all" not in dialog.coverage_label.text().splitlines()[0]
    assert dialog.accepted_keys() == ["0:0", "0:1", "1:0", "1:1", "2:0"]


def test_mixed_oracles_with_an_unmatched_statement_total_file():
    rows = [
        _make_row(0, 0, READY, description="A ready", amount="-5.00"),
        _total_row(1, 0, "B COFFEE", "20.00", state=REJECTED,
                   reasons=("Statement total does not match the rows read: "
                            "printed 50.00, rows sum to 40.00.",),
                   total_rejected=True),
        _total_row(1, 1, "B GROCERY", "20.00", state=REJECTED,
                   reasons=("Statement total does not match the rows read: "
                            "printed 50.00, rows sum to 40.00.",),
                   total_rejected=True),
    ]
    files = [
        _make_file(0, "a.pdf", rows_parsed=1, rows_on_document=1, shortfall=0,
                   oracle="balance_chain"),
        _total_file(1, "b.pdf", declared="50.00", rows_total="40.00", ok=False,
                    rows_parsed=2),
    ]
    dialog = _dialog(_make_data(rows, files=files))

    assert dialog.coverage_label.text().splitlines() == [
        "a.pdf: balance check passed for all 1 rows",
        "b.pdf: statement total did not match the rows read "
        "(printed 50.00, rows sum to 40.00)",
    ]
    assert "nothing from the affected file" not in dialog.coverage_label.text()
    assert dialog.accepted_keys() == ["0:0"]
    assert dialog.primary_button.text() == "Post 1 row"


def test_statement_total_coverage_counts_non_dropped_rows_only():
    rows = [
        _total_row(0, 0, "COFFEE SHOP", "20.00"),
        _total_row(0, 1, "GROCERY STORE", "30.00"),
        _total_row(0, 2, "EXTRA ROW", "50.00", dropped=True),
    ]
    files = [_total_file(0, "card.pdf", declared="50.00", rows_total="50.00")]
    dialog = _dialog(_make_data(rows, files=files))

    # Two non-dropped rows: the sentence is about the rows the sum covers.
    assert dialog.coverage_label.text() == (
        "Statement total matched all 2 rows. The total checks the sum only; "
        "rows are unverified.")
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert _state_text(dialog, "EXTRA ROW") == "Dropped"


# --- recompute on edit -----------------------------------------------------

def test_edit_row_to_match_the_total_restores_rows_and_checks_them(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "total_edit_match.db")
    rows = _rejected_total_rows(TOTAL_MISMATCH_121)
    files = [_total_file(0, "card.pdf", declared="121.00", rows_total="120.00",
                         ok=False)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)

    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.accepted_keys() == []
    assert dialog.primary_button.text() == "Done"

    target = _staged(dialog, "COFFEE SHOP")
    edited = apply_amount_edit(target.tx, D("21.00"))
    _install_edit_dialog(monkeypatch, tx=edited)
    _select(dialog, "COFFEE SHOP")
    dialog.edit_button.click()

    # The edited row passes its own rules and the sum now equals 121.00: all
    # rows become Unverified and are checked by default.
    assert target.state == UNVERIFIED
    assert target.reasons == ()
    assert target.total_rejected is False
    assert target.tx["amount"] == D("21.00")
    for row in data.rows:
        assert row.state == UNVERIFIED
        assert row.reasons == ()
        assert row.total_rejected is False
    assert files[0].rows_total == D("121.00")
    assert files[0].statement_total_ok is True
    assert all(_check_state(dialog, d) for d in
               ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"))
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]
    assert dialog.coverage_label.text() == COVERAGE_MATCHED_3
    assert dialog.count_label.text() == "3 rows read · 3 unverified"
    assert dialog.primary_button.text() == "Post 3 rows"
    assert _state_text(dialog, "COFFEE SHOP") == "Unverified"


def test_edit_in_a_matched_file_that_breaks_the_sum_flips_every_postable_row(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "total_edit_break.db")
    rows = _three_total_rows()
    files = [_total_file(0, "card.pdf", declared="120.00", rows_total="120.00")]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.coverage_label.text() == COVERAGE_MATCHED_3
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]

    target = _staged(dialog, "COFFEE SHOP")
    edited = apply_amount_edit(target.tx, D("30.00"))
    _install_edit_dialog(monkeypatch, tx=edited)
    _select(dialog, "COFFEE SHOP")
    dialog.edit_button.click()

    reason = (
        "Statement total does not match the rows read: printed 120.00, "
        "rows sum to 130.00."
    )
    # Every postable row of the file becomes Cannot post, not only the edited
    # one; no row is checked.
    for row in data.rows:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    assert files[0].rows_total == D("130.00")
    assert files[0].statement_total_ok is False
    assert not any(_check_state(dialog, d) for d in
                   ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"))
    assert dialog.accepted_keys() == []
    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.count_label.text() == "3 rows read · 3 cannot be posted"
    assert dialog.primary_button.text() == "Done"
    assert _state_text(dialog, "COFFEE SHOP") == f"Cannot post\n{reason}"
    assert _state_text(dialog, "TRANSIT PASS") == f"Cannot post\n{reason}"


def test_edit_a_dropped_row_keeps_it_dropped_and_the_sum_excludes_it(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "total_edit_dropped.db")
    # 20.00 + 30.00 match the printed 50.00; the dropped 50.00 is excluded
    # from the sum.
    rows = [
        _total_row(0, 0, "COFFEE SHOP", "20.00"),
        _total_row(0, 1, "GROCERY STORE", "30.00"),
        _total_row(0, 2, "TRANSIT PASS", "50.00", dropped=True),
    ]
    files = [_total_file(0, "card.pdf", declared="50.00", rows_total="50.00")]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert _state_text(dialog, "TRANSIT PASS") == "Dropped"
    assert dialog.coverage_label.text() == (
        "Statement total matched all 2 rows. The total checks the sum only; "
        "rows are unverified.")

    # A description edit on a dropped row keeps it dropped, unchecked and out
    # of the sum: the matched check is unchanged.
    target = _staged(dialog, "TRANSIT PASS")
    renamed = dict(target.tx)
    renamed["description"] = "TRANSIT RENAMED"
    _install_edit_dialog(monkeypatch, tx=renamed)
    dialog.rows_table.selectRow(_table_row(dialog, "TRANSIT PASS"))
    dialog.edit_button.click()

    assert target.dropped is True
    assert target.state == UNVERIFIED
    assert target.total_rejected is False
    assert target.tx["description"] == "TRANSIT RENAMED"
    assert _check_state(dialog, "TRANSIT RENAMED") is False
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert files[0].rows_total == D("50.00")
    assert files[0].statement_total_ok is True
    assert dialog.coverage_label.text() == (
        "Statement total matched all 2 rows. The total checks the sum only; "
        "rows are unverified.")
    assert dialog.primary_button.text() == "Post 2 rows"

    # A dropped row edited into an own-rule failure stays dropped with its own
    # reason; the total remains matched for the non-dropped rows.
    broken = dict(target.tx)
    broken["amount"] = "not-a-number"
    _install_edit_dialog(monkeypatch, tx=broken)
    dialog.rows_table.selectRow(_table_row(dialog, "TRANSIT RENAMED"))
    dialog.edit_button.click()

    assert target.dropped is True
    assert target.state == REJECTED
    assert target.reasons == ("Amount could not be read: 'not-a-number'",)
    assert target.total_rejected is False
    assert _state_text(dialog, "TRANSIT RENAMED") == "Dropped"
    assert _check_state(dialog, "TRANSIT RENAMED") is False
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert files[0].rows_total == D("50.00")
    assert files[0].statement_total_ok is True
    assert dialog.coverage_label.text() == (
        "Statement total matched all 2 rows. The total checks the sum only; "
        "rows are unverified.")


# --- recompute on drop / un-drop / tick-to-restore -------------------------

def test_drop_the_extra_row_makes_the_sum_match_and_rows_unverified(tmp_path):
    gl = _fresh(tmp_path / "total_drop_match.db")
    reason = (
        "Statement total does not match the rows read: printed 100.00, "
        "rows sum to 110.00."
    )
    rows = [
        _total_row(0, 0, "COFFEE SHOP", "20.00", state=REJECTED,
                   reasons=(reason,), total_rejected=True),
        _total_row(0, 1, "GROCERY STORE", "30.00", state=REJECTED,
                   reasons=(reason,), total_rejected=True),
        _total_row(0, 2, "TRANSIT PASS", "50.00", state=REJECTED,
                   reasons=(reason,), total_rejected=True),
        _total_row(0, 3, "EXTRA ROW", "10.00", state=REJECTED,
                   reasons=(reason,), total_rejected=True),
    ]
    files = [_total_file(0, "card.pdf", declared="100.00", rows_total="110.00",
                         ok=False, rows_parsed=4)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.accepted_keys() == []

    # Drop the row that does not belong: the remaining sum equals the total.
    _select(dialog, "EXTRA ROW")
    dialog.drop_button.click()

    extra = _staged(dialog, "EXTRA ROW")
    assert extra.dropped is True
    assert extra.state == UNVERIFIED
    assert extra.total_rejected is False
    assert extra.reasons == ()
    for row in data.rows[:3]:
        assert row.state == UNVERIFIED
        assert row.total_rejected is False
        assert row.reasons == ()
    assert files[0].rows_total == D("100.00")
    assert files[0].statement_total_ok is True
    assert _state_text(dialog, "EXTRA ROW") == "Dropped"
    assert _state_text(dialog, "COFFEE SHOP") == "Unverified"
    assert _check_state(dialog, "EXTRA ROW") is False
    assert _check_state(dialog, "COFFEE SHOP") is True
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]
    assert dialog.coverage_label.text() == COVERAGE_MATCHED_3
    assert dialog.primary_button.text() == "Post 3 rows"


def test_ticking_a_dropped_row_back_on_that_breaks_the_sum_recomputes_and_unchecks(
        tmp_path):
    gl = _fresh(tmp_path / "total_tick_break.db")
    rows = [
        _total_row(0, 0, "COFFEE SHOP", "20.00"),
        _total_row(0, 1, "GROCERY STORE", "30.00"),
        _total_row(0, 2, "TRANSIT PASS", "50.00"),
        _total_row(0, 3, "EXTRA ROW", "10.00", dropped=True),
    ]
    files = [_total_file(0, "card.pdf", declared="100.00", rows_total="100.00",
                         ok=True, rows_parsed=4)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.coverage_label.text() == (
        "Statement total matched all 3 rows. The total checks the sum only; "
        "rows are unverified.")
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]

    # Tick the dropped row back on: the sum becomes 110.00, so every postable
    # row of the file becomes Cannot post and is unchecked immediately.
    _set_check_state(dialog, "EXTRA ROW", True)

    reason = (
        "Statement total does not match the rows read: printed 100.00, "
        "rows sum to 110.00."
    )
    extra = _staged(dialog, "EXTRA ROW")
    assert extra.dropped is False
    assert extra.state == REJECTED
    assert extra.reasons == (reason,)
    assert extra.total_rejected is True
    for row in data.rows:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    assert files[0].rows_total == D("110.00")
    assert files[0].statement_total_ok is False
    # The restored row shows Cannot post with the total reason immediately
    # (before the deferred table rebuild), and is unchecked; the accepted set
    # is already empty.
    assert _state_text(dialog, "EXTRA ROW") == f"Cannot post\n{reason}"
    assert _check_state(dialog, "EXTRA ROW") is False
    assert dialog.accepted_keys() == []
    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.count_label.text() == "4 rows read · 4 cannot be posted"
    assert dialog.primary_button.text() == "Done"

    # The deferred rebuild refreshes the other rows' State cells and check
    # boxes too.
    QApplication.processEvents()
    for description in ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"):
        assert _state_text(dialog, description) == f"Cannot post\n{reason}"
    assert all(not _check_state(dialog, d) for d in
               ("COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS", "EXTRA ROW"))
    assert dialog.accepted_keys() == []


def test_drop_in_a_matched_file_that_breaks_the_sum_flips_every_postable_row(
        tmp_path):
    gl = _fresh(tmp_path / "total_drop_break.db")
    rows = _three_total_rows()
    files = [_total_file(0, "card.pdf", declared="120.00", rows_total="120.00")]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.coverage_label.text() == COVERAGE_MATCHED_3
    assert dialog.accepted_keys() == ["0:0", "0:1", "0:2"]

    _select(dialog, "TRANSIT PASS")
    dialog.drop_button.click()

    reason = (
        "Statement total does not match the rows read: printed 120.00, "
        "rows sum to 50.00."
    )
    dropped = _staged(dialog, "TRANSIT PASS")
    # Dropped rows are untouched in the not-matched branch: it stays
    # Unverified and dropped, excluded from the sum and never posted.
    assert dropped.dropped is True
    assert dropped.state == UNVERIFIED
    assert dropped.total_rejected is False
    for row in data.rows[:2]:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    assert files[0].rows_total == D("50.00")
    assert files[0].statement_total_ok is False
    assert dialog.accepted_keys() == []
    assert _check_state(dialog, "COFFEE SHOP") is False
    assert _check_state(dialog, "TRANSIT PASS") is False
    assert _state_text(dialog, "TRANSIT PASS") == "Dropped"
    assert _state_text(dialog, "COFFEE SHOP") == f"Cannot post\n{reason}"
    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.primary_button.text() == "Done"


def test_select_all_un_drops_and_recomputes_every_statement_total_file(tmp_path):
    gl = _fresh(tmp_path / "total_select_all.db")
    rows = [
        # File a: 20.00 + 30.00 match the printed 50.00; the extra 50.00 is
        # dropped.
        _total_row(0, 0, "A COFFEE", "20.00"),
        _total_row(0, 1, "A GROCERY", "30.00"),
        _total_row(0, 2, "A EXTRA", "50.00", dropped=True),
        # File b: 40.00 matches the printed 40.00; the extra 10.00 is dropped.
        _total_row(1, 0, "B EXTRA", "10.00", dropped=True),
        _total_row(1, 1, "B GROCERY", "40.00"),
    ]
    files = [
        _total_file(0, "a.pdf", declared="50.00", rows_total="50.00",
                    rows_parsed=3),
        _total_file(1, "b.pdf", declared="40.00", rows_total="40.00",
                    rows_parsed=2),
    ]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)

    assert dialog.coverage_label.text().splitlines() == [
        "Statement total matched all 3 rows. The total checks the sum only; "
        "rows are unverified.",
        "a.pdf: statement total matched all 2 rows (sum only; rows are unverified)",
        "b.pdf: statement total matched all 1 rows (sum only; rows are unverified)",
    ]
    assert dialog.accepted_keys() == ["0:0", "0:1", "1:1"]
    # The dropped rows make Select all start unchecked.
    assert dialog.select_all_checkbox.isChecked() is False

    dialog.select_all_checkbox.setChecked(True)

    # Both files are recomputed: un-dropping both extra rows breaks both sums,
    # so every row in both files becomes Cannot post and unchecked.
    assert _staged(dialog, "A EXTRA").dropped is False
    assert _staged(dialog, "B EXTRA").dropped is False
    reason_a = (
        "Statement total does not match the rows read: printed 50.00, "
        "rows sum to 100.00."
    )
    reason_b = (
        "Statement total does not match the rows read: printed 40.00, "
        "rows sum to 50.00."
    )
    for row in data.rows:
        assert row.state == REJECTED
        assert row.total_rejected is True
    for row in data.rows[:3]:
        assert row.reasons == (reason_a,)
    for row in data.rows[3:]:
        assert row.reasons == (reason_b,)
    assert files[0].rows_total == D("100.00")
    assert files[0].statement_total_ok is False
    assert files[1].rows_total == D("50.00")
    assert files[1].statement_total_ok is False
    assert dialog.accepted_keys() == []
    assert not any(_check_state(dialog, d) for d in
                   ("A COFFEE", "A GROCERY", "A EXTRA", "B EXTRA", "B GROCERY"))
    assert dialog.coverage_label.text().splitlines() == [
        COVERAGE_MISMATCH,
        "a.pdf: statement total did not match the rows read "
        "(printed 50.00, rows sum to 100.00)",
        "b.pdf: statement total did not match the rows read "
        "(printed 40.00, rows sum to 50.00)",
    ]
    assert dialog.count_label.text() == "5 rows read · 5 cannot be posted"
    assert dialog.primary_button.text() == "Done"
    assert dialog.select_all_checkbox.isChecked() is False


def test_select_all_in_a_matched_file_stays_matched_and_checked(tmp_path):
    gl = _fresh(tmp_path / "total_select_all_ok.db")
    rows = [
        _total_row(0, 0, "COFFEE SHOP", "20.00"),
        _total_row(0, 1, "GROCERY STORE", "30.00"),
        _total_row(0, 2, "EXTRA ROW", "10.00", dropped=True),
    ]
    # 20.00 + 30.00 cover the printed 50.00; the dropped 10.00 is excluded.
    files = [_total_file(0, "card.pdf", declared="50.00", rows_total="50.00",
                         rows_parsed=3)]
    data = _make_data(rows, files=files)
    dialog = _dialog(data, ledger=gl)
    assert dialog.accepted_keys() == ["0:0", "0:1"]
    assert dialog.select_all_checkbox.isChecked() is False

    # Select all un-drops the extra row and recomputes: the sum is now 60.00,
    # so all three rows become Cannot post.
    dialog.select_all_checkbox.setChecked(True)

    reason = (
        "Statement total does not match the rows read: printed 50.00, "
        "rows sum to 60.00."
    )
    for row in data.rows:
        assert row.state == REJECTED
        assert row.reasons == (reason,)
        assert row.total_rejected is True
    assert _staged(dialog, "EXTRA ROW").dropped is False
    assert dialog.accepted_keys() == []
    assert dialog.coverage_label.text() == COVERAGE_MISMATCH
    assert dialog.primary_button.text() == "Done"
