"""
test_balance_sheet_labels.py -- human columns show labels, data keys stay names.
"""
from decimal import Decimal as D

import html_renderers

BS = {
    "assets": {"total": D("10.00"), "accounts": {"Checking Account": D("10.00")}},
    "liabilities": {"total": D("0.00"), "accounts": {}},
    "equity": {"total": D("0.00"), "accounts": {}},
    "income": {"total": D("0.00"), "accounts": {}},
    "expenses": {"total": D("0.00"), "accounts": {}},
}
GROUPED = {"Asset": {"Current Assets": {"Cash and Cash Equivalents": ["Checking Account"]}}}


def test_the_balance_sheet_renders_the_label():
    html = html_renderers.render_balance_sheet_html(
        BS, grouped=GROUPED, labels={"Checking Account": "Chequing"})

    assert "Chequing" in html
    assert "Checking Account" not in html


def test_without_labels_the_stored_name_is_shown():
    html = html_renderers.render_balance_sheet_html(BS, grouped=GROUPED)

    assert "Checking Account" in html
    assert "Chequing" not in html


def test_income_statement_lines_show_labels(tmp_path):
    import report_builders
    from ledger import GeneralLedger

    gl = GeneralLedger(str(tmp_path / "a.db"), "ab" * 32)
    gl.set_base_currency("CAD")
    gl.set_account_label("Groceries", "Food")
    ok, message = gl.record_transaction(
        "2026-01-05", "lunch",
        [("Groceries", "5.00", "0"), ("Checking Account", "0", "5.00")])
    assert ok, message

    built = report_builders.build_income_statement(gl, "2026-01-01", "2026-01-31")
    sections = built["sections"] if isinstance(built, dict) else built
    labels = [line.label for section in sections for line in section.lines]

    assert "Food" in labels
    assert "Groceries" not in labels
