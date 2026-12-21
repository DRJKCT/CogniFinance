"""P1-2: reconciliation correctness.

c1 -- "Finish Reconciliation" persists the entered statement balance as a
      checkpoint, and ``reconciliation_report`` compares a bank-sign checkpoint
      against a credit-normal ledger balance through the one shared sign rule.
c2 -- The reconcile tab's displayed numbers and the PDF's arithmetic add up on
      a liability (credit-normal) account.
c3 -- One shared tolerance helper backs the tab, the ledger report, the PDF
      and the OFX import balance warning.
"""
from decimal import Decimal as D

import pdfplumber
import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QMessageBox

import ofx_import
import reconcile_tab
import report_engine
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _reconciled_checking(gl, amount="100.00"):
    ok, msg = gl.record_transaction(
        "2026-12-01", "DEPOSIT",
        [("Checking Account", amount, "0"), ("Salary Income", "0", amount)])
    assert ok, msg
    for tx in gl.transactions:
        assert gl.mark_reconciled(tx.id, True)
    return gl


def _card_ledger(path):
    """Credit Card (Liability): cleared balance 60.00 owed, credit-normal."""
    gl = _fresh(path)
    ok, msg = gl.record_transaction(
        "2026-12-01", "CARD PURCHASE",
        [("Groceries", "100.00", "0"), ("Credit Card", "0", "100.00")])
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-12-05", "CARD PAYMENT",
        [("Credit Card", "40.00", "0"), ("Checking Account", "0", "40.00")])
    assert ok, msg
    for tx in gl.transactions:
        assert gl.mark_reconciled(tx.id, True)
    assert gl.cleared_balance_as_of("Credit Card", "2026-12-31") == D("60.00")
    return gl


def _open_tab(gl, account, start=(2026, 12, 1), end=(2026, 12, 31)):
    tab = reconcile_tab.ReconcileTab(gl)
    tab.start_date_edit.setDate(QDate(*start))
    tab.end_date_edit.setDate(QDate(*end))
    index = tab.account_combo.findData(account)
    assert index >= 0, account
    tab.account_combo.setCurrentIndex(index)
    return tab


class _Messages:
    """Non-blocking stand-in for QMessageBox's static helpers."""

    def __init__(self):
        self.records = []

    def install(self, monkeypatch):
        log = self

        def make(kind):
            def fn(parent, title, text, *args, **kwargs):
                log.records.append((kind, str(title), str(text)))
                if kind == "question":
                    return QMessageBox.StandardButton.Yes
                return QMessageBox.StandardButton.Ok

            return staticmethod(fn)

        for kind in ("warning", "information", "critical", "question"):
            monkeypatch.setattr(QMessageBox, kind, make(kind))

    def texts(self, kind=None):
        return [text for k, _title, text in self.records if kind is None or k == kind]


@pytest.fixture
def messages(monkeypatch):
    recorder = _Messages()
    recorder.install(monkeypatch)
    return recorder


# ---------------------------------------------------------------------------
# c1 -- finish persists a checkpoint; the report compares in the ledger sign
# ---------------------------------------------------------------------------

def test_reconciliation_report_flips_a_liability_checkpoint_to_ledger_sign(tmp_path):
    gl = _card_ledger(tmp_path / "liab_report.db")
    # Exactly as the card statement shows it: negative means "you owe 60".
    ok, msg = gl.record_statement_balance(
        "Credit Card", "2026-12-31", "-60.00", source="card statement")
    assert ok, msg

    report = gl.reconciliation_report("Credit Card")

    assert len(report) == 1
    row = report[0]
    assert row["statement_balance"] == D("-60.00")   # stored as the bank shows it
    assert row["ledger_balance"] == D("60.00")       # credit-normal ledger balance
    assert row["difference"] == D("0.00")
    assert row["matched"] is True


def test_finish_persists_the_entered_statement_balance(tmp_path, messages):
    gl = _reconciled_checking(_fresh(tmp_path / "finish.db"))
    tab = _open_tab(gl, "Checking Account")
    try:
        tab.ending_balance_edit.setText("100.00")
        assert tab.finish_btn.isEnabled()

        tab._finish_reconciliation()

        checkpoints = gl.get_statement_balances("Checking Account")
        assert [(c["date"], c["balance"]) for c in checkpoints] == [
            ("2026-12-31", D("100.00"))]
        assert gl.locked_through("Checking Account") == "2026-12-31"
        assert gl.reconciliation_report("Checking Account")[-1]["matched"] is True
        assert any("checkpoint" in text.lower() and "match" in text.lower()
                   for text in messages.texts("information")), messages.records
    finally:
        tab.deleteLater()


def test_finish_on_a_liability_stores_a_bank_sign_checkpoint_the_report_matches(
        tmp_path, messages):
    gl = _card_ledger(tmp_path / "liab_finish.db")
    tab = _open_tab(gl, "Credit Card")
    try:
        tab.ending_balance_edit.setText("-60.00")
        assert "Difference: $0.00" in tab.diff_label.text(), tab.diff_label.text()

        tab._finish_reconciliation()

        checkpoints = gl.get_statement_balances("Credit Card")
        assert [(c["date"], c["balance"]) for c in checkpoints] == [
            ("2026-12-31", D("-60.00"))]
        row = gl.reconciliation_report("Credit Card")[-1]
        assert row["ledger_balance"] == D("60.00")
        assert row["difference"] == D("0.00")
        assert row["matched"] is True
    finally:
        tab.deleteLater()


def test_finish_surfaces_a_checkpoint_mismatch_instead_of_freezing_silently(
        tmp_path, messages):
    gl = _reconciled_checking(_fresh(tmp_path / "mismatch.db"))
    # An unreconciled transaction inside the window: the tab still ties against
    # the CLEARED balance, but the checkpoint cannot match the running balance.
    ok, msg = gl.record_transaction(
        "2026-12-20", "OUTSTANDING CHEQUE",
        [("Groceries", "20.00", "0"), ("Checking Account", "0", "20.00")])
    assert ok, msg

    tab = _open_tab(gl, "Checking Account")
    try:
        tab.ending_balance_edit.setText("100.00")
        assert "Difference: $0.00" in tab.diff_label.text(), tab.diff_label.text()

        tab._finish_reconciliation()

        assert gl.locked_through("Checking Account") == "2026-12-31"
        assert gl.get_statement_balances("Checking Account"), "checkpoint must persist"
        assert gl.reconciliation_report("Checking Account")[-1]["matched"] is False
        warnings = messages.texts("warning")
        assert any("checkpoint" in text.lower() and "not match" in text.lower()
                   for text in warnings), warnings
    finally:
        tab.deleteLater()


# ---------------------------------------------------------------------------
# c2 -- the tab display and the PDF arithmetic add up for liabilities
# ---------------------------------------------------------------------------

def test_liability_tab_shows_both_statement_values_so_the_numbers_add_up(tmp_path):
    gl = _card_ledger(tmp_path / "liab_tab.db")
    tab = _open_tab(gl, "Credit Card")
    try:
        tab.ending_balance_edit.setText("-60.00")
        text = tab.diff_label.text()

        assert "Cleared: $60.00" in text, text
        assert "Statement (bank sign): -$60.00" in text, text
        assert "Statement (ledger sign): $60.00" in text, text
        assert "Difference: $0.00" in text, text
        # difference == statement in ledger sign - cleared
        assert tab.finish_btn.isEnabled()
    finally:
        tab.deleteLater()


def test_liability_display_uses_the_account_currency_not_a_hardcoded_dollar(tmp_path):
    gl = _fresh(tmp_path / "jpy_card.db")
    ok, msg = gl.create_account("JPY Card", "Liability", currency="JPY")
    assert ok, msg
    tab = _open_tab(gl, "JPY Card")
    try:
        tab.ending_balance_edit.setText("-1000")
        text = tab.diff_label.text()

        assert "\u00a51,000" in text, text      # format_money(1000, "JPY")
        assert "$" not in text, text
    finally:
        tab.deleteLater()


def test_liability_pdf_arithmetic_adds_up(tmp_path):
    gl = _card_ledger(tmp_path / "liab_pdf.db")
    ok, msg = gl.record_transaction(
        "2026-12-20", "OUTSTANDING CHARGE",
        [("Groceries", "25.00", "0"), ("Credit Card", "0", "25.00")])
    assert ok, msg
    assert gl.cleared_balance_as_of("Credit Card", "2026-12-31") == D("60.00")
    assert gl.running_balance_as_of("Credit Card", "2026-12-31", native=True) == D("85.00")

    uncleared, cleared = report_engine.reconciliation_pdf_totals(
        gl, "Credit Card", "2026-12-01", "2026-12-31")
    assert (cleared, uncleared) == (D("60.00"), D("25.00"))
    assert cleared + uncleared == gl.running_balance_as_of(
        "Credit Card", "2026-12-31", native=True)

    pdf_path = tmp_path / "liab_recon.pdf"
    assert report_engine.ReportEngine.generate_reconciliation_pdf(
        gl, "Credit Card", "2026-12-01", "2026-12-31", D("-85.00"), str(pdf_path)) is True

    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)

    assert "Statement (ledger sign)" in text, text
    assert "($85.00)" in text                 # as entered, bank sign
    assert text.count("$85.00") >= 3          # as entered, ledger sign, cleared+uncleared
    assert "$60.00" in text                   # cleared, credit-normal
    assert "$25.00" in text                   # uncleared, credit-normal
    assert "Variance" in text
    assert "Matched" in text
    assert "Out of balance" not in text


# ---------------------------------------------------------------------------
# c3 -- one shared tolerance helper everywhere
# ---------------------------------------------------------------------------

def test_the_shared_tolerance_helper_matches_each_currencys_minor_unit():
    from reconciliation_rules import reconciliation_tolerance

    class _Acc:
        def __init__(self, currency):
            self.currency = currency

    assert reconciliation_tolerance(_Acc("CAD"), "CAD") == D("0.01")
    assert reconciliation_tolerance(_Acc("USD"), "CAD") == D("0.01")
    assert reconciliation_tolerance(_Acc("JPY"), "CAD") == D("1")
    assert reconciliation_tolerance(_Acc("KWD"), "CAD") == D("0.001")
    # Base-currency ledger amounts are always held to two decimals.
    assert reconciliation_tolerance(_Acc("JPY"), "JPY") == D("0.01")


def test_the_tab_uses_the_shared_tolerance(monkeypatch, tmp_path):
    gl = _reconciled_checking(_fresh(tmp_path / "tol_tab.db"))
    tab = _open_tab(gl, "Checking Account")
    try:
        monkeypatch.setattr(
            reconcile_tab, "reconciliation_tolerance",
            lambda account, base_currency: D("0.05"))
        tab.ending_balance_edit.setText("100.03")

        assert "Difference: $0.03" in tab.diff_label.text(), tab.diff_label.text()
        assert tab.finish_btn.isEnabled() is True
    finally:
        tab.deleteLater()


def test_the_ledger_report_uses_the_shared_tolerance(monkeypatch, tmp_path):
    import ledger as ledger_module

    gl = _reconciled_checking(_fresh(tmp_path / "tol_report.db"))
    ok, msg = gl.record_statement_balance("Checking Account", "2026-12-31", "100.05")
    assert ok, msg
    assert gl.reconciliation_report("Checking Account")[-1]["matched"] is False

    monkeypatch.setattr(
        ledger_module, "reconciliation_tolerance",
        lambda account, base_currency: D("0.10"))

    row = gl.reconciliation_report("Checking Account")[-1]
    assert row["difference"] == D("-0.05")
    assert row["matched"] is True


def test_the_ofx_balance_warning_uses_the_shared_tolerance(monkeypatch, tmp_path):
    gl = _reconciled_checking(_fresh(tmp_path / "tol_ofx.db"))
    meta = {"account": "Checking Account", "ending_balance": "100.50",
            "end_date": "2026-12-01"}

    assert ofx_import._balance_warning(gl, meta) is not None   # 0.50 > one cent

    monkeypatch.setattr(
        ofx_import, "reconciliation_tolerance",
        lambda account, base_currency: D("1.00"))
    assert ofx_import._balance_warning(gl, meta) is None


def test_the_pdf_uses_the_shared_tolerance(monkeypatch, tmp_path):
    gl = _reconciled_checking(_fresh(tmp_path / "tol_pdf.db"))

    pdf_path = tmp_path / "tol_recon.pdf"
    assert report_engine.ReportEngine.generate_reconciliation_pdf(
        gl, "Checking Account", "2026-12-01", "2026-12-31", D("100.03"),
        str(pdf_path)) is True
    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "Out of balance" in text, text

    monkeypatch.setattr(
        report_engine, "reconciliation_tolerance",
        lambda account, base_currency: D("0.05"))
    pdf_path_2 = tmp_path / "tol_recon_2.pdf"
    assert report_engine.ReportEngine.generate_reconciliation_pdf(
        gl, "Checking Account", "2026-12-01", "2026-12-31", D("100.03"),
        str(pdf_path_2)) is True
    with pdfplumber.open(pdf_path_2) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "Matched" in text, text
