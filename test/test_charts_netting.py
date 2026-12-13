"""Slice 1 #9: charts net refunds/voids and start net worth from the opening balance."""
import os
from datetime import datetime
from decimal import Decimal as D

os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytest

import graphs
from ledger import GeneralLedger


@pytest.fixture
def gl(tmp_path):
    ledger = GeneralLedger(str(tmp_path / "charts.db"), "00" * 32)
    assert ledger.set_base_currency("CAD")[0]
    return ledger


def _tx(ledger, date, description, lines):
    ok, msg = ledger.record_transaction(date, description, lines)
    assert ok, msg


def test_expense_netting_counts_refunds_and_voids(gl):
    _tx(gl, "2026-01-05", "shop",
        [("Groceries", "100", "0"), ("Checking Account", "0", "100")])
    _tx(gl, "2026-01-06", "refund",
        [("Checking Account", "30", "0"), ("Groceries", "0", "30")])
    _tx(gl, "2026-01-07", "void me",
        [("Groceries", "50", "0"), ("Checking Account", "0", "50")])
    voided = gl.transactions[-1].id
    ok, msg = gl.void_transaction(voided)
    assert ok, msg

    net = graphs._netted_by_account(
        gl, datetime(2026, 1, 1), datetime(2026, 1, 31), "Expense")
    assert net["Groceries"] == D("70.00")


def test_breakdown_and_top_skip_non_positive_categories(gl):
    ok, msg = gl.create_account("Rent", "Expense")
    assert ok, msg
    _tx(gl, "2026-01-05", "shop",
        [("Groceries", "100", "0"), ("Checking Account", "0", "100")])
    _tx(gl, "2026-01-06", "refund",
        [("Checking Account", "120", "0"), ("Groceries", "0", "120")])
    _tx(gl, "2026-01-07", "rent",
        [("Rent", "40", "0"), ("Checking Account", "0", "40")])

    totals = graphs._positive_expense_totals(
        gl, datetime(2026, 1, 1), datetime(2026, 1, 31))
    assert "Groceries" not in totals
    assert totals["Rent"] == D("40.00")

    fig, ax = plt.subplots()
    graphs.ChartFactory.top_spending_categories(
        gl, ax, datetime(2026, 1, 1), datetime(2026, 1, 31))
    labels = [label.get_text() for label in ax.get_yticklabels()]
    assert "Groceries" not in labels
    plt.close(fig)


def test_net_worth_starts_from_the_opening_balance(gl):
    _tx(gl, "2025-12-01", "opening",
        [("Checking Account", "1000", "0"), ("Salary Income", "0", "1000")])
    _tx(gl, "2026-01-15", "spend",
        [("Groceries", "100", "0"), ("Checking Account", "0", "100")])

    fig, ax = plt.subplots()
    graphs.ChartFactory.net_worth_trend(
        gl, ax, datetime(2026, 1, 1), datetime(2026, 3, 31))
    assert list(ax.lines[0].get_ydata())[0] == 900.0
    plt.close(fig)


def test_income_series_nets_a_revenue_debit(gl):
    _tx(gl, "2026-01-05", "salary",
        [("Checking Account", "100", "0"), ("Salary Income", "0", "100")])
    _tx(gl, "2026-01-06", "salary correction",
        [("Salary Income", "20", "0"), ("Checking Account", "0", "20")])

    fig, ax = plt.subplots()
    graphs.ChartFactory.income_vs_expenses_over_time(
        gl, ax, datetime(2026, 1, 1), datetime(2026, 1, 31))
    assert sum(ax.lines[0].get_ydata()) == 80.0
    plt.close(fig)
