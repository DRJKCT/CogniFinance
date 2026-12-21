"""P2-1 (t_0rye7o9r): identity and money consistency.

c1 -- one imported_id predicate (non-voided rows) in both the batch and the
      normal path, backed by a partial UNIQUE index so a check-then-insert
      race cannot double-post, and an IntegrityError from that index reports
      the same duplicate-imported-id message as the pre-check.
c2 -- void_transaction, edit_transaction, reassign_account and
      mark_reconciled refuse cleanly while another thread owns an active
      batch, instead of opening a second connection mid-batch.
c3 -- every display owner follows the ledger/base currency through
      currency.format_money (JPY has no decimals, GBP has a pound sign).
"""
import threading
import types
from decimal import Decimal as D

import pytest
from sqlcipher3 import dbapi2 as sqlite3
from PySide6.QtWidgets import QLabel, QVBoxLayout

import currency
import home_data
import html_renderers
import money_edit_dialog
import report_engine
import simple_theme
import ui_helpers
from ledger import GeneralLedger, TransactionLine, ZERO

DEK = "00" * 32


def _fresh(path, base="CAD"):
    gl = GeneralLedger(str(path), DEK)
    assert gl.set_base_currency(base)[0]
    return gl


def _lines(amount="10"):
    return [("Groceries", amount, "0"), ("Checking Account", "0", amount)]


def _post(gl, imported_id=None, description="row", date="2026-01-05", amount="10"):
    ok, msg = gl.record_transaction(
        date, description, _lines(amount), imported_id=imported_id)
    assert ok, msg
    return gl.last_posted_id


def _on_thread(fn):
    """Run fn on a fresh thread; return {"value": ...} or {"error": exc}."""
    outcome = {}

    def run():
        try:
            outcome["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the test
            outcome["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    return outcome


def _db_rows(gl, sql, params=()):
    conn, cur = gl._connect()
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# c1 -- one imported_id predicate, enforced by a partial unique index
# ---------------------------------------------------------------------------


def test_duplicate_imported_id_is_refused_inside_and_outside_a_batch(tmp_path):
    gl = _fresh(tmp_path / "dup.db")

    assert _post(gl, imported_id="fit-1")
    ok, msg = gl.record_transaction(
        "2026-01-06", "duplicate", _lines(), imported_id="fit-1")
    assert ok is False
    assert msg == "Duplicate imported transaction ID: fit-1"

    gl.begin_transaction()
    try:
        assert _post(gl, imported_id="fit-batch", description="first in batch")
        ok, msg = gl.record_transaction(
            "2026-01-06", "second in batch", _lines(), imported_id="fit-batch")
        assert ok is False
        assert msg == "Duplicate imported transaction ID: fit-batch"
    finally:
        gl.commit_transaction()

    assert len(gl.transactions) == 2


def test_a_voided_row_does_not_block_a_repost_outside_a_batch(tmp_path):
    gl = _fresh(tmp_path / "void_normal.db")
    tx_id = _post(gl, imported_id="void-1")
    ok, msg = gl.void_transaction(tx_id)
    assert ok, msg

    ok, msg = gl.record_transaction(
        "2026-01-07", "re-posted after void", _lines(), imported_id="void-1")
    assert ok, msg
    matching = [tx for tx in gl.transactions if tx.imported_id == "void-1"]
    assert len(matching) == 2
    assert sorted(tx.is_voided for tx in matching) == [False, True]


def test_a_voided_row_does_not_block_a_repost_inside_a_batch(tmp_path):
    gl = _fresh(tmp_path / "void_batch.db")
    tx_id = _post(gl, imported_id="void-2")
    ok, msg = gl.void_transaction(tx_id)
    assert ok, msg

    gl.begin_transaction()
    try:
        ok, msg = gl.record_transaction(
            "2026-01-07", "re-posted in batch", _lines(), imported_id="void-2")
        assert ok, msg
    finally:
        gl.commit_transaction()

    matching = [tx for tx in gl.transactions if tx.imported_id == "void-2"]
    assert len(matching) == 2
    assert sorted(tx.is_voided for tx in matching) == [False, True]


def test_the_database_itself_refuses_a_second_non_voided_row(tmp_path):
    gl = _fresh(tmp_path / "index.db")
    _post(gl, imported_id="race-1")

    conn, cur = gl._connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            cur.execute(
                "INSERT INTO sql_transactions (date, description, imported_id, is_voided) "
                "VALUES ('2026-01-06', 'racing duplicate', 'race-1', 0)")
        conn.rollback()
    finally:
        conn.close()

    assert _db_rows(
        gl, "SELECT COUNT(*) FROM sql_transactions WHERE imported_id = 'race-1'") == [(1,)]

    definitions = [
        (row[0] or "") for row in _db_rows(
            gl,
            "SELECT sql FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'sql_transactions'")
    ]
    unique_partial = [
        d for d in definitions
        if "imported_id" in d.lower() and "UNIQUE" in d.upper()
        and "IS NOT NULL" in d.upper()
    ]
    assert unique_partial, definitions


def test_the_index_is_installed_by_a_versioned_migration(tmp_path):
    gl = _fresh(tmp_path / "migration.db")
    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT version FROM sql_module_schema_version WHERE module = 'ledger'")
        row = cur.fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] >= 5, row


def test_a_check_then_insert_race_reports_the_duplicate_message(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "race.db")
    _post(gl, imported_id="race-2")
    # Simulate the other writer sneaking its row in between the check and the
    # insert: the pre-check misses, the unique index catches the second insert.
    monkeypatch.setattr(gl, "_imported_id_exists", lambda imported_id: False)

    ok, msg = gl.record_transaction(
        "2026-01-06", "racing duplicate", _lines(), imported_id="race-2")

    assert ok is False
    assert msg == "Duplicate imported transaction ID: race-2"
    assert _db_rows(
        gl, "SELECT COUNT(*) FROM sql_transactions WHERE imported_id = 'race-2'") == [(1,)]


# ---------------------------------------------------------------------------
# c2 -- every writer honors the batch owner
# ---------------------------------------------------------------------------


def _in_foreign_batch(gl, action):
    """Run action on another thread while this thread owns a batch."""
    gl.begin_transaction()
    try:
        outcome = _on_thread(action)
    finally:
        gl.rollback_transaction()
    return outcome


def _assert_refused(outcome, expected_ok):
    assert "error" not in outcome, outcome["error"]
    result = outcome["value"]
    if expected_ok is None:
        assert result is False
        return ""
    assert result[0] is False
    assert "another thread" in result[1].lower(), result[1]
    return result[1]


def test_void_transaction_refuses_a_foreign_batch_without_writing(tmp_path):
    gl = _fresh(tmp_path / "c2_void.db")
    tx_id = _post(gl, imported_id="c2-void")

    outcome = _in_foreign_batch(gl, lambda: gl.void_transaction(tx_id))
    _assert_refused(outcome, expected_ok=True)

    tx = next(t for t in gl.transactions if t.id == tx_id)
    assert tx.is_voided is False
    assert _db_rows(
        gl, "SELECT is_voided, reversed_by_tx_id FROM sql_transactions WHERE id = ?",
        (tx_id,)) == [(0, None)]


def test_edit_transaction_refuses_a_foreign_batch_without_writing(tmp_path):
    gl = _fresh(tmp_path / "c2_edit.db")
    tx_id = _post(gl, imported_id="c2-edit")
    new_lines = [(None, "Groceries", "12", "0"),
                 (None, "Checking Account", "0", "12")]

    outcome = _in_foreign_batch(
        gl, lambda: gl.edit_transaction(tx_id, "2026-01-06", "renamed", new_lines))
    assert "error" not in outcome, outcome["error"]
    ok, msg, new_id = outcome["value"]
    assert ok is False
    assert "another thread" in msg.lower(), msg
    assert new_id is None

    rows = _db_rows(
        gl, "SELECT date, description, is_voided FROM sql_transactions "
            "WHERE id = ?", (tx_id,))
    assert rows == [("2026-01-05", "row", 0)]
    assert len(_db_rows(gl, "SELECT id FROM sql_transactions")) == 1


def test_reassign_account_refuses_a_foreign_batch_without_writing(tmp_path):
    gl = _fresh(tmp_path / "c2_reassign.db")
    ok, msg = gl.create_account("Wallet", "Expense")
    assert ok, msg
    _post(gl, imported_id="c2-reassign")

    outcome = _in_foreign_batch(
        gl, lambda: gl.reassign_account("Groceries", "Wallet"))
    _assert_refused(outcome, expected_ok=True)

    rows = _db_rows(
        gl, "SELECT DISTINCT account_name FROM sql_transaction_lines "
            "WHERE account_name IN ('Groceries', 'Wallet') ORDER BY account_name")
    assert rows == [("Groceries",)]


def test_mark_reconciled_refuses_a_foreign_batch_without_writing(tmp_path):
    gl = _fresh(tmp_path / "c2_reconciled.db")
    tx_id = _post(gl, imported_id="c2-rec")

    outcome = _in_foreign_batch(gl, lambda: gl.mark_reconciled(tx_id, True))
    _assert_refused(outcome, expected_ok=None)

    tx = next(t for t in gl.transactions if t.id == tx_id)
    assert tx.reconciled is False
    assert _db_rows(
        gl, "SELECT reconciled FROM sql_transactions WHERE id = ?", (tx_id,)) == [(0,)]


# ---------------------------------------------------------------------------
# c3 -- money formatting follows the ledger/base currency
# ---------------------------------------------------------------------------


def test_format_money_can_render_a_bare_value_with_currency_decimals():
    assert currency.format_money(D("1234.5"), "JPY", show_symbol=False) == "1,235"
    assert currency.format_money(D("1234.5"), "GBP", show_symbol=False) == "1,234.50"
    assert currency.format_money(D("-3"), "GBP", signed=True, show_symbol=False) == "-3.00"


def test_report_engine_money_uses_the_currency_it_is_given():
    assert report_engine._money(D("1234.5"), "JPY") == "\u00a51,235"
    assert report_engine._money(D("-1234.5"), "GBP") == "(\u00a31,234.50)"
    # No currency at hand keeps the historical dollar look.
    assert report_engine._money(D("1234.5")) == "$1,234.50"


def test_the_reconciliation_pdf_uses_the_accounts_currency(tmp_path):
    import pdfplumber

    gl = _fresh(tmp_path / "gbp_pdf.db", base="GBP")
    ok, msg = gl.record_transaction(
        "2026-01-05", "shop",
        [("Groceries", "1000", "0"), ("Checking Account", "0", "1000")])
    assert ok, msg
    pdf_path = tmp_path / "recon.pdf"
    assert report_engine.ReportEngine.generate_reconciliation_pdf(
        gl, "Checking Account", "2026-01-01", "2026-01-31",
        D("1000.00"), str(pdf_path)) is True

    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "\u00a31,000.00" in text, text
    assert "$" not in text, text


def test_ui_money_item_follows_the_currency():
    assert ui_helpers.money_item(D("1234.56"), code="JPY").text() == "1,235"
    assert ui_helpers.money_item(D("1.2345"), code="KWD").text() == "1.235"
    # No code keeps the column's historical bare-number look.
    assert ui_helpers.money_item(D("1234.5")).text() == "1,234.50"


def test_html_amounts_follow_the_render_currency():
    bs = {
        "assets": {"total": D("10.00"), "accounts": {"Checking Account": D("10.00")}},
        "liabilities": {"total": D("0.00"), "accounts": {}},
        "equity": {"total": D("0.00"), "accounts": {}},
        "income": {"total": D("0.00"), "accounts": {}},
        "expenses": {"total": D("0.00"), "accounts": {}},
    }
    jpy = html_renderers.render_balance_sheet_html(bs, currency="JPY")
    gbp = html_renderers.render_balance_sheet_html(bs, currency="GBP")
    legacy = html_renderers.render_balance_sheet_html(bs)

    assert "\u00a510" in jpy, jpy
    assert "\u00a310.00" in gbp, gbp
    # Callers with no currency keep the pre-existing bare-number cells.
    assert ">10.00</td>" in legacy, legacy


def test_budgets_tab_shows_the_ledger_base_currency(tmp_path):
    from budgets_tab import BudgetsTab

    gl = _fresh(tmp_path / "gbp_budget.db", base="GBP")
    tab = BudgetsTab(gl)
    try:
        assert "\u00a30.00" in tab.ready_to_assign_label.text(), tab.ready_to_assign_label.text()
    finally:
        tab.deleteLater()


def test_money_edit_dialog_line_text_follows_the_base_currency(tmp_path):
    gbp = _fresh(tmp_path / "gbp_edit.db", base="GBP")
    text = money_edit_dialog._line_text(
        gbp, TransactionLine("Groceries", D("12.5"), ZERO))
    assert "\u00a312.50" in text and "$" not in text, text

    jpy = _fresh(tmp_path / "jpy_edit.db", base="JPY")
    text = money_edit_dialog._line_text(
        jpy, TransactionLine("Groceries", D("1000"), ZERO))
    assert "\u00a51,000" in text, text


def _texts(layout):
    out = []

    def walk(item):
        widget = item.widget()
        if widget is not None and isinstance(widget, QLabel):
            out.append(widget.text())
        child = item.layout()
        if child is not None:
            for index in range(child.count()):
                walk(child.itemAt(index))

    for index in range(layout.count()):
        walk(layout.itemAt(index))
    return out


def _fake_home_tab(ledger):
    fake = types.SimpleNamespace()
    fake.ledger = ledger
    fake._theme = {"negative": "#a00", "accent": "#0a0", "muted": "#888"}
    fake.accounts_layout = QVBoxLayout()
    fake.accounts_layout.addWidget(QLabel("header"))
    fake.recent_layout = QVBoxLayout()
    fake.recent_layout.addWidget(QLabel("header"))
    return fake


def test_simple_home_renders_the_ledger_base_currency(tmp_path):
    from simple_home_tab import SimpleHomeTab

    gl = _fresh(tmp_path / "jpy_home.db", base="JPY")
    ok, msg = gl.record_transaction(
        "2026-01-02", "pay",
        [("Checking Account", "5000", "0"), ("Salary Income", "0", "5000")])
    assert ok, msg

    signed = lambda g, tx: next(
        line.dr for line in tx.lines if line.dr > 0)
    rows, total = home_data.everyday_accounts(gl, 10)
    data = types.SimpleNamespace(
        accounts=rows, accounts_total=total,
        recent=home_data._recent(gl, signed, 10))
    fake = _fake_home_tab(gl)

    SimpleHomeTab._fill_accounts(fake, data)
    accounts = _texts(fake.accounts_layout)
    assert any("\u00a55,000" in t for t in accounts), accounts
    assert not any("$" in t for t in accounts), accounts

    SimpleHomeTab._fill_recent(fake, data)
    recent = _texts(fake.recent_layout)
    assert any("\u00a55,000" in t for t in recent), recent
