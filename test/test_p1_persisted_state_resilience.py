"""P1-5 persisted-state resilience (board card ``t_0cntk2b7``).

Red tests first, driven from the production path a launch or an Overview
refresh actually takes:

1. ``backup_status.json`` / ``notifications.json`` holding valid JSON of the
   wrong shape must degrade to defaults and be quarantined, never crash the
   refresh/startup chain.
2. Persisted account rows must load leniently: a report line that was renamed
   or moved in the hardcoded table must not make the database unopenable.
3. The migration user-data probe must see rows in every user table, not only
   ``sql_transactions``: a database holding accounts (and budgets, locks,
   rules, history) but no transactions still needs a pre-migration backup.
"""
import json
import logging

import pytest

import backup_manager
import config
import ledger
from ledger import GeneralLedger, open_ledger_connection
from notification_center import (
    Notification,
    NotificationCenter,
    NotificationStore,
    Severity,
)

DEK = "ab" * 32

DEFAULT_STATUS = {"last_manual_backup": 0.0, "tx_count_at_backup": 0}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _backup_manager(tmp_path, raw: str):
    path = tmp_path / "backup_status.json"
    path.write_text(raw, encoding="utf-8")
    manager = backup_manager.BackupManager(str(tmp_path))
    manager.status_path = str(path)
    return manager, path


def _quarantined_siblings(path):
    return sorted(p for p in path.parent.glob(path.name + ".*"))


def _notification(**overrides):
    payload = {
        "id": "n1",
        "severity": "warning",
        "title": "Weekly check",
        "message": "needs a look",
        "source": "weekly_integrity_check",
        "timestamp": "2026-01-01T00:00:00+00:00",
        "read": False,
        "resolved": False,
    }
    payload.update(overrides)
    return payload


def _write_notifications(tmp_path, payload):
    path = tmp_path / "notifications.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


#: Every ledger table that can hold data written by a user. The migration
#: runner must not destroy any of these without a safety backup.
_LEDGER_USER_TABLES = (
    "sql_accounts",
    "sql_transactions",
    "sql_transaction_lines",
    "sql_transaction_history",
    "sql_account_events",
    "sql_category_rules",
    "sql_budget_envelopes",
    "sql_budget_income_plan",
    "sql_budget_ledger",
    "sql_period_locks",
    "sql_period_lock_log",
    "sql_statement_balances",
    "sql_merchant_draft",
    "sql_merchant_pattern",
    "sql_merchant_blacklist",
    "sql_recurring_draft",
    "sql_recurring_pattern",
    "sql_recurring_blacklist",
    "sql_fx_rates",
    "tax_profile",
)


def _wipe_user_tables(gl):
    conn, cur = gl._connect()
    try:
        for table in _LEDGER_USER_TABLES:
            cur.execute(f"DELETE FROM {table}")
        conn.commit()
    finally:
        conn.close()


def _insert_one_row(gl, statement):
    conn, cur = gl._connect()
    try:
        cur.execute(statement)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# c1a  backup_status.json: wrong shape -> defaults + quarantine
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw",
    [
        "[]",                                        # a JSON list, not an object
        "null",                                      # JSON null
        "{}",                                        # an object with no known fields
        '{"last_manual_backup": null, "tx_count_at_backup": 0}',
        '{"last_manual_backup": 0.0, "tx_count_at_backup": "7"}',
        # Finite but not a real timestamp: fromtimestamp() would overflow.
        '{"last_manual_backup": 1e300, "tx_count_at_backup": 0}',
    ],
)
def test_backup_status_wrong_shape_degrades_and_is_quarantined(tmp_path, raw):
    manager, path = _backup_manager(tmp_path, raw)

    status = manager._load_status()

    assert status == DEFAULT_STATUS
    # The whole Overview refresh calls get_backup_health(); it must never be
    # the thing that raises on a valid-but-wrong-shape file.
    color, message = manager.get_backup_health(10)
    assert isinstance(color, str) and color.startswith("#")
    assert "Never" in message
    # The bad bytes are preserved for inspection, not silently deleted.
    assert not path.exists()
    quarantined = _quarantined_siblings(path)
    assert quarantined, "a wrong-shape state file must be quarantined (renamed aside)"
    assert any("corrupt" in p.name.lower() for p in quarantined)
    # And the next launch sees a clean default, not the crash again.
    assert manager._load_status() == DEFAULT_STATUS


def test_backup_status_valid_file_is_kept(tmp_path):
    manager, path = _backup_manager(
        tmp_path,
        json.dumps({"last_manual_backup": 1_700_000_000.0, "tx_count_at_backup": 42}),
    )

    status = manager._load_status()

    assert status == {"last_manual_backup": 1_700_000_000.0, "tx_count_at_backup": 42}
    assert path.exists()
    assert _quarantined_siblings(path) == []


# ---------------------------------------------------------------------------
# c1b  notifications.json: wrong shape -> empty center + quarantine
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", ["null", "{}", '"notifications"', "42"])
def test_notifications_wrong_shape_degrades_and_is_quarantined(tmp_path, raw):
    path = tmp_path / "notifications.json"
    path.write_text(raw, encoding="utf-8")
    store = NotificationStore(path)

    center = NotificationCenter(store)

    assert center.all() == []
    assert not path.exists()
    quarantined = _quarantined_siblings(path)
    assert quarantined, "a wrong-shape notifications file must be quarantined"
    assert any("corrupt" in p.name.lower() for p in quarantined)
    # Startup must stay fixable: the next launch constructs cleanly too.
    assert NotificationCenter(NotificationStore(path)).all() == []


def test_notifications_unknown_severity_is_coerced_to_info(tmp_path):
    path = _write_notifications(tmp_path, [_notification(severity="catastrophe")])

    center = NotificationCenter(NotificationStore(path))

    notes = center.all()
    assert len(notes) == 1
    assert notes[0].severity is Severity.INFO


def test_notifications_bad_items_are_skipped_and_quarantined(tmp_path):
    good = _notification(id="good")
    raw_items = [None, {"id": "no-fields"}, good]
    path = _write_notifications(tmp_path, raw_items)
    store = NotificationStore(path)

    center = NotificationCenter(store)

    assert [n.id for n in center.all()] == ["good"]
    quarantined = _quarantined_siblings(path)
    assert quarantined, "the original file with unreadable items must be preserved"
    assert json.loads(quarantined[0].read_text(encoding="utf-8")) == raw_items
    # The live file is healed, so the unreadable item cannot break every launch.
    assert json.loads(path.read_text(encoding="utf-8")) == [good]


# ---------------------------------------------------------------------------
# c2a  persisted accounts load leniently
# ---------------------------------------------------------------------------

def _set_account_report_line(db_path, name, report_line):
    conn, cur = open_ledger_connection(str(db_path), DEK)
    try:
        cur.execute(
            "UPDATE sql_accounts SET report_line = ? WHERE name = ?",
            (report_line, name),
        )
        conn.commit()
    finally:
        conn.close()


def test_persisted_account_with_renamed_report_line_opens_unclassified(
        tmp_path, caplog):
    """A report line that no longer exists in the hardcoded table must not
    make the whole database unopenable. The raw line is kept and logged, and
    the account renders as unclassified."""
    db_path = tmp_path / "renamed_line.db"
    gl = GeneralLedger(str(db_path), DEK)
    try:
        ok, msg = gl.create_account(
            "Petty Cash", "Asset", report_line="Cash and Cash Equivalents")
        assert ok, msg
    finally:
        gl.close()
    _set_account_report_line(db_path, "Petty Cash", "Cash")  # a pre-rename name

    with caplog.at_level(logging.WARNING, logger="ledger"):
        reopened = GeneralLedger(str(db_path), DEK)
    try:
        account = reopened.accounts["Petty Cash"]
        assert account.report_line == "Cash", "the persisted line must be kept raw"
        assert account.subcategory is None, "an unknown line is unclassified"
        assert "Petty Cash" in caplog.text, "the lenient load must be logged"
    finally:
        reopened.close()


def test_persisted_account_with_moved_report_line_opens_unclassified(tmp_path):
    """A report line that still exists but now implies another account type
    must also load leniently instead of failing validation against today's
    table."""
    db_path = tmp_path / "moved_line.db"
    gl = GeneralLedger(str(db_path), DEK)
    try:
        ok, msg = gl.create_account(
            "Reserve", "Asset", report_line="Cash and Cash Equivalents")
        assert ok, msg
    finally:
        gl.close()
    # "Credit Cards" exists today, but as a Liability line.
    _set_account_report_line(db_path, "Reserve", "Credit Cards")

    reopened = GeneralLedger(str(db_path), DEK)
    try:
        account = reopened.accounts["Reserve"]
        assert account.account_type == "Asset"
        assert account.report_line == "Credit Cards"
        assert account.subcategory is None
    finally:
        reopened.close()


def test_user_input_still_validated_on_write(tmp_path):
    """The leniency is for persisted rows only: creating/moving an account
    with a line that does not match its type is still rejected."""
    gl = GeneralLedger(str(tmp_path / "write_validation.db"), DEK)
    try:
        ok, msg = gl.create_account(
            "Bogus", "Asset", report_line="Credit Cards")  # Liability line
        assert not ok
        assert "report line" in msg.lower()

        gl.create_account("Petty Cash", "Asset",
                          report_line="Cash and Cash Equivalents")
        ok, msg = gl.set_account_report_line("Petty Cash", "Credit Cards")
        assert not ok
        assert "report line" in msg.lower()
    finally:
        gl.close()


# ---------------------------------------------------------------------------
# c2b  the pre-migration backup probe covers all user tables
# ---------------------------------------------------------------------------

#: One representative row per user table; each must make the probe say "this
#: database holds data that a migration could rewrite".
_USER_TABLE_ROWS = [
    ("sql_accounts",
     "INSERT INTO sql_accounts (name, account_type) VALUES ('Persisted', 'Asset')"),
    ("sql_transactions",
     "INSERT INTO sql_transactions (date, description) VALUES ('2026-01-01', 'x')"),
    ("sql_transaction_lines",
     "INSERT INTO sql_transaction_lines (tx_id, account_name) VALUES (1, 'Persisted')"),
    ("sql_transaction_history",
     "INSERT INTO sql_transaction_history (tx_id, change_type) VALUES (1, 'create')"),
    ("sql_account_events",
     "INSERT INTO sql_account_events (account_id, stored_name, event, changed_at, "
     "actor, surface, prev_hash, row_hash) "
     "VALUES (1, 'Persisted', 'baseline', 'now', 'system', 'migration', 'h1', 'h2')"),
    ("sql_category_rules",
     "INSERT INTO sql_category_rules (keyword, category) VALUES ('k', 'Persisted')"),
    ("sql_budget_envelopes",
     "INSERT INTO sql_budget_envelopes (category_name) VALUES ('Rent')"),
    ("sql_budget_income_plan",
     "INSERT INTO sql_budget_income_plan (month, expected_amount, created_at, "
     "updated_at) VALUES ('2026-01', '100.00', 'now', 'now')"),
    ("sql_budget_ledger",
     "INSERT INTO sql_budget_ledger (month, category_name, event_type, amount, "
     "created_at) VALUES ('2026-01', 'Rent', 'assign', '100.00', 'now')"),
    ("sql_period_locks",
     "INSERT INTO sql_period_locks (account_name, locked_through) "
     "VALUES ('Persisted', '2026-01-31')"),
    ("sql_period_lock_log",
     "INSERT INTO sql_period_lock_log (account_name, action) VALUES ('Persisted', 'lock')"),
    ("sql_statement_balances",
     "INSERT INTO sql_statement_balances (account_name, date, balance) "
     "VALUES ('Persisted', '2026-01-31', '1.00')"),
    ("sql_fx_rates",
     "INSERT INTO sql_fx_rates (rate_date, from_currency, to_currency, rate) "
     "VALUES ('2026-01-01', 'USD', 'CAD', '1.35')"),
    ("tax_profile",
     "INSERT INTO tax_profile (section_name, data_json, updated_at) "
     "VALUES ('personal', '{}', 'now')"),
]


@pytest.mark.parametrize(
    "table,statement",
    _USER_TABLE_ROWS,
    ids=[row[0] for row in _USER_TABLE_ROWS],
)
def test_migration_probe_sees_data_in_every_user_table(tmp_path, table, statement):
    gl = GeneralLedger(str(tmp_path / f"{table}.db"), DEK)
    try:
        _wipe_user_tables(gl)
        conn, cur = gl._connect()
        try:
            assert ledger._ledger_has_user_data(cur) is False
            cur.execute(statement)
            conn.commit()
            assert ledger._ledger_has_user_data(cur) is True, (
                f"a row in {table} must force a pre-migration safety backup"
            )
        finally:
            conn.close()
    finally:
        gl.close()


def test_migration_probe_on_empty_database_does_not_force_a_backup(tmp_path):
    conn, cur = open_ledger_connection(str(tmp_path / "empty.db"), DEK)
    try:
        assert ledger._ledger_has_user_data(cur) is False
    finally:
        conn.close()


def test_pending_migration_takes_safety_backup_for_accounts_only_database(tmp_path):
    """The card's exact scenario: accounts (and their labels) with no
    transactions. Opening it across a pending migration must write the
    pre-upgrade backup before rewriting anything."""
    db_path = tmp_path / "accounts_only.db"
    gl = GeneralLedger(str(db_path), DEK)
    try:
        assert gl.accounts, "a real install always has accounts"
        assert gl.transactions == []
    finally:
        gl.close()

    # Make the ledger look like it predates the migration runner, so both
    # migrations are pending again.
    conn, cur = open_ledger_connection(str(db_path), DEK)
    try:
        cur.execute("DELETE FROM sql_module_schema_version WHERE module = 'ledger'")
        conn.commit()
    finally:
        conn.close()

    reopened = GeneralLedger(str(db_path), DEK)
    try:
        assert reopened.accounts
    finally:
        reopened.close()

    backups = list(config.BACKUP_DIR.glob("pre_migration_ledger_v*.db"))
    assert backups, (
        "a pending migration over a database with accounts but no transactions "
        "must still take a safety backup"
    )
    assert all(p.stat().st_size > 0 for p in backups)
