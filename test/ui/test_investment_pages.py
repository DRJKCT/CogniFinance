"""
test_investment_pages.py -- the shared read-only pages (investment_pages.py),
tested directly on a real engine, and on both screens.

Expected values are fixed numbers worked out by hand (see SCENARIO below), not
"the two screens agree": the pages are shared, so a bug in one would show up
identically on both screens.
"""
import csv
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

import investment_pages as P
import ui_support as S
from ui_drivers import FACTORIES

J, F, M = "2026-01-05", "2026-02-05", "2026-03-05"
DASH = "\u2014"


def engine(gl):
    from investment_engine import InvestmentEngine
    return InvestmentEngine(gl)


def crypto_engine(gl):
    from crypto_engine import CryptoEngine
    return CryptoEngine(gl)


def scenario(gl):
    """AAPL in two accounts. By hand:
      Default (FIFO): buy 10 @ 10 + 1 fee (10.10/unit), buy 10 @ 20; sell 4 @ 15 -> cost 40.40, gain 19.60.
      TFSA (ACB, sheltered): buy 5 @ 12 and 5 @ 14 = 130 / 10 = 13 each; sell 3 @ 20 -> cost 39, gain 21.00;
        7 left, cost 91.
      Dividend 5.50 (withholding 0.50) in Default; a 5000 return of capital in Default that exceeds its
      remaining cost basis (60.60 + 200 = 260.60) -> a deemed gain of 4739.40 and a cost basis of 0.
      Price 12 -> Default 16 units = 192.00; TFSA 7 units = 84.00."""
    import price_history
    S.seed_investment_accounts(gl, "TFSA")
    e = S.seed_holding(gl, "AAPL", "Default", "FIFO")
    S.seed_holding(gl, "AAPL", "TFSA", "ACB")
    for step in (
        e.buy("AAPL", J, D(10), D(10), S.CASH, fees=D(1), investment_account="Default"),
        e.buy("AAPL", F, D(10), D(20), S.CASH, investment_account="Default"),
        e.buy("AAPL", J, D(5), D(12), S.CASH, investment_account="TFSA"),
        e.buy("AAPL", F, D(5), D(14), S.CASH, investment_account="TFSA"),
        e.sell("AAPL", M, D(4), D(15), S.CASH, investment_account="Default"),
        e.sell("AAPL", M, D(3), D(20), S.CASH, investment_account="TFSA"),
        e.record_distribution("AAPL", M, D("5.50"), S.CASH, dist_type="dividend", withholding_tax=D("0.50"),
                              investment_account="Default"),
        e.record_return_of_capital("AAPL", "2026-03-26", D(5000), S.CASH, investment_account="Default"),
    ):
        assert step[0], step
    price_history.record_price(gl, "AAPL", "2026-11-18", D("12"), "manual")
    return e


def crypto_scenario(gl):
    import price_history
    e = S.seed_crypto(gl, wallets=("Exchange", "Cold"), asset="BTC", holding_wallets=("Exchange", "Cold"))
    for step in (
        e.buy("BTC", "Exchange", J, D(1), D(20000), S.CASH, fees=D(10)),
        e.buy("BTC", "Exchange", F, D(1), D(25000), S.CASH),
        e.sell("BTC", "Exchange", M, D("0.5"), D(30000), S.CASH),
    ):
        assert step[0], step
    price_history.record_price(gl, "BTC", "2026-11-18", D("26000"), "manual")
    return e


def superficial_scenario(gl):
    """SUP: bought 10 @ 100, sold at 80 (a 200 loss), bought 10 back five days later."""
    e = S.seed_holding(gl, "SUP")
    for step in (e.buy("SUP", "2026-01-02", D(10), D(100), S.CASH),
                 e.sell("SUP", "2026-01-20", D(10), D(80), S.CASH),
                 e.buy("SUP", "2026-01-25", D(10), D(80), S.CASH)):
        assert step[0], step
    return e


def page(cls, gl, **kw):
    return cls(gl, engine(gl), **kw)


def cells(table, row):
    return [table.item(row, c).text() for c in range(table.columnCount())]


def headers(table):
    return [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]


# ------------------------------------------------------------------ columns ---

def test_column_presets_have_the_headers_each_screen_shows(qapp, gl):
    assert headers(page(P.HoldingsPage, gl, columns=P.HOLDINGS_FULL).table) == [
        "Symbol", "Account", "Qty Held", "Avg Cost/Unit", "Cost Basis", "Last Price", "Price Date", "Market Value",
        "Unrealized", "Unrealized %", "Method", "Tax Status"]
    assert headers(page(P.HoldingsPage, gl, columns=P.HOLDINGS_COMPACT).table) == [
        "Symbol", "Account", "Qty Held", "Avg Cost/Unit", "Cost Basis", "Last Price", "Market Value", "Unrealized",
        "Method", "Tax Status"]
    assert headers(page(P.RealizedPage, gl).table) == [
        "Symbol", "Account", "Acquired", "Sold", "Quantity", "Cost Basis", "Proceeds", "Realized Gain"]
    assert headers(page(P.RealizedPage, gl, columns=P.REALIZED_COMPACT).table) == [
        "Symbol", "Account", "Acquired", "Sold", "Quantity", "Cost Basis", "Realized Gain"]
    assert headers(page(P.DistributionsPage, gl).table) == [
        "Date", "Symbol", "Account", "Type", "Gross", "Withholding", "Net", "Basis Reduction", "Gain"]
    assert headers(page(P.SuperficialPage, gl).table) == [
        "Sold", "Symbol", "Account", "Loss", "Sold / Bought / Held", "Denied", "Added to Cost Base", "Still to Add",
        "Permanently Denied", "Status"]


def test_every_preset_column_exists_in_its_row_builder(qapp, gl):
    scenario(gl)
    for cls, columns in ((P.HoldingsPage, P.HOLDINGS_FULL), (P.RealizedPage, P.REALIZED_FULL),
                         (P.DistributionsPage, P.DISTRIBUTIONS_FULL)):
        p = page(cls, gl, columns=columns)
        p.refresh()
        assert p.table.rowCount() > 0 and all(p.table.item(0, c) for c in range(len(columns)))


# ------------------------------------------------------------------ holdings ---

def test_the_holdings_page_shows_cost_price_value_and_gain(qapp, gl):
    scenario(gl)
    p = page(P.HoldingsPage, gl)
    p.refresh()
    assert cells(p.table, 0) == ["AAPL", "Default", "16.00", "0", "0.00", "12", "2026-11-18", "192.00", "192.00",
                                 DASH, "FIFO", "taxable"]
    assert cells(p.table, 1) == ["AAPL", "TFSA", "7.00", "13", "91.00", "12", "2026-11-18", "84.00", "-7.00",
                                 "-7.69%", "ACB", "sheltered"]
    assert p.table.item(1, 8).foreground().color().name() == "#ff0000"           # a loss is red
    assert p.table.item(1, 1).foreground().color().name() == "#a0a0a4"          # a sheltered account is grey


def test_the_holdings_total_line_values_only_what_has_a_price(qapp, gl):
    scenario(gl)
    p = page(P.HoldingsPage, gl)
    p.refresh()
    assert p.total_label.text().startswith("2 holding(s) valued as of ")
    assert p.total_label.text().endswith(": cost 91.00, market value 276.00, unrealized 185.00 (203.30%)")
    assert p.total_label.objectName() == "Muted"


def test_picking_a_row_announces_its_symbol_but_restoring_one_does_not(qapp, gl):
    S.seed_holding(gl, "AAA")
    S.seed_holding(gl, "BBB")
    p = page(P.HoldingsPage, gl, compact=True)
    p.refresh()
    picked = []
    p.holding_selected.connect(picked.append)
    p.table.selectRow(1)
    assert picked == ["BBB"] and p.selected_symbol() == "BBB"
    assert p.restore_selection("AAA") == "AAA" and picked == ["BBB"]             # restoring is silent
    assert p.selected_symbol() == "AAA"
    assert p.restore_selection("GONE") == "AAA"                                  # unknown: the first row
    p.refresh()
    assert p.selected_symbol() is None or picked == ["BBB"]                      # a refresh never announces


def test_restoring_a_selection_on_an_empty_page(qapp, gl):
    p = page(P.HoldingsPage, gl)
    p.refresh()
    assert p.restore_selection("AAA") is None and p.selected_symbol() is None


def test_a_compact_holdings_table_hides_the_row_numbers(qapp, gl):
    assert page(P.HoldingsPage, gl, compact=True).table.verticalHeader().isHidden()
    assert not page(P.HoldingsPage, gl).table.verticalHeader().isHidden()


# ------------------------------------------------------------------ crypto pages ---

def test_crypto_holdings_page_shows_market_value_and_unrealized(qapp, gl):
    crypto_scenario(gl)
    p = P.CryptoHoldingsPage(gl, crypto_engine(gl), P.CRYPTO_HOLDINGS_FULL)
    p.refresh()
    # Exchange: 0.5 @ 20010 + 1 @ 25000 = 1.5 BTC, cost 35005.00, value 1.5 * 26000 = 39000.00, gain 3995.00
    assert cells(p.table, 0)[:8] == ["BTC", "Exchange", "1.5", "23336.6667", "35005.00",
                                     "26000", "2026-11-18", "39000.00"]
    assert cells(p.table, 0)[8] == "3995.00"
    assert cells(p.table, 1)[0:3] == ["BTC", "Cold", "0"]


def test_crypto_lots_page_shows_open_lots_for_selected_wallet(qapp, gl):
    crypto_scenario(gl)
    p = P.CryptoLotsPage(gl, crypto_engine(gl))
    p.show_position("BTC", "Exchange")
    assert p.title_label.text() == "Open lots \u2014 BTC [Exchange]"
    assert [cells(p.table, r) for r in range(p.table.rowCount())] == [
        [J, "0.5", "20010.0000", "10005.00"],
        [F, "1", "25000.0000", "25000.00"],
    ]
    p.show_position("BTC", "Cold")
    assert p.table.rowCount() == 0 and p.total_label.text() == "No open lots."


def test_crypto_realized_page_filters_by_date_and_uses_money_format(qapp, gl):
    crypto_scenario(gl)
    p = P.CryptoRealizedPage(gl, crypto_engine(gl), P.CRYPTO_REALIZED_FULL, money=lambda d: f"${d}")
    p.refresh()
    assert cells(p.table, 0) == ["BTC", "Exchange", M, "0.5", "10005.00", "15000.00", "4995.00"]
    assert p.total_label.text() == "1 sale(s) shown \u2014 total realized: $4995.00"
    p.date_from.setText("2026-04-01")
    p.refresh()
    assert p.table.rowCount() == 0 and p.total_label.text() == "No realized sales to show."


# ------------------------------------------------------------------ realized ---

def test_the_realized_page_lists_every_sale_with_lot_detail(qapp, gl):
    scenario(gl)
    p = page(P.RealizedPage, gl)
    p.refresh()
    assert [cells(p.table, r) for r in range(3)] == [
        ["AAPL", "Default", "2026-01-05", M, "4", "40.40", "60.00", "19.60"],
        ["AAPL", "TFSA", "Pooled (ACB)", M, "3", "39.00", "60.00", "21.00"],
        ["AAPL", "Default", DASH, "2026-03-26", DASH, "0.00", "4739.40", "4739.40"],
    ]
    assert p.table.item(0, 2).toolTip() == "2026-01-05: 4 units, cost 40.40, proceeds 60.00, gain 19.60"
    assert p.total_label.text() == "3 sale(s) shown \u2014 total realized: 4780.00"


def test_the_realized_total_uses_the_screens_money_format(qapp, gl):
    scenario(gl)
    p = page(P.RealizedPage, gl, money=lambda d: f"${d}")
    p.refresh()
    assert p.total_label.text() == "3 sale(s) shown \u2014 total realized: $4780.00"


def test_realized_filters_by_sold_date_and_account_kind(qapp, gl):
    scenario(gl)
    p = page(P.RealizedPage, gl)
    p.date_from.setText("2026-03-10")
    p.refresh()
    assert [cells(p.table, r)[3] for r in range(p.table.rowCount())] == ["2026-03-26"]
    p.date_from.setText("")
    p.date_to.setText("2026-03-10")
    p.refresh()
    assert p.table.rowCount() == 2
    p.date_to.setText("")
    p.include_sheltered.setChecked(False)                                           # toggling refreshes by itself
    assert [cells(p.table, r)[1] for r in range(p.table.rowCount())] == ["Default", "Default"]
    assert p.total_label.text() == "2 sale(s) shown \u2014 total realized: 4759.00"      # 19.60 + 4739.40


def test_a_date_that_isnt_one_is_outlined_and_ignored(qapp, gl):
    scenario(gl)
    p = page(P.RealizedPage, gl)
    p.date_from.setText("2026-3-1")
    p.refresh()
    assert p.table.rowCount() == 3                                                  # not filtered on junk
    assert p.date_from.styleSheet() == "border: 1px solid #b00020;"
    p.date_from.setText("2026-03-01")
    p.refresh()
    assert p.date_from.styleSheet() == ""


def test_no_sales_says_so(qapp, gl):
    p = page(P.RealizedPage, gl)
    p.refresh()
    assert p.total_label.text() == "No realized sales to show."


@pytest.fixture
def messages(monkeypatch):
    log = S.MessageLog()
    log.install(monkeypatch)
    return log


def test_the_export_writes_one_row_per_lot_for_what_the_filters_show(qapp, gl, messages, monkeypatch, tmp_path):
    scenario(gl)
    p = page(P.RealizedPage, gl)
    p.include_sheltered.setChecked(False)
    target = tmp_path / "lots.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))
    p.export()
    rows = list(csv.reader(open(target, newline="", encoding="utf-8-sig")))
    # the header, the one Default lot sold, and the deemed gain from the return of capital; no TFSA row
    assert len(rows) == 3 and [r[1] for r in rows[1:]] == ["Default", "Default"]
    assert rows[1][3:5] == ["2026-01-05", M] and rows[2][3] == "" and rows[2][4] == "2026-03-26"
    assert [(r.kind, r.title) for r in messages.records] == [("information", "Exported")]
    assert messages.records[0].text == f"Wrote 2 row(s) to {target}."


def test_cancelling_the_export_writes_nothing_and_says_nothing(qapp, gl, messages, monkeypatch):
    scenario(gl)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    page(P.RealizedPage, gl).export()
    assert messages.records == []


def test_an_unwritable_export_is_reported(qapp, gl, messages, monkeypatch, tmp_path):
    scenario(gl)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(tmp_path / "no" / "such" / "dir" / "x.csv"), "")))
    page(P.RealizedPage, gl).export()
    assert [(r.kind, r.title) for r in messages.records] == [("warning", "Export failed")]
    assert messages.records[0].text.startswith("Could not write the file:\n")


# ------------------------------------------------------------- distributions ---

def test_distributions_are_listed_newest_first_with_a_total(qapp, gl):
    scenario(gl)
    p = page(P.DistributionsPage, gl)
    p.refresh()
    assert cells(p.table, 0) == ["2026-03-26", "AAPL", "Default", "Return of capital", "5000", "0.00", "5000",
                                 "260.60", "4739.40"]
    assert cells(p.table, 1) == [M, "AAPL", "Default", "Dividend", "5.50", "0.50", "5.00", DASH, DASH]
    assert p.total_label.text() == "2 entries \u2014 income (gross) 5.50, withholding 0.50"


def test_no_distributions_says_so(qapp, gl):
    p = page(P.DistributionsPage, gl)
    p.refresh()
    assert p.total_label.text() == "No distributions recorded."


# ---------------------------------------------------------------- superficial ---

def test_a_superficial_loss_is_found_and_labelled(qapp, gl):
    superficial_scenario(gl)
    p = page(P.SuperficialPage, gl)
    p.refresh()
    # 10 sold; 20 acquired in the 61-day window (the original purchase 18 days before the sale AND the
    # repurchase 5 days after); 10 still held. denied = 200 x least(10, 20, 10) / 10 = 200.
    assert cells(p.table, 0) == ["2026-01-20", "SUP", "Default", "200.00", "10 / 20 / 10", "200.00", "0.00",
                                 "200.00", "0.00", "Add to cost base"]
    assert p.label.text() == "1 superficial loss(es) need attention."
    assert p.table.item(0, 9).foreground().color().name() == "#808000"
    assert p.table.item(0, 9).toolTip().startswith(
        "Window 2025-12-21 to 2026-02-19 (sold 10, bought in the window 20, held at the end 10). "
        "Goes to: 200.00 -> Default")


def test_the_first_refresh_never_announces_but_a_later_new_loss_does_once(qapp, gl, messages):
    e = S.seed_holding(gl, "SUP")
    assert e.buy("SUP", "2026-01-02", D(10), D(100), S.CASH)[0]
    p = page(P.SuperficialPage, gl)
    p.refresh()
    assert messages.records == []
    assert e.sell("SUP", "2026-01-20", D(10), D(80), S.CASH)[0] and e.buy("SUP", "2026-01-25", D(10), D(80), S.CASH)[0]
    p.refresh()
    assert [(r.kind, r.title) for r in messages.records] == [("information", "Superficial loss")]
    assert "SUP (sold 2026-01-20)" in messages.records[0].text
    p.refresh()
    assert len(messages.records) == 1                                              # not announced again


def test_a_loss_already_there_at_start_up_is_not_announced(qapp, gl, messages):
    superficial_scenario(gl)
    p = page(P.SuperficialPage, gl)
    p.refresh()
    p.refresh()
    assert messages.records == []


def test_applying_with_nothing_selected_says_so(qapp, gl, messages):
    superficial_scenario(gl)
    p = page(P.SuperficialPage, gl)
    p.refresh()
    p.apply_selected()
    assert [(r.kind, r.title, r.text) for r in messages.records] == [
        ("information", "Nothing selected", "Select a superficial loss in the table first.")]


def test_applying_a_loss_raises_the_cost_base_announces_it_and_asks_for_a_refresh(qapp, gl, messages):
    e = superficial_scenario(gl)
    p = page(P.SuperficialPage, gl)
    p.refresh()
    changed = []
    p.data_changed.connect(lambda: changed.append(True))
    before = [r["total_cost_basis"] for r in e.get_holdings_summary() if r["symbol"] == "SUP"]
    p.table.selectRow(0)
    p.apply_selected()
    after = [r["total_cost_basis"] for r in e.get_holdings_summary() if r["symbol"] == "SUP"]
    assert after[0] == before[0] + D("200.00")
    assert changed == [True]
    assert [(r.kind, r.title) for r in messages.records] == [("information", "Superficial loss")]
    p.refresh()
    assert cells(p.table, 0)[9] == "Added" and p.label.text() == "All superficial losses are dealt with."


class UnreliableEngine:
    """Reports one loss whose history doesn't add up; records how it is applied."""
    def __init__(self):
        self.applied = []

    def analyze_superficial_losses(self):
        return [{"realized_id": 5, "sale_date": "2026-01-20", "symbol": "SUP", "investment_account": "Default",
                 "loss": D("200"), "sold": D(10), "acquired": D(10), "held_at_end": D(10), "denied": D("200"),
                 "applied": D(0), "pending": D("200"), "permanent": D(0), "status": "review", "reliable": False,
                 "window_start": "2025-12-21", "window_end": "2026-02-19",
                 "review_reasons": ["Sales exceed purchases."], "targets": []}]

    def apply_superficial_loss(self, realized_id, force=False):
        self.applied.append((realized_id, force))
        return True, "Done."


def test_an_unreliable_history_asks_and_does_nothing_on_no(qapp, gl, messages):
    eng = UnreliableEngine()
    p = P.SuperficialPage(gl, eng)
    p.refresh()
    messages.records.clear()
    p.table.selectRow(0)
    messages.question_answer = QMessageBox.StandardButton.No
    p.apply_selected()
    [q] = [r for r in messages.records if r.kind == "question"]
    assert q.title == "History may be incomplete" and "Sales exceed purchases." in q.text
    assert eng.applied == []


def test_an_unreliable_history_is_forced_only_after_a_yes(qapp, gl, messages):
    eng = UnreliableEngine()
    p = P.SuperficialPage(gl, eng)
    p.refresh()
    p.table.selectRow(0)
    messages.question_answer = QMessageBox.StandardButton.Yes
    changed = []
    p.data_changed.connect(lambda: changed.append(True))
    p.apply_selected()
    assert eng.applied == [(5, True)] and changed == [True]


def test_a_refusal_when_applying_is_shown_as_failed(qapp, gl, messages):
    class Refusing(UnreliableEngine):
        def apply_superficial_loss(self, realized_id, force=False):
            return False, "Nothing to add."
    p = P.SuperficialPage(gl, Refusing())
    p.refresh()
    p.table.selectRow(0)
    changed = []
    p.data_changed.connect(lambda: changed.append(True))
    messages.question_answer = QMessageBox.StandardButton.Yes
    p.apply_selected()
    assert ("warning", "Failed", "Nothing to add.") in [(r.kind, r.title, r.text) for r in messages.records]
    assert changed == []


# ---------------------------------------------------------------- affiliated ---

def test_recording_an_affiliated_purchase_lists_it_and_asks_for_a_refresh(qapp, gl, messages):
    from ui_drivers import _qdate
    S.seed_holding(gl, "SUP")
    p = P.AffiliatedPage(gl, engine(gl))
    changed = []
    p.data_changed.connect(lambda: changed.append(True))
    p.form.symbol.setText("SUP")
    p.form.date.setDate(_qdate("2026-01-22"))
    p.form.quantity.setText("3")
    p.form.note.setText("spouse")
    p.record()
    p.refresh()
    assert changed == [True] and messages.records == []
    assert cells(p.table, 0) == ["2026-01-22", "SUP", "3", "spouse"]
    assert (p.form.symbol.text(), p.form.quantity.text(), p.form.note.text()) == ("", "", "")


def test_a_bad_affiliated_entry_is_reported_and_keeps_what_was_typed(qapp, gl, messages):
    p = P.AffiliatedPage(gl, engine(gl))
    p.form.symbol.setText("SUP")
    p.form.quantity.setText("lots")
    p.record()
    assert [(r.kind, r.title, r.text) for r in messages.records] == [
        ("warning", "Invalid input", "Units must be a number.")]
    p.form.quantity.setText("3")
    p.form.symbol.setText("")
    p.record()
    assert (messages.records[-1].kind, messages.records[-1].title) == ("warning", "Failed")
    assert p.form.quantity.text() == "3"


def test_removing_an_affiliated_purchase(qapp, gl, messages):
    e = engine(gl)
    assert e.record_affiliated_acquisition("SUP", "2026-01-22", D(3), "spouse")[0]
    p = P.AffiliatedPage(gl, e)
    p.refresh()
    p.remove_selected()
    assert [(r.kind, r.title) for r in messages.records] == [("information", "Nothing selected")]
    changed = []
    p.data_changed.connect(lambda: changed.append(True))
    p.table.selectRow(0)
    p.remove_selected()
    assert changed == [True] and e.list_affiliated_acquisitions() == []


def test_the_tax_page_refreshes_both_halves_and_forwards_their_changes(qapp, gl, messages):
    superficial_scenario(gl)
    page_ = P.TaxPage(gl, engine(gl))
    page_.refresh()
    assert page_.superficial.table.rowCount() == 1 and page_.affiliated.table.rowCount() == 0
    changed = []
    page_.data_changed.connect(lambda: changed.append(True))
    page_.superficial.data_changed.emit()
    page_.affiliated.data_changed.emit()
    assert changed == [True, True]


def test_binding_a_page_to_a_new_ledger_changes_what_it_reads(qapp, gl, tmp_path):
    scenario(gl)
    (tmp_path / "other").mkdir()
    other = S.make_ledger(tmp_path / "other")
    p = P.HoldingsPage(gl, engine(gl))
    p.refresh()
    assert p.table.rowCount() == 2
    p.bind(other, engine(other))
    p.refresh()
    assert p.table.rowCount() == 0 and p.gl is other


# ------------------------------------------------------------------ screens ---

@pytest.fixture(params=["pro", "simple"])
def shell(request, gl, ui_env):
    scenario(gl)
    return FACTORIES[request.param](gl, ui_env)


def test_both_screens_show_the_same_holdings_in_the_columns_they_share(gl, ui_env):
    scenario(gl)
    pro, simple = FACTORIES["pro"](gl, ui_env), FACTORIES["simple"](gl, ui_env)
    shared = ["symbol", "account", "qty_held", "avg_cost_unit", "cost_basis", "last_price", "market_value",
              "unrealized", "method", "tax_status"]
    pick = lambda rows: [[r[k] for k in shared] for r in rows]
    assert pick(pro.holdings_rows()) == pick(simple.holdings_rows())
    assert pick(pro.holdings_rows())[1] == ["AAPL", "TFSA", "7.00", "13", "91.00", "12", "84.00", "-7.00", "ACB", "sheltered"]


def test_both_screens_show_the_same_crypto_holdings_and_realized_gains(gl, ui_env):
    crypto_scenario(gl)
    pro, simple = FACTORIES["pro"](gl, ui_env), FACTORIES["simple"](gl, ui_env)
    shared_h = ["asset", "wallet", "qty_held", "avg_cost_unit", "cost_basis", "last_price", "market_value",
                "unrealized", "method"]
    assert [[r[k] for k in shared_h] for r in pro.c_holdings_rows()] == [
        [r[k] for k in shared_h] for r in simple.c_holdings_rows()]
    shared_r = ["asset", "wallet", "date", "quantity", "cost_basis", "realized_gain"]
    assert [[r[k] for k in shared_r] for r in pro.c_realized_rows()] == [
        [r[k] for k in shared_r] for r in simple.c_realized_rows()]


def test_both_screens_show_the_same_realized_sales_and_lot_detail(gl, ui_env):
    scenario(gl)
    pro, simple = FACTORIES["pro"](gl, ui_env), FACTORIES["simple"](gl, ui_env)
    shared = ["symbol", "account", "acquired", "sold", "quantity", "cost_basis", "realized_gain"]
    assert [[r[k] for k in shared] for r in pro.realized_rows()] == [[r[k] for k in shared] for r in simple.realized_rows()]
    tips = lambda t: [t.item(r, 2).toolTip() for r in range(t.rowCount())]
    assert tips(pro.inv.realized_page.table) == tips(simple.tab.realized_page.table) != ["", "", ""]


def test_both_screens_show_the_same_distributions_and_superficial_losses(gl, ui_env):
    scenario(gl)
    superficial_scenario(gl)
    pro, simple = FACTORIES["pro"](gl, ui_env), FACTORIES["simple"](gl, ui_env)
    assert pro.distributions_rows() == simple.distributions_rows() != []
    shared = ["sold", "symbol", "loss", "denied", "still_to_add", "status", "realized_id"]    # Simple's card is compact
    pick = lambda rows: [[r[k] for k in shared] for r in rows]
    assert pick(pro.superficial_rows()) == pick(simple.superficial_rows()) != []
    tip = lambda t: t.item(0, t.columnCount() - 1).toolTip()
    assert tip(pro.inv.tax_page.superficial.table) == tip(simple.tab.tax_page.superficial.table) != ""


def test_a_superficial_loss_can_be_applied_from_either_screen(gl, ui_env, shell):
    superficial_scenario(gl)
    shell.refresh()
    [row] = shell.superficial_rows()
    before = S.money(next(r for r in shell.holdings_rows() if r["symbol"] == "SUP")["cost_basis"])
    out = shell.apply_superficial(row["realized_id"])
    assert out.ok, out.problems
    assert [i.split(":")[0] for i in out.infos] == ["Superficial loss"]
    after = S.money(next(r for r in shell.holdings_rows() if r["symbol"] == "SUP")["cost_basis"])
    assert after == before + D("200.00")
    assert shell.data_modified_count == 1


def test_an_affiliated_purchase_can_be_recorded_from_either_screen(gl, ui_env, shell):
    out = shell.add_affiliated_purchase("AAPL", J, 5, note="spouse")
    assert out.ok, out.problems
    assert engine(gl).list_affiliated_acquisitions()[0]["note"] == "spouse"
    assert shell.data_modified_count == 1


# ------------------------------------------------------------ Pro placement ---

def test_pro_places_the_pages_and_styles_what_they_leave_to_it(gl, ui_env):
    scenario(gl)
    pro = FACTORIES["pro"](gl, ui_env)
    inv = pro.inv
    assert inv.holdings_page.total_label.styleSheet() == "font-weight: bold;"
    assert "QLabel#Muted" in inv.tax_page.styleSheet()
    assert inv.realized_page.columns == P.REALIZED_FULL and inv.holdings_page.columns == P.HOLDINGS_FULL


def test_a_page_that_changes_data_makes_pro_refresh_and_tell_the_app(gl, ui_env):
    scenario(gl)
    pro = FACTORIES["pro"](gl, ui_env)
    before = pro.data_modified_count
    S.seed_holding(gl, "NEWCO")
    pro.inv.tax_page.data_changed.emit()
    assert pro.data_modified_count == before + 1
    assert "NEWCO" in [r["symbol"] for r in pro.holdings_rows()]


# ----------------------------------------------------------- Simple placement ---

def test_simple_shows_money_the_way_simple_does(gl, ui_env):
    scenario(gl)
    simple = FACTORIES["simple"](gl, ui_env)
    assert simple.tab.realized_page.total_label.text() == "3 sale(s) shown \u2014 total realized: +$4,780.00"


def test_simple_chart_follows_the_holding_picked_and_keeps_it_across_a_refresh(gl, ui_env):
    S.seed_holding(gl, "AAA")
    S.seed_holding(gl, "BBB")
    tab = FACTORIES["simple"](gl, ui_env).tab
    tab.holdings_page.table.selectRow(1)
    assert tab._chart_symbol == "BBB"
    tab.refresh()
    assert tab._chart_symbol == "BBB" and tab.holdings_page.selected_symbol() == "BBB"


def test_simple_crypto_chart_follows_the_holding_picked_and_keeps_it_across_a_refresh(gl, ui_env):
    eng = S.seed_crypto(gl, wallets=("Exchange",), asset="BTC")
    assert eng.add_holding("ETH", "Exchange", "Crypto: ETH (Exchange)", "Crypto \u2014 Held")[0]
    tab = FACTORIES["simple"](gl, ui_env).tab
    tab.crypto_holdings_page.table.selectRow(1)
    assert tab._crypto_chart_symbol == "ETH"
    tab.refresh()
    assert tab._crypto_chart_symbol == "ETH" and tab.crypto_holdings_page.selected_asset() == "ETH"


def test_simple_rebinds_every_page_when_its_ledger_is_replaced(gl, ui_env, tmp_path):
    scenario(gl)
    tab = FACTORIES["simple"](gl, ui_env).tab
    (tmp_path / "second").mkdir()
    other = S.make_ledger(tmp_path / "second")
    tab.gl = other
    tab.refresh()
    for p in (tab.holdings_page, tab.realized_page, tab.dist_page, tab.tax_page.superficial,
              tab.tax_page.affiliated):
        assert p.gl is other and p.engine is tab.engine
    for p in (tab.crypto_holdings_page, tab.crypto_lots_page, tab.crypto_realized_page):
        assert p.gl is other and p.engine is tab.crypto_engine
    assert tab.holdings_page.table.rowCount() == 0 and tab.realized_page.table.rowCount() == 0


def test_a_change_made_in_simples_tax_window_refreshes_the_screen(gl, ui_env):
    superficial_scenario(gl)
    simple = FACTORIES["simple"](gl, ui_env)
    before = simple.data_modified_count
    simple.tab.tax_page.data_changed.emit()
    assert simple.data_modified_count == before + 1


# ------------------------------------------------------- narrow screens ---

def test_a_narrow_card_gets_a_compact_superficial_table_and_keeps_the_rest_as_a_tooltip(qapp, gl):
    superficial_scenario(gl)
    wide = P.TaxPage(gl, engine(gl))
    narrow = P.TaxPage(gl, engine(gl), compact=True)
    for tax in (wide, narrow):
        tax.refresh()
    assert headers(wide.superficial.table) == [c.header for c in P.SUPERFICIAL_FULL]
    assert headers(narrow.superficial.table) == ["Sold", "Symbol", "Loss", "Denied", "Still to Add", "Status"]
    assert cells(narrow.superficial.table, 0) == ["2026-01-20", "SUP", "200.00", "200.00", "200.00", "Add to cost base"]
    tip = narrow.superficial.table.item(0, 5).toolTip()
    assert "sold 10, bought in the window 20, held at the end 10" in tip           # what the columns dropped


def test_the_affiliated_section_has_a_heading_and_themeable_buttons(qapp, gl):
    p = P.AffiliatedPage(gl, engine(gl))
    from PySide6.QtWidgets import QLabel
    headings = [l for l in p.findChildren(QLabel) if l.objectName() == "SectionHeading"]
    assert [h.text() for h in headings] == ["Purchases by a spouse or a corporation you control"]
    sup, real = P.SuperficialPage(gl, engine(gl)), P.RealizedPage(gl, engine(gl))
    for button in (p.record_button, p.remove_button, sup.apply_button, real.export_button):
        assert button.objectName() == "SecondaryButton"


def test_pro_styles_the_section_heading_it_leaves_to_its_host(gl, ui_env):
    pro = FACTORIES["pro"](gl, ui_env)
    assert "QLabel#SectionHeading { font-weight: bold; }" in pro.inv.tax_page.styleSheet()