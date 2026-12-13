"""
test_account_events.py -- the account event log.

Covers the label column, create and rename events, the duplicate refusal, and the
account-chain verifier: editing a row or removing the table must fail loudly.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest

from ledger import GeneralLedger

DEK = "ab" * 32


def ledger(tmp_path, name="a.db"):
    gl = GeneralLedger(str(tmp_path / name), DEK)
    gl.set_base_currency("CAD")
    return gl


def test_fresh_ledger_has_label_column_and_events_table(tmp_path):
    gl = ledger(tmp_path)
    conn, cur = gl._connect()
    try:
        cur.execute("PRAGMA table_info(sql_accounts)")
        columns = {row[1] for row in cur.fetchall()}
        assert "label" in columns

        cur.execute("SELECT COUNT(*) FROM sql_account_events")
        assert cur.fetchone()[0] == 6, "one create event per seeded account"
    finally:
        conn.close()


def test_create_account_writes_one_create_event(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.create_account("Wallet", "Asset", actor="tester", surface="test")
    assert ok, message

    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT account_id, stored_name, event, actor, surface "
            "FROM sql_account_events WHERE stored_name = 'Wallet'")
        rows = cur.fetchall()
        assert len(rows) == 1
        account_id, name, event, actor, surface = rows[0]
        assert (name, event, actor, surface) == ("Wallet", "create", "tester", "test")
        cur.execute("SELECT id FROM sql_accounts WHERE name = 'Wallet'")
        assert cur.fetchone()[0] == account_id
    finally:
        conn.close()


def test_rename_changes_the_label_and_the_event_only(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.post_simple_transaction(
        "2026-01-05", "coffee", "Groceries", "Checking Account", "4.50")
    assert ok, message
    before = [(line.account_name, str(line.dr), str(line.cr))
              for line in gl.transactions[-1].lines]

    ok, message = gl.set_account_label(
        "Checking Account", "Chequing", actor="tester", surface="test")
    assert ok, message
    assert gl.account_display_label("Checking Account") == "Chequing"

    after = [(line.account_name, str(line.dr), str(line.cr))
             for line in gl.transactions[-1].lines]
    assert after == before

    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT event, field, old_value, new_value FROM sql_account_events "
            "WHERE stored_name = 'Checking Account' ORDER BY id DESC LIMIT 1")
        assert cur.fetchone() == ("rename", "label", "Checking Account", "Chequing")
    finally:
        conn.close()


def test_a_label_that_collides_with_another_name_is_refused(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.set_account_label(
        "Checking Account", "Credit Card", actor="tester", surface="test")
    assert ok is False
    assert "Credit Card" in message
    assert gl.accounts["Checking Account"].label is None


def test_the_account_chain_verifies(tmp_path):
    gl = ledger(tmp_path)
    gl.create_account("Wallet", "Asset")
    ok, message = gl.verify_audit_chain_integrity()
    assert ok, message


def test_editing_an_event_row_is_detected(tmp_path):
    gl = ledger(tmp_path)
    gl.create_account("Wallet", "Asset")
    conn, cur = gl._connect()
    try:
        cur.execute("UPDATE sql_account_events SET new_value = 'Liability' "
                    "WHERE new_value = 'Asset'")
        conn.commit()
    finally:
        conn.close()

    ok, message = gl.verify_audit_chain_integrity()
    assert ok is False
    assert "account" in message.lower()


def test_dropping_the_events_table_is_detected(tmp_path):
    gl = ledger(tmp_path)
    conn, cur = gl._connect()
    try:
        cur.execute("DROP TABLE sql_account_events")
        conn.commit()
    finally:
        conn.close()

    ok, message = gl.verify_audit_chain_integrity()
    assert ok is False
    assert "account" in message.lower()


def test_changing_the_type_of_a_used_account_is_refused(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.post_simple_transaction(
        "2026-01-05", "coffee", "Groceries", "Checking Account", "4.50")
    assert ok, message

    ok, message = gl.change_account_type("Checking Account", "Liability")
    assert ok is False
    assert "posted transactions" in message


def test_changing_an_unused_type_clears_an_incompatible_report_line(tmp_path):
    gl = ledger(tmp_path)
    assert gl.accounts["Checking Account"].report_line == "Cash and Cash Equivalents"

    ok, message = gl.change_account_type(
        "Checking Account", "Expense", actor="tester", surface="test")
    assert ok, message
    assert "report line was cleared" in message
    assert gl.accounts["Checking Account"].report_line is None

    conn, cur = gl._connect()
    try:
        cur.execute("SELECT event, field FROM sql_account_events "
                    "WHERE stored_name = 'Checking Account' ORDER BY id DESC LIMIT 2")
        events = cur.fetchall()
        assert events[0] == ("report_line", "report_line")
        assert events[1] == ("type", "type")
    finally:
        conn.close()

    reopened = GeneralLedger(str(tmp_path / "a.db"), DEK)
    assert reopened.accounts["Checking Account"].account_type == "Expense"
    assert reopened.accounts["Checking Account"].report_line is None


def test_the_tax_profile_blocks_a_type_change(tmp_path):
    import json

    gl = ledger(tmp_path)
    conn, cur = gl._connect()
    try:
        cur.execute(
            "INSERT INTO tax_profile (section_name, data_json) VALUES (?, ?)",
            ("t4", json.dumps({"category_map": {
                "Medical": [{"account": "Checking Account", "sign": -1}]}})))
        conn.commit()
    finally:
        conn.close()

    ok, message = gl.change_account_type("Checking Account", "Liability")
    assert ok is False
    assert "tax profile" in message


def test_delete_refuses_a_used_account_and_records_an_unused_delete(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.post_simple_transaction(
        "2026-01-05", "coffee", "Groceries", "Checking Account", "4.50")
    assert ok, message
    ok, message = gl.delete_account("Checking Account")
    assert ok is False
    assert "posted transactions" in message

    gl.create_account("Wallet", "Asset")
    ok, message = gl.delete_account("Wallet", actor="tester", surface="test")
    assert ok, message
    assert "Wallet" not in gl.accounts

    conn, cur = gl._connect()
    try:
        cur.execute("SELECT event FROM sql_account_events WHERE stored_name = 'Wallet' "
                    "ORDER BY id DESC LIMIT 1")
        assert cur.fetchone()[0] == "delete"
    finally:
        conn.close()


def test_currency_change_records_an_event_and_respects_the_type_rule(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.set_account_currency("Checking Account", "USD", actor="tester", surface="test")
    assert ok, message
    assert gl.accounts["Checking Account"].currency == "USD"

    conn, cur = gl._connect()
    try:
        cur.execute("SELECT event, field, old_value, new_value FROM sql_account_events "
                    "WHERE stored_name = 'Checking Account' ORDER BY id DESC LIMIT 1")
        assert cur.fetchone() == ("currency", "currency", "CAD", "USD")
    finally:
        conn.close()

    ok, message = gl.set_account_currency("Groceries", "USD")
    assert ok is False
    assert "Asset and Liability" in message


def test_reopening_keeps_the_label_and_the_chain(tmp_path):
    gl = ledger(tmp_path)
    gl.set_account_label("Checking Account", "Chequing")
    reopened = GeneralLedger(str(tmp_path / "a.db"), DEK)
    assert reopened.account_display_label("Checking Account") == "Chequing"
    ok, message = reopened.verify_audit_chain_integrity()
    assert ok, message


def test_an_upgrade_writes_one_baseline_row_per_existing_account(tmp_path):
    gl = ledger(tmp_path)
    conn, cur = gl._connect()
    try:
        # Simulate a database written before this change.
        cur.execute("DROP TABLE sql_account_events")
        cur.execute("DELETE FROM sql_module_schema_version WHERE module = 'ledger'")
        conn.commit()
    finally:
        conn.close()

    upgraded = GeneralLedger(str(tmp_path / "a.db"), DEK)
    conn, cur = upgraded._connect()
    try:
        cur.execute("SELECT event, COUNT(*) FROM sql_account_events GROUP BY event")
        counts = dict(cur.fetchall())
        cur.execute("SELECT COUNT(*) FROM sql_accounts")
        account_count = cur.fetchone()[0]
        assert counts == {"baseline": account_count} == {"baseline": 6}
        cur.execute("SELECT actor, surface FROM sql_account_events WHERE event = 'baseline' LIMIT 1")
        assert cur.fetchone() == ("system", "migration")
    finally:
        conn.close()
    ok, message = upgraded.verify_audit_chain_integrity()
    assert ok, message


def test_update_details_changes_label_and_type_in_one_commit(tmp_path):
    gl = ledger(tmp_path)
    ok, message = gl.update_account_details(
        "Checking Account", "Chequing", "Expense", "CAD",
        actor="tester", surface="pro")
    assert ok, message
    account = gl.accounts["Checking Account"]
    assert account.label == "Chequing"
    assert account.account_type == "Expense"
    assert account.report_line is None

    conn, cur = gl._connect()
    try:
        cur.execute("SELECT event FROM sql_account_events "
                    "WHERE stored_name = 'Checking Account' ORDER BY id DESC LIMIT 3")
        assert [row[0] for row in cur.fetchall()] == ["report_line", "type", "rename"]
    finally:
        conn.close()


def test_update_details_refuses_a_collision_and_changes_nothing(tmp_path):
    gl = ledger(tmp_path)
    gl.create_account("Wallet", "Asset")
    ok, message = gl.update_account_details(
        "Checking Account", "Wallet", "Expense", "CAD",
        actor="tester", surface="pro")
    assert ok is False
    assert "Wallet" in message
    account = gl.accounts["Checking Account"]
    assert account.label is None
    assert account.account_type == "Asset"


def test_resolve_ladder_exact_case_and_label(tmp_path):
    gl = ledger(tmp_path)
    gl.create_account("Wallet", "Asset")
    assert gl.resolve_account_name("Wallet") == ("Wallet", [])
    assert gl.resolve_account_name("wallet") == ("Wallet", [])
    assert gl.resolve_account_name("nope") == (None, [])

    gl.set_account_label("Wallet", "Cash")
    assert gl.resolve_account_name("cash") == ("Wallet", [])
    assert gl.resolve_account_name("Wallet") == ("Wallet", [])


def test_the_upgrade_lists_preexisting_case_variants(tmp_path):
    import json

    gl = ledger(tmp_path)
    gl.create_account("Wallet", "Asset")
    conn, cur = gl._connect()
    try:
        cur.execute("INSERT INTO sql_accounts (name, account_type) VALUES ('wallet', 'Asset')")
        cur.execute("DROP TABLE sql_account_events")
        cur.execute("DELETE FROM sql_module_schema_version WHERE module = 'ledger'")
        conn.commit()
    finally:
        conn.close()

    upgraded = GeneralLedger(str(tmp_path / "a.db"), DEK)
    conn, cur = upgraded._connect()
    try:
        cur.execute("SELECT value FROM sql_ledger_meta "
                    "WHERE key = 'account_case_variants'")
        assert json.loads(cur.fetchone()[0]) == [["Wallet", "wallet"]]
    finally:
        conn.close()


def test_the_journal_csv_carries_the_label_in_a_trailing_column(tmp_path):
    import csv

    gl = ledger(tmp_path)
    gl.set_account_label("Checking Account", "Chequing")
    ok, message = gl.post_simple_transaction(
        "2026-01-05", "coffee", "Groceries", "Checking Account", "4.50")
    assert ok, message

    path = tmp_path / "journal.csv"
    gl.export_journal_csv(str(path))
    with open(path, "r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0][-1] == "Account Label"
    assert any(row[2] == "Checking Account" and row[-1] == "Chequing"
               for row in rows[1:])
