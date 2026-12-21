"""
test_review_queue_data.py -- the Simple Review queue's eligibility and counts.

One predicate, ``is_reviewable(tx, ledger)``, decides what is in the queue:
unreconciled rows, not voided and not a reversal, not a pending mobile row,
and not in a locked period. ``count_locked`` is the same predicate without
the lock check, intersected with the ledger's lock.
"""
from datetime import date

from ledger import GeneralLedger
from ui_helpers import get_signed_display_amount

import money_data

DEK = "ab" * 32
TODAY = date(2026, 3, 2)


def _fresh(path):
    gl = GeneralLedger(str(path), DEK)
    assert gl.set_base_currency("CAD")[0]
    for name, kind in (("Chequing", "Asset"),):
        ok, msg = gl.create_account(name, kind)
        assert ok, msg
    return gl


def _post(gl, day, desc, amount, imported_id=None):
    ok, msg = gl.record_transaction(
        day, desc,
        [("Groceries", str(amount), "0"), ("Chequing", "0", str(amount))],
        imported_id=imported_id)
    assert ok, msg
    return next(t for t in gl.transactions if t.description == desc)


def _by_id(gl, tx_id):
    return next(t for t in gl.transactions if t.id == tx_id)


# ---------------------------------------------------------------- predicate

def test_a_normal_unreconciled_row_is_reviewable(tmp_path):
    gl = _fresh(tmp_path / "normal.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)

    assert money_data.is_reviewable(tx, gl) is True


def test_a_reconciled_row_is_not_reviewable(tmp_path):
    gl = _fresh(tmp_path / "reconciled.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    assert gl.mark_reconciled(tx.id, True) is True

    assert money_data.is_reviewable(_by_id(gl, tx.id), gl) is False


def test_a_voided_original_and_its_reversal_are_not_reviewable(tmp_path):
    gl = _fresh(tmp_path / "voided.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    ok, msg = gl.void_transaction(tx.id)
    assert ok, msg

    original = _by_id(gl, tx.id)
    reversal = next(t for t in gl.transactions if t.reverses_tx_id == tx.id)
    assert original.is_voided is True
    assert money_data.is_reviewable(original, gl) is False
    assert money_data.is_reviewable(reversal, gl) is False


def test_a_locked_row_is_not_reviewable_but_is_counted_as_locked(tmp_path):
    gl = _fresh(tmp_path / "locked.db")
    tx = _post(gl, "2026-01-15", "Coffee", 4)
    ok, msg = gl.lock_period("Chequing", "2026-01-31")
    assert ok, msg
    locked = _by_id(gl, tx.id)

    assert money_data.is_reviewable(locked, gl) is False
    # The private helper with the lock check off still sees it as eligible:
    assert money_data._eligible_unreviewed(locked, gl, check_lock=False) is True
    assert money_data.count_locked(gl) == 1
    assert money_data.count_reviewable(gl) == 0


def test_a_pending_mobile_row_is_not_reviewable(tmp_path):
    gl = _fresh(tmp_path / "mobile.db")
    tx = _post(gl, "2026-01-01", "Phone scan", 4, imported_id="android_abc123")

    assert money_data.is_reviewable(tx, gl) is False
    assert money_data.count_reviewable(gl) == 0


# ------------------------------------------------------------------- counts

def test_counts_separate_reviewable_rows_from_locked_eligible_rows(tmp_path):
    """Locked and unlocked eligible rows produce different numbers."""
    gl = _fresh(tmp_path / "counts.db")
    _post(gl, "2026-02-01", "unlocked one", 4)
    _post(gl, "2026-03-01", "unlocked two", 5)
    _post(gl, "2026-01-10", "locked one", 6)
    reconciled = _post(gl, "2026-01-02", "reconciled", 7)
    gl.mark_reconciled(reconciled.id, True)

    ok, msg = gl.lock_period("Chequing", "2026-01-31")
    assert ok, msg

    assert money_data.count_reviewable(gl) == 2
    assert money_data.count_locked(gl) == 1
    assert money_data.count_reviewable(gl) != money_data.count_locked(gl)


def test_counts_are_zero_on_an_empty_ledger(tmp_path):
    gl = _fresh(tmp_path / "empty.db")

    assert money_data.count_reviewable(gl) == 0
    assert money_data.count_locked(gl) == 0
    data = money_data.build_money_data(
        gl, TODAY, get_signed_display_amount, period="all",
        reviewable_only=True, limit=50)
    assert data.days == []
    assert data.shown == 0
    assert data.total == 0
    assert data.hidden_count == 0


# -------------------------------------------------------------- review page

def _seed_mixed(gl):
    _post(gl, "2026-01-01", "first", 4)
    _post(gl, "2026-02-01", "second", 5)
    _post(gl, "2026-03-01", "third", 6)
    reconciled = _post(gl, "2026-01-15", "reconciled", 7)
    gl.mark_reconciled(reconciled.id, True)
    voided = _post(gl, "2026-02-15", "voided", 8)
    gl.void_transaction(voided.id)
    _post(gl, "2026-02-20", "phone", 9, imported_id="android_xyz")
    return gl


def test_reviewable_only_filters_and_totals_agree_with_the_count(tmp_path):
    gl = _seed_mixed(_fresh(tmp_path / "page.db"))

    data = money_data.build_money_data(
        gl, TODAY, get_signed_display_amount, period="all",
        reviewable_only=True, limit=50)

    ids = [row.tx_id for day in data.days for row in day.rows]
    descriptions = [row.description for day in data.days for row in day.rows]
    assert descriptions == ["third", "second", "first"]   # newest first
    assert data.total == len(ids) == money_data.count_reviewable(gl) == 3
    assert data.shown == 3
    assert data.hidden_count == 0
    assert "reconciled" not in descriptions
    assert "voided" not in descriptions
    assert "phone" not in descriptions


def test_reviewable_only_applies_the_limit_after_the_predicate(tmp_path):
    gl = _fresh(tmp_path / "limit.db")
    for day in range(1, 5):
        _post(gl, f"2026-01-{day:02d}", f"row {day}", day * 2)

    data = money_data.build_money_data(
        gl, TODAY, get_signed_display_amount, period="all",
        reviewable_only=True, limit=2)

    assert data.total == 4
    assert data.shown == 2
    assert len([row for day in data.days for row in day.rows]) == 2


def test_the_default_money_path_still_hides_void_and_reversal_rows(tmp_path):
    """The existing Money semantics are untouched by the review path."""
    gl = _fresh(tmp_path / "default.db")
    keep = _post(gl, "2026-01-01", "keep", 4)
    gone = _post(gl, "2026-01-02", "gone", 5)
    gl.void_transaction(gone.id)

    data = money_data.build_money_data(
        gl, TODAY, get_signed_display_amount, period="all")

    ids = [row.tx_id for day in data.days for row in day.rows]
    assert ids == [keep.id]
    assert data.total == 1
    assert data.hidden_count == 2      # the voided original and its reversal
