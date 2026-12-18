"""
test_price_history_tiebreak_currency.py -- one latest price, deterministic.

Several sources can store a price for the same day, and two currencies can
hold prices for the same symbol. get_latest_price used to return whichever row
the database happened to pick on a date tie and had no way to say which
currency it wanted, so a USD quote could be used for a CAD holding.
"""
from decimal import Decimal

import price_history
from test_investment_multi_account import FakeGL

D = Decimal


def _ledger(tmp_path):
    db_dir = tmp_path / "gl"
    db_dir.mkdir()
    return FakeGL(str(db_dir))


def test_a_same_date_tie_breaks_on_the_newest_stored_row(tmp_path):
    gl = _ledger(tmp_path)
    price_history.record_price(gl, "AAPL", "2026-01-02", D("100"), "csv_import")
    price_history.record_price(gl, "AAPL", "2026-01-02", D("200"), "manual")

    assert price_history.get_latest_price(gl, "AAPL") == D("200")


def test_latest_price_can_be_restricted_to_one_currency(tmp_path):
    gl = _ledger(tmp_path)
    price_history.record_price(gl, "AAPL", "2026-01-01", D("100"), "csv_import", "USD")
    price_history.record_price(gl, "AAPL", "2026-01-02", D("150"), "manual", "CAD")

    # Unfiltered: the newest row wins.
    assert price_history.get_latest_price(gl, "AAPL") == D("150")
    # Filtered: the USD and CAD quotes no longer compete.
    assert price_history.get_latest_price(gl, "AAPL", currency="USD") == D("100")
    assert price_history.get_latest_price(gl, "AAPL", currency="CAD") == D("150")
    assert price_history.get_latest_price(gl, "AAPL", currency="GBP") is None


def test_the_latest_point_reports_the_currency_it_came_from(tmp_path):
    gl = _ledger(tmp_path)
    price_history.record_price(gl, "AAPL", "2026-01-01", D("100"), "csv_import", "USD")
    price_history.record_price(gl, "AAPL", "2026-01-02", D("150"), "manual", "CAD")

    point = price_history.get_latest_price_point(gl, "AAPL", currency="USD")

    assert point is not None
    assert point.price == D("100")
    assert point.currency == "USD"
