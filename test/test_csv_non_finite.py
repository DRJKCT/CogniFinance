"""Low-severity backlog: non-finite CSV numbers and invalid dates rejected."""
from decimal import Decimal

import csv_transaction_import as csvi


def test_non_finite_decimal_is_rejected():
    assert csvi._decimal_or_none("NaN") is None
    assert csvi._decimal_or_none("Infinity") is None
    assert csvi._decimal_or_none("-Infinity") is None
    assert csvi._decimal_or_none("12.34") == Decimal("12.34")


def test_impossible_calendar_dates_are_rejected():
    assert csvi._normalize_date("2025-13-45") is None
    assert csvi._normalize_date("2025-02-30") is None
    assert csvi._normalize_date("2025-02-28") == "2025-02-28"
