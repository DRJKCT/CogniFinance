"""
test_simple_mode_contract.py

Enforcement half of Simple Mode participation. Every sidebar tab must
be declared in simple_mode.TAB_MODE_REGISTRY; exemptions without a
reason are bugs; the contract text is the design-time guide.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import simple_mode

SIDEBAR_TABS = [
    "Overview", "Reconciliation", "Transactions", "Add/Edit",
    "Budgets", "Recurring", "Investments", "Charts", "Reports",
    "Accounts", "Balance Sheet", "Category Rules", "Taxes",
    "Mobile Sync", "Logs", "Audit Log", "Settings",
]
VALID_STATUSES = {
    simple_mode.STATUS_SIMPLIFIED,
    simple_mode.STATUS_ALREADY_SIMPLE,
    simple_mode.STATUS_PRO_ONLY,
    simple_mode.STATUS_PENDING,
}


def test_every_sidebar_tab_registered():
    registered = set(simple_mode.TAB_MODE_REGISTRY)
    missing = [n for n in SIDEBAR_TABS if n not in registered]
    assert not missing, f"Tabs missing from registry (would silently ignore mode): {missing}"


def test_no_extra_registry_entries():
    extra = [n for n in simple_mode.TAB_MODE_REGISTRY if n not in SIDEBAR_TABS]
    assert not extra, f"Extra registry entries: {extra}"


def test_all_statuses_valid():
    for name, (status, reason) in simple_mode.TAB_MODE_REGISTRY.items():
        assert status in VALID_STATUSES, f"Tab '{name}' unknown status '{status}'"


def test_exemptions_have_non_empty_reason():
    for name, (status, reason) in simple_mode.TAB_MODE_REGISTRY.items():
        if status in (simple_mode.STATUS_PRO_ONLY, simple_mode.STATUS_PENDING):
            assert reason and len(reason.strip()) > 5, (
                f"Tab '{name}' is '{status}' but has no real reason."
            )


def test_ledger_mode_string():
    assert simple_mode.ledger_mode(True) == "simple"
    assert simple_mode.ledger_mode(False) == "pro"


def test_unsimplified_disclosure_contains_all():
    desc = simple_mode.describe_unsimplified()
    for name in simple_mode.unsimplified_tabs():
        assert name in desc, f"Unsimplified tab '{name}' missing from disclosure text."


def test_simple_fanout_count_matches_pooled_scope(tmp_path):
    """Confirm ledger.py rate_pattern mode='simple' fans out by
    merchant_display, and the returned count equals the scope of
    granular patterns sharing that display -- including any below
    the occurrence floor, because the simple-mode update does not
    filter by floor.
    """
    import re

    from ledger import (
        MERCHANT_MEMORY_MIN_OCCURRENCES,
        GeneralLedger,
        open_ledger_connection,
    )

    # This test verifies the contract between disclosure and write: the
    # user is told "applies to N locations"; the ledger writes to exactly
    # the granular rows sharing merchant_display. Any mismatch means
    # either the disclosure is false or the write is incomplete.
    assert MERCHANT_MEMORY_MIN_OCCURRENCES >= 2, (
        "the fixture needs a real below-floor occurrence count"
    )

    dek = "00" * 32
    db_path = tmp_path / "fanout.db"
    gl = GeneralLedger(str(db_path), dek)
    assert gl.set_base_currency("CAD")[0]

    display = "Bean Machine"
    category = "Dining"
    above_floor_key = "bean-machine-a"   # at the floor
    below_floor_key = "bean-machine-b"   # deliberately under the floor

    next_row = 1

    def seed(merchant_key, occurrences):
        nonlocal next_row
        for _ in range(occurrences):
            # Arbitrary draft ids: the draft table is staging only and the
            # pattern row is what rate_pattern fans out over.
            tx_id = line_id = next_row
            next_row += 1
            ok, msg = gl.record_merchant_draft(
                tx_id, line_id, f"{display} raw", merchant_key, display, category
            )
            assert ok, msg
            ok, msg = gl.confirm_merchant_draft(tx_id, line_id, category)
            assert ok, msg

    seed(above_floor_key, MERCHANT_MEMORY_MIN_OCCURRENCES)
    seed(below_floor_key, MERCHANT_MEMORY_MIN_OCCURRENCES - 1)

    # The Simple Mode read path is what the UI discloses the scope from.
    [pooled] = [
        row for row in gl.get_merchant_patterns(mode="simple")
        if row["merchant_display"] == display and row["category"] == category
    ]
    assert pooled["pooled_count"] == 2
    assert pooled["occurrences"] == 2 * MERCHANT_MEMORY_MIN_OCCURRENCES - 1

    ok, msg = gl.rate_pattern(above_floor_key, category, "green", mode="simple")
    assert ok, msg

    match = re.search(r"Rated (\d+) pattern", msg)
    assert match, f"rate_pattern no longer reports its fan-out count: {msg!r}"
    assert int(match.group(1)) == pooled["pooled_count"], (
        f"the user is told the action covers {pooled['pooled_count']} locations, "
        f"but the ledger reported {msg!r}"
    )

    # Durability: every granular row sharing the display is rated, including
    # the one below the occurrence floor.
    conn, cur = open_ledger_connection(str(db_path), dek)
    try:
        cur.execute(
            "SELECT merchant_key, rating FROM sql_merchant_pattern "
            "WHERE merchant_display = ? AND category = ? ORDER BY merchant_key",
            (display, category),
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    assert [key for key, _rating in rows] == [above_floor_key, below_floor_key]
    assert all(rating == "green" for _key, rating in rows)
