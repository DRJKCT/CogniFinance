"""
test_overview_budget_alerts.py -- the Overview's Budget Alerts must see
Simple-created envelopes too.

Pro budgets are named after their Expense account, so looking spending up by
budget name worked there. Simple Mode lets the user name an envelope and link
it to a spending account instead; the name is not the account, so the old
lookup found no spending and the envelope never alerted. The shared budget
summary supplies the envelope -> linked account mapping.
"""
from decimal import Decimal

import budget_summary
from html_renderers import render_overview_html
from ledger import Budget

D = Decimal


class FakeAccount:
    def __init__(self):
        self.account_type = "Expense"


class FakeLedger:
    """Just enough of GeneralLedger for budget_summary.summarize()."""

    def __init__(self):
        self.accounts = {}
        self._envelopes = []
        self._rows = []
        self._actuals = {}
        self._revenue = {}

    def add_envelope(self, name, linked, policy="carry_forward"):
        self.accounts.setdefault(linked, FakeAccount())
        self._envelopes.append({"category_name": name, "linked_coa_account": linked,
                                "rollover_policy": policy, "is_active": True})

    def add_row(self, month, category, event_type, amount):
        self._rows.append({"month": month, "category_name": category,
                           "event_type": event_type, "amount": D(amount)})

    def set_spent(self, account, month, amount):
        self._actuals[(account, month)] = D(amount)

    def get_budget_envelopes(self, include_inactive=False):
        return [dict(e) for e in self._envelopes]

    def get_budget_ledger_rows(self, month):
        return [r for r in self._rows if r["month"] == month]

    def get_budget_ledger_rows_for_category(self, category):
        return [r for r in self._rows if r["category_name"] == category]

    def get_category_actuals(self, linked, month):
        return self._actuals.get((linked, month), D("0.00"))

    def get_total_revenue_for_month(self, month):
        return self._revenue.get(month, D("0.00"))


def _html(ledger, budgets, spending):
    """Render the Overview the way the app does: summary first, then renderer."""
    summary = budget_summary.summarize(ledger, "2026-10")
    spending_by_budget = budget_summary.spending_by_budget(summary, spending)
    return render_overview_html(
        today_str="October 2026",
        month_str="2026-10",
        report={"net": D("0.00")},
        budgets=budgets,
        spending=spending_by_budget,
        recent_txs=[],
        unreconciled_count=0,
        backup_html_snippet="OK",
    )


def _simple_created_ledger(spent):
    ledger = FakeLedger()
    # The envelope's name ("Food") is not the account it tracks.
    ledger.add_envelope("Food", "Expense:Groceries")
    ledger.add_row("2026-10", "Food", "assign", "100")
    ledger.set_spent("Expense:Groceries", "2026-10", spent)
    return ledger


def test_an_overrun_on_a_simple_created_envelope_is_reported():
    ledger = _simple_created_ledger("150")
    html = _html(ledger, [Budget("Food", "2026-10", D("100.00"))],
                 {"Expense:Groceries": D("150.00")})

    assert "Food over budget" in html
    assert "50.00" in html


def test_a_simple_created_envelope_within_budget_does_not_alert():
    ledger = _simple_created_ledger("80")
    html = _html(ledger, [Budget("Food", "2026-10", D("100.00"))],
                 {"Expense:Groceries": D("80.00")})

    assert "Food over budget" not in html
    assert "No budget overruns this month." in html


def test_a_pro_budget_overrun_still_alerts():
    """Pro budgets keep their category == Expense-account name shape."""
    ledger = FakeLedger()
    html = _html(ledger, [Budget("Rent", "2026-10", D("1000.00"))],
                 {"Rent": D("1200.00")})

    assert "Rent over budget" in html
    assert "200.00" in html
