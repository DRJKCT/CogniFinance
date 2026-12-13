"""
test_investment_rows.py -- the row builders in investment_support.py.

No Qt and no ledger: engine-shaped rows are written out by hand, so every
variant (each way a realized sale can be described, each superficial-loss
status, and crypto holdings/realized rows) is pinned with fixed text, tooltips
and tones.
"""
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

import investment_support as IS

DASH = "\u2014"


def lot(date, qty, cost, proceeds, gain):
    return {"date_acquired": date, "quantity": D(qty), "cost_basis": D(cost), "proceeds": D(proceeds),
            "realized_gain": D(gain)}


def sale(**kw):
    base = dict(kind="sale", symbol="AAPL", investment_account="Default", tax_status="taxable", date="2026-03-05",
                quantity=D(4), cost_basis=D("40.40"), proceeds=D("60.00"), realized_gain=D("19.60"),
                lot_count=1, pooled=False, acquired_first="2026-01-05", acquired_last="2026-01-05",
                lots=[lot("2026-01-05", 4, "40.40", "60.00", "19.60")])
    base.update(kw)
    return base


# ---------------------------------------------------------------- realized ---

def test_a_single_lot_sale():
    row = IS.realized_row(sale())
    assert {k: c.text for k, c in row.items()} == {
        "symbol": "AAPL", "account": "Default", "acquired": "2026-01-05", "sold": "2026-03-05", "quantity": "4",
        "cost_basis": "40.40", "proceeds": "60.00", "gain": "19.60"}
    assert row["acquired"].tooltip == "2026-01-05: 4 units, cost 40.40, proceeds 60.00, gain 19.60"
    assert all(c.tone is None for c in row.values())


def test_several_lots_bought_on_one_day_say_how_many():
    row = IS.realized_row(sale(lot_count=2, lots=[lot("2026-01-05", 2, "20", "30", "10"),
                                                  lot("2026-01-05", 2, "20", "30", "10")]))
    assert row["acquired"].text == "2026-01-05 (2 lots)"
    assert row["acquired"].tooltip.count("\n") == 1


def test_lots_from_different_days_are_called_various():
    row = IS.realized_row(sale(lot_count=2, acquired_first="2026-01-05", acquired_last="2026-02-05",
                               lots=[lot("2026-01-05", 2, "20", "30", "10"), lot("2026-02-05", 2, "40", "30", "-10")]))
    assert row["acquired"].text == "Various (2 lots)"
    assert row["acquired"].tooltip == ("2026-01-05: 2 units, cost 20, proceeds 30, gain 10\n"
                                       "2026-02-05: 2 units, cost 40, proceeds 30, gain -10")


def test_an_average_cost_sale_has_no_acquisition_date():
    row = IS.realized_row(sale(pooled=True, lots=[lot("2026-02-05", 3, "39.00", "60.00", "21.00")]))
    assert row["acquired"].text == "Pooled (ACB)"
    assert row["acquired"].tooltip == ("Average-cost sale: 3 units from one pooled lot, cost 39.00, proceeds 60.00, "
                                       "gain 21.00.\nAn average has no acquisition date.")


def test_a_sale_without_lot_detail_says_so():
    row = IS.realized_row(sale(lot_count=0, lots=[]))
    assert row["acquired"] == IS.Cell(DASH, "Lot detail wasn't recorded for this sale (it was made before lot "
                                            "tracking was added).")


def test_a_return_of_capital_excess_is_a_deemed_gain_with_no_quantity():
    row = IS.realized_row(sale(kind="roc_excess", lot_count=0, lots=[], quantity=D(0)))
    assert row["quantity"].text == DASH and row["acquired"].text == DASH
    assert row["acquired"].tooltip == ("Return of capital exceeded the remaining cost basis; the excess is a "
                                       "deemed capital gain.")


def test_losses_are_toned_and_sheltered_accounts_are_muted():
    row = IS.realized_row(sale(realized_gain=D("-5.00"), tax_status="sheltered"))
    assert row["gain"].tone == IS.TONE_LOSS and row["account"].tone == IS.TONE_MUTED
    assert IS.realized_row(sale(realized_gain=D("0.00")))["gain"].tone is None


def test_the_realized_footer_uses_the_screens_money_format():
    rows = [sale(realized_gain=D("19.60")), sale(realized_gain=D("-4.10"))]
    assert IS.realized_footer(rows) == "2 sale(s) shown \u2014 total realized: 15.50"
    assert IS.realized_footer(rows, money=lambda d: f"<{d}>") == "2 sale(s) shown \u2014 total realized: <15.50>"
    assert IS.realized_footer([]) == "No realized sales to show."


# ----------------------------------------------------------- distributions ---

def dist(**kw):
    base = dict(date="2026-03-05", symbol="AAPL", investment_account="Default", tax_status="taxable",
                dist_type="dividend", label="Dividend", reinvested=False, gross_amount=D("5.50"),
                withholding_tax=D("0.50"), net_amount=D("5.00"), basis_reduction=D("0.00"), excess_gain=D("0.00"))
    base.update(kw)
    return base


def test_a_dividend_row():
    row = IS.distribution_row(dist())
    assert {k: c.text for k, c in row.items()} == {
        "date": "2026-03-05", "symbol": "AAPL", "account": "Default", "type": "Dividend", "gross": "5.50",
        "withholding": "0.50", "net": "5.00", "basis_reduction": DASH, "gain": DASH}


def test_a_reinvested_dividend_says_so():
    assert IS.distribution_row(dist(reinvested=True))["type"].text == "Dividend (reinvested)"


def test_a_return_of_capital_shows_its_basis_effect():
    row = IS.distribution_row(dist(dist_type="return_of_capital", label="Return of capital",
                                   basis_reduction=D("260.60"), excess_gain=D("4739.40")))
    assert (row["basis_reduction"].text, row["gain"].text) == ("260.60", "4739.40")


def test_a_sheltered_distribution_is_muted():
    assert IS.distribution_row(dist(tax_status="sheltered"))["account"].tone == IS.TONE_MUTED


def test_the_distributions_footer_counts_income_but_not_return_of_capital():
    rows = [dist(), dist(gross_amount=D("4.50"), withholding_tax=D("0.25")),
            dist(dist_type="return_of_capital", gross_amount=D("100"), withholding_tax=D("0"))]
    assert IS.distributions_footer(rows) == "3 entries \u2014 income (gross) 10.00, withholding 0.75"
    assert IS.distributions_footer(rows[:1]) == "1 entry \u2014 income (gross) 5.50, withholding 0.50"
    assert IS.distributions_footer([]) == "No distributions recorded."


# ------------------------------------------------------------- holdings ---

def holding(**kw):
    base = dict(symbol="AAPL", investment_account="Default", tax_status="taxable", quantity_held=D("10"),
                average_cost_per_unit=D("10.10"), total_cost_basis=D("101.00"), cost_basis_method="FIFO",
                status="ok", price=D("12"), price_date="2026-11-16", price_currency=None,
                price_currency_source=None, stale=False, stale_days=2, fx_rate=D(1), market_value=D("120.00"),
                unrealized_gain=D("19.00"), unrealized_pct=D("18.81"))
    base.update(kw)
    return base


def test_a_holdings_row_has_every_column_the_screens_can_show():
    row = IS.holdings_row(holding(), "CAD")
    assert {k: c.text for k, c in row.items()} == {
        "symbol": "AAPL", "account": "Default", "qty": "10", "avg_cost": "10.10", "cost_basis": "101.00",
        "last_price": "12", "price_date": "2026-11-16", "market_value": "120.00", "unrealized": "19.00",
        "unrealized_pct": "18.81%", "method": "FIFO", "tax_status": "taxable"}
    assert row["unrealized"].tone == IS.TONE_GAIN


def test_a_sheltered_holding_mutes_its_account_and_status():
    row = IS.holdings_row(holding(tax_status="sheltered"), "CAD")
    assert row["account"].tone == row["tax_status"].tone == IS.TONE_MUTED
    assert IS.holdings_row(holding(), "CAD")["account"].tone is None


# --------------------------------------------------------------- crypto ---

def crypto_holding(**kw):
    base = dict(asset="BTC", wallet="Exchange", quantity_held=D("1.5"),
                average_cost_per_unit=D("20000"), total_cost_basis=D("30000.00"), cost_basis_method="FIFO",
                status="ok", price=D("25000"), price_date="2026-11-16", price_currency="USD",
                price_currency_source="price", stale=False, stale_days=2, fx_rate=D("1.40"),
                market_value=D("52500.00"), unrealized_gain=D("22500.00"), unrealized_pct=D("75.00"))
    base.update(kw)
    return base


def test_a_crypto_holdings_row_has_every_column_and_valuation_tooltip():
    row = IS.crypto_holdings_row(crypto_holding(), "CAD")
    assert {k: c.text for k, c in row.items()} == {
        "asset": "BTC", "wallet": "Exchange", "qty": "1.5", "avg_cost": "20000", "cost_basis": "30000.00",
        "last_price": "25000 USD", "price_date": "2026-11-16", "market_value": "52500.00",
        "unrealized": "22500.00", "unrealized_pct": "75.00%", "method": "FIFO"}
    assert row["unrealized"].tone == IS.TONE_GAIN
    assert row["market_value"].tooltip == "1.5 x 25000 USD x 1.40 = 52500.00 CAD"


def test_a_crypto_realized_row_and_loss_tone():
    gain_row = IS.crypto_realized_row({
        "asset": "BTC", "wallet": "Exchange", "date": "2026-02-05",
        "quantity": D("0.5"), "cost_basis": D("10000.00"), "proceeds": D("15000.00"), "realized_gain": D("5000.00"),
    })
    assert {k: c.text for k, c in gain_row.items()} == {
        "asset": "BTC", "wallet": "Exchange", "date": "2026-02-05",
        "quantity": "0.5", "cost_basis": "10000.00", "proceeds": "15000.00", "gain": "5000.00"}
    assert gain_row["gain"].tone is None

    loss_row = IS.crypto_realized_row({
        "asset": "ETH", "wallet": "Cold", "date": "2026-02-06",
        "quantity": D("0.01"), "cost_basis": D("20.00"), "proceeds": D("0.00"), "realized_gain": D("-20.00"),
    })
    assert loss_row["gain"].tone == IS.TONE_LOSS


# ------------------------------------------------------------ superficial ---

def sup(**kw):
    base = dict(realized_id=7, sale_date="2026-01-20", symbol="AAPL", investment_account="Default",
                loss=D("200.00"), sold=D("10"), acquired=D("10"), held_at_end=D("10"), denied=D("200.00"),
                applied=D("0.00"), pending=D("200.00"), permanent=D("0.00"), status="pending", reliable=True,
                window_start="2025-12-21", window_end="2026-02-19", review_reasons=[],
                targets=[{"amount": D("200.00"), "kind": "own", "investment_account": "Default", "taxable": True}])
    base.update(kw)
    return base


def test_a_pending_superficial_loss():
    row = IS.superficial_row(sup())
    assert row["_key"] == 7
    assert {k: c.text for k, c in row.items() if k != "_key"} == {
        "sold": "2026-01-20", "symbol": "AAPL", "account": "Default", "loss": "200.00", "counts": "10 / 10 / 10",
        "denied": "200.00", "added": "0.00", "pending": "200.00", "permanent": "0.00", "status": "Add to cost base"}
    assert row["status"].tone == IS.TONE_PENDING
    assert row["status"].tooltip == "Window 2025-12-21 to 2026-02-19 (sold 10, bought in the window 10, held at the end 10). Goes to: 200.00 -> Default (taxable)."


@pytest.mark.parametrize("status,text,tone", [
    ("pending", "Add to cost base", IS.TONE_PENDING), ("applied", "Added", IS.TONE_DONE),
    ("permanent", "Permanently denied", IS.TONE_MUTED), ("review", "Review needed", IS.TONE_REVIEW)])
def test_each_superficial_status_has_its_wording_and_tone(status, text, tone):
    cell = IS.superficial_row(sup(status=status))["status"]
    assert (cell.text, cell.tone) == (text, tone)


def test_where_a_denied_loss_goes_is_spelled_out():
    row = IS.superficial_row(sup(targets=[
        {"amount": D("100"), "kind": "affiliated", "investment_account": None, "taxable": False},
        {"amount": D("60"), "kind": "own", "investment_account": "TFSA", "taxable": False},
        {"amount": D("40"), "kind": "own", "investment_account": None, "taxable": True}]))
    assert row["status"].tooltip == ("Window 2025-12-21 to 2026-02-19 (sold 10, bought in the window 10, held at the end 10). Goes to: 100 -> an affiliated person; "
                                     "60 -> TFSA (sheltered); 40 -> other units.")


def test_unreliable_history_is_flagged_with_the_reasons():
    cell = IS.superficial_row(sup(reliable=False, status="review", review_reasons=["Sales exceed purchases."]))["status"]
    assert cell.text == "Review needed (history incomplete)"
    assert cell.tooltip.endswith("\nSales exceed purchases.")


def test_the_superficial_footer():
    assert IS.superficial_footer([]) == "No superficial losses."
    assert IS.superficial_footer([sup(status="applied")]) == "All superficial losses are dealt with."
    assert IS.superficial_footer([sup(), sup(status="review"), sup(status="permanent")]) == \
        "2 superficial loss(es) need attention."


def test_a_new_loss_is_announced_once_and_never_for_ones_already_seen():
    rows = [sup()]
    seen = IS.superficial_attention_keys(rows)
    assert seen == {(7, "200.00")}
    assert IS.new_superficial_message(rows, seen) is None
    message = IS.new_superficial_message([sup(), sup(realized_id=9, symbol="XYZ", sale_date="2026-02-02")], seen)
    assert message.startswith("Part of a loss on XYZ (sold 2026-02-02) is now denied under the superficial loss rule")
    assert IS.new_superficial_message([sup(status="applied")], set()) is None       # only things needing attention count


# ----------------------------------------------------------- applying one ---

class FakeSuperficialEngine:
    def __init__(self):
        self.calls = []

    def apply_superficial_loss(self, realized_id, force=False):
        self.calls.append((realized_id, force))
        return True, "Added 200.00 to the cost base."


def test_a_reliable_loss_is_applied_without_asking():
    eng = FakeSuperficialEngine()
    assert IS.apply_superficial_loss(eng, [sup()], 7) == IS.FormResult(IS.OK, "Added 200.00 to the cost base.")
    assert eng.calls == [(7, False)]


def test_an_unreliable_history_asks_first_and_forces_only_after_a_yes():
    eng = FakeSuperficialEngine()
    rows = [sup(reliable=False, status="review", review_reasons=["Sales exceed purchases.", "A split is missing."])]
    ask = IS.apply_superficial_loss(eng, rows, 7)
    assert ask == IS.FormResult(
        IS.CONFIRM,
        "The recorded history for this symbol doesn't fully add up:\n\nSales exceed purchases.\nA split is missing."
        "\n\nThe amounts below are a best estimate. Add the loss to the cost base anyway?",
        "History may be incomplete")
    assert eng.calls == []
    assert IS.apply_superficial_loss(eng, rows, 7, confirmed=True).ok
    assert eng.calls == [(7, True)]


def test_a_sale_that_is_no_longer_listed_is_left_to_the_engine():
    eng = FakeSuperficialEngine()
    IS.apply_superficial_loss(eng, [], 99)
    assert eng.calls == [(99, False)]


# ----------------------------------------------------------- affiliated / dates ---

def test_an_affiliated_purchase_row():
    row = IS.affiliated_row({"id": 3, "date": "2026-01-22", "symbol": "SUP", "quantity": D("3.00"), "note": "spouse"})
    assert row["_key"] == 3
    assert {k: c.text for k, c in row.items() if k != "_key"} == {
        "date": "2026-01-22", "symbol": "SUP", "units": "3", "note": "spouse"}


@pytest.mark.parametrize("text,expected", [("2026-03-05", "2026-03-05"), ("  2026-03-05 ", "2026-03-05"), ("", None),
                                           ("junk", None), ("2026-13-45", None), ("05/03/2026", None)])
def test_filter_dates_must_be_valid_iso_or_are_ignored(text, expected):
    assert IS.parse_iso_date(text) == expected


# ------------------------------------------------------------------- lots ---

def open_lot(id_, date, qty, cost):
    return SimpleNamespace(id=id_, date_acquired=date, quantity=D(qty), cost_basis_per_unit=D(cost))


def test_an_open_lot_row():
    row = IS.lot_row(open_lot("12", "2026-01-05", "10", "10.1000"))
    assert {k: c.text for k, c in row.items()} == {
        "acquired": "2026-01-05", "quantity": "10", "cost_unit": "10.1000", "cost_basis": "101.00"}
    assert row["acquired"].tooltip == ""


def test_the_cost_of_a_lot_is_rounded_to_the_cent():
    assert IS.lot_row(open_lot("1", "2026-01-05", "3", "3.3333"))["cost_basis"].text == "10.00"      # 9.9999
    assert IS.lot_row(open_lot("1", "2026-01-05", "0.5", "3.3333"))["cost_basis"].text == "1.67"     # 1.66665


def test_an_average_cost_lot_does_not_pretend_to_have_an_acquisition_date():
    stored = IS.lot_row(open_lot("17", "2026-02-05", "20", "15.05"), pooled=True)       # how the engine stores it
    assert stored["acquired"] == IS.Cell("Pooled (ACB)",
                                         "An average has no acquisition date. Last added to on 2026-02-05.")
    synthetic = IS.lot_row(open_lot("ACB-POOL", "2026-02-05", "20", "15.05"))           # the matcher's own id
    assert synthetic["acquired"].text == "Pooled (ACB)"


def test_the_lots_footer():
    lots = [open_lot("1", "2026-01-05", "10", "10.10"), open_lot("2", "2026-02-05", "2.5", "20")]
    assert IS.lots_footer(lots) == "2 open lot(s) \u2014 12.5 units, cost 151.00"
    assert IS.lots_footer([]) == "No open lots."