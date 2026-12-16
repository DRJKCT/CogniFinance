"""Price-history parsing: calendar-valid dates and finite prices only."""
from decimal import Decimal

import price_history
from price_history import _normalize_date, parse_price_csv_to_price_points


def test_impossible_price_dates_are_rejected():
    assert _normalize_date("2025-13-45") is None
    assert _normalize_date("2025-02-30") is None
    assert _normalize_date("2025-02-28") == "2025-02-28"
    assert _normalize_date("02/28/2025") == "2025-02-28"


def _write_prices(tmp_path, rows):
    path = tmp_path / "prices.csv"
    path.write_text("symbol,date,price\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return str(path)


def test_non_finite_prices_are_rejected(tmp_path):
    """NaN/Infinity parse as Decimal, but they are not prices: skip the row."""
    path = _write_prices(tmp_path, [
        "AAPL,2026-01-02,123.45",
        "AAPL,2026-01-03,NaN",
        "AAPL,2026-01-04,Infinity",
        "AAPL,2026-01-05,-Infinity",
    ])

    points = parse_price_csv_to_price_points(path)

    assert [(p.date, p.price) for p in points] == [("2026-01-02", Decimal("123.45"))]


def test_import_csv_stores_only_finite_prices(tmp_path):
    """End-to-end: a non-finite row never reaches sql_price_history."""
    from test_investment_multi_account import FakeGL

    db_dir = tmp_path / "gl"
    db_dir.mkdir()
    gl = FakeGL(str(db_dir))
    path = _write_prices(tmp_path, [
        "AAPL,2026-01-02,123.45",
        "AAPL,2026-01-03,NaN",
        "AAPL,2026-01-04,Infinity",
        "AAPL,2026-01-05,-Infinity",
    ])

    stored = price_history.import_csv(gl, path)

    assert stored == 1
    assert price_history.get_latest_price(gl, "AAPL") == Decimal("123.45")
    assert [row["price"] for row in price_history.get_price_history(gl, "AAPL")] == [Decimal("123.45")]
