"""Low-severity backlog: price-history dates are calendar-validated."""
from price_history import _normalize_date


def test_impossible_price_dates_are_rejected():
    assert _normalize_date("2025-13-45") is None
    assert _normalize_date("2025-02-30") is None
    assert _normalize_date("2025-02-28") == "2025-02-28"
    assert _normalize_date("02/28/2025") == "2025-02-28"
