"""
test_valuation_display.py -- what the holdings tables say about market value.

These pin Pro's current wording, tooltips and colours for each valuation
status (the rows are the shape portfolio_valuation.value_holdings returns), so
the text can move into the shared module without changing what anyone sees.
"""
from decimal import Decimal as D

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget

import portfolio_valuation as PV

DASH = "\u2014"


def _row(**kw):
    base = dict(status=PV.OK, price=D("12"), price_date="2026-11-16", price_currency=None,
                price_currency_source=None, stale=False, stale_days=2, quantity_held=D("10"),
                fx_rate=D("1"), market_value=D("120.00"), unrealized_gain=D("20.00"),
                unrealized_pct=D("20.00"))
    base.update(kw)
    return base


def _colour(item):
    brush = item.foreground()
    return None if brush.style() == Qt.BrushStyle.NoBrush else brush.color().name()


def _cells(row, base="CAD", first_col=1):
    import investments_tab
    table = QTableWidget(1, 6)
    investments_tab._set_valuation_cells(table, 0, row, base, first_col=first_col)
    out = []
    for c in range(first_col, first_col + 5):
        it = table.item(0, c)
        out.append((it.text(), it.toolTip(), _colour(it)))
    return out


GREEN, RED, YELLOW = "#008000", "#ff0000", "#808000"


def test_fully_valued_base_currency_row(qapp):
    price, date, value, gain, pct = _cells(_row())
    assert price == ("12", "", None)
    assert date == ("2026-11-16", "", None)
    assert value == ("120.00", "", None)
    assert gain == ("20.00", "", GREEN) and pct == ("20.00%", "", GREEN)


def test_loss_is_red(qapp):
    *_, gain, pct = _cells(_row(market_value=D("80.00"), unrealized_gain=D("-20.00"), unrealized_pct=D("-20.00")))
    assert gain == ("-20.00", "", RED) and pct == ("-20.00%", "", RED)


def test_zero_gain_has_no_colour(qapp):
    *_, gain, pct = _cells(_row(market_value=D("100.00"), unrealized_gain=D("0.00"), unrealized_pct=D("0.00")))
    assert gain[2] is None and pct[2] is None


def test_foreign_price_recorded_with_its_currency(qapp):
    price, _date, value, *_ = _cells(_row(price_currency="USD", price_currency_source="price",
                                          fx_rate=D("1.37"), market_value=D("164.40")))
    assert price == ("12 USD", "Quoted in USD (recorded with the price).", None)
    assert value == ("164.40", "10 x 12 USD x 1.37 = 164.40 CAD", None)


def test_foreign_price_from_the_holdings_own_setting(qapp):
    price, *_ = _cells(_row(price_currency="USD", price_currency_source="holding", fx_rate=D("1.37")))
    assert price[1] == "Quoted in USD (this holding's price-currency setting)."


def test_stale_price_date_is_flagged(qapp):
    _price, date, *_ = _cells(_row(stale=True, stale_days=12))
    assert date == ("2026-11-16", "This price is 12 days old.", YELLOW)


def test_no_price_shows_dashes_and_says_why(qapp):
    price, date, value, gain, pct = _cells(_row(status=PV.NO_PRICE, price=None, price_date=None, market_value=None,
                                                unrealized_gain=None, unrealized_pct=None))
    assert price[0] == DASH and date[0] == DASH and gain[0] == DASH and pct[0] == DASH
    assert value == (DASH, "No price on file for this symbol \u2014 import prices or use Refresh Prices.", None)


def test_missing_exchange_rate_shows_the_price_but_no_value(qapp):
    price, _d, value, gain, pct = _cells(_row(status=PV.NO_FX_RATE, price_currency="EUR", price_currency_source="price",
                                              fx_rate=None, market_value=None, unrealized_gain=None,
                                              unrealized_pct=None))
    assert price[0] == "12 EUR"
    assert value == (DASH, "No EUR->CAD exchange rate on file, so this can't be converted.", None)
    assert gain[0] == DASH and pct[0] == DASH


def test_closed_position_is_worth_zero(qapp):
    _p, _d, value, gain, pct = _cells(_row(status=PV.CLOSED, price=None, price_date=None, market_value=D("0.00"),
                                           unrealized_gain=D("0.00"), unrealized_pct=None, quantity_held=D("0")))
    assert value[0] == "0.00" and gain[0] == "0.00" and pct[0] == DASH


def test_cells_land_in_the_requested_columns(qapp):
    import investments_tab
    table = QTableWidget(1, 8)
    investments_tab._set_valuation_cells(table, 0, _row(), "CAD", first_col=3)
    assert [table.item(0, c) is not None for c in range(8)] == [False] * 3 + [True] * 5


# ------------------------------------------------------------ total line ---

def _totals(**kw):
    base = dict(as_of="2026-11-18", valued_count=2, unvalued_count=0, closed_count=0,
                cost_basis=D("1000.00"), market_value=D("1100.00"), unrealized_gain=D("100.00"),
                unrealized_pct=D("10.00"), unvalued_cost_basis=D("0"))
    base.update(kw)
    return base


def _total_text(totals, rows):
    import investments_tab
    return investments_tab._valuation_total_text(totals, rows)


def test_total_line_all_valued():
    assert _total_text(_totals(), 2) == (
        "2 holding(s) valued as of 2026-11-18: cost 1000.00, market value 1100.00, unrealized 100.00 (10.00%)")


def test_total_line_with_unvalued_holdings():
    text = _total_text(_totals(valued_count=1, unvalued_count=2, unvalued_cost_basis=D("300.00")), 3)
    assert text.endswith(" \u2014 2 holding(s) not valued (no price or exchange rate; cost 300.00)")
    assert text.startswith("1 holding(s) valued as of 2026-11-18")


def test_total_line_nothing_valued():
    text = _total_text(_totals(valued_count=0, unvalued_count=2, unvalued_cost_basis=D("500.00"), unrealized_pct=None), 2)
    assert text == "No holdings could be valued \u2014 2 holding(s) not valued (no price or exchange rate; cost 500.00)"


def test_total_line_without_a_percentage():
    assert "(" not in _total_text(_totals(unrealized_pct=None), 2).split("unrealized")[1]


def test_total_line_with_no_holdings():
    assert _total_text(_totals(valued_count=0), 0) == "No holdings yet."
