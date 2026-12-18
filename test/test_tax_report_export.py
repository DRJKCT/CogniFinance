"""
Tax report (xlsx) content-verification tests.

expenses_by_category() and business_income_total() already have direct
unit test coverage, but nothing actually opens the exported .xlsx file
and checks the numbers written into it. It's entirely possible for the
underlying totals to be correct while the export step silently writes
the wrong sheet, the wrong column, a stale value, or includes a
transaction that should have been filtered by date/account-type/medical
status. This file re-opens the exported workbook with openpyxl and
checks actual cell values against independently-known expected numbers.
"""
import os
import sys
import shutil
import tempfile
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import load_workbook

from ledger import GeneralLedger
from tax_parser import TaxTemplateLoader
from tax_tab import TaxTab


DENTIST_TAX_CATEGORIES = {
    "Professional Dues": ["RCDSO Dues"],
    "Continuing Education": ["CE Courses"],
}

DEFAULT_MEDICAL_ACCOUNTS = ["Medical Expenses"]

def _sheet_rows(ws):
    """Yield each data row (after the header) as a dict keyed by header text."""
    header = [cell.value for cell in ws[1]]
    for row in ws.iter_rows(min_row=2, values_only=True):
        if all(v is None for v in row):
            continue
        yield dict(zip(header, row))

DUMMY_DEK_HEX = os.urandom(32).hex()

class TaxReportExportTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="cognibudget_taxexport_")
        self.db_path = os.path.join(self.tmpdir, "tax_export.db")
        self.gl = GeneralLedger(self.db_path, DUMMY_DEK_HEX)

        # Real accounts drawn from the actual tax category map, so this
        # test exercises the real DENTIST_TAX_CATEGORIES mapping rather
        # than a stand-in.
        self.dues_key = next(k for k in DENTIST_TAX_CATEGORIES if "Professional Dues" in k)
        self.dues_acc = DENTIST_TAX_CATEGORIES[self.dues_key][0]  # "RCDSO Dues"
        self.gl.create_account(self.dues_acc, "Expense")

        self.ce_key = next(k for k in DENTIST_TAX_CATEGORIES if "Continuing Education" in k)
        self.ce_acc = DENTIST_TAX_CATEGORIES[self.ce_key][0]  # "CE Courses"
        self.gl.create_account(self.ce_acc, "Expense")

        self.medical_acc = DEFAULT_MEDICAL_ACCOUNTS[0]
        self.gl.create_account(self.medical_acc, "Expense")

        self.export_path = os.path.join(self.tmpdir, "tax_report.xlsx")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _export(self, start="2026-01-01", end="2026-01-31", **kwargs):
        kwargs.setdefault("category_map", DENTIST_TAX_CATEGORIES)
        kwargs.setdefault("medical_accounts", DEFAULT_MEDICAL_ACCOUNTS)
        self.gl.export_tax_report_xlsx(start, end, self.export_path, **kwargs)
        return load_workbook(self.export_path, data_only=True)

    def test_full_json_to_xlsx_pipeline(self):
        """
        INTEGRATION TEST: the production JSON -> XLSX pipeline works.

        JSON template -> TaxTemplateLoader (the live loader) -> category map
        -> XLSX export. The legacy second loader was removed in P3-1, so the
        pipeline is pinned to the loader the app actually uses.
        """
        shipped_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tax_templates", "shipped")
        loader = TaxTemplateLoader(shipped_dir=shipped_dir, user_dir=self.tmpdir)
        listing = loader.list_available_templates()
        accepted_ids = {entry["template_id"] for entry in listing["accepted"]}
        self.assertIn("gb-income-2025", accepted_ids,
                      "TaxTemplateLoader failed to load a shipped JSON template")

        # Normalize the map exactly like TaxTab.refresh_summary() does.
        category_map = TaxTab._normalize_category_map(DENTIST_TAX_CATEGORIES)
        self.assertEqual(category_map["Professional Dues"], ["RCDSO Dues"])

        # Post some data to the ledger.
        self.gl.record_transaction("2026-01-06", "Dues", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])
        self.gl.record_transaction("2026-01-07", "Medical", [(self.medical_acc, 250, 0), ("Checking Account", 0, 250)])

        # Export using the DYNAMICALLY NORMALIZED map (NOT the raw fixture dict).
        self.gl.export_tax_report_xlsx(
            "2026-01-01", "2026-01-31", self.export_path,
            category_map=category_map,
            include_medical=True,
            medical_accounts=DEFAULT_MEDICAL_ACCOUNTS,
        )

        # Verify the XLSX actually contains the data.
        wb = load_workbook(self.export_path, data_only=True)
        self.assertIn("Expenses_by_Category", wb.sheetnames)
        self.assertIn("Medical_Expenses", wb.sheetnames)

        # Verify the medical sheet isn't empty.
        med_rows = list(_sheet_rows(wb["Medical_Expenses"]))
        self.assertTrue(len(med_rows) > 0, "Medical sheet is empty; export mapping failed")

    # ---------------- Summary sheet ----------------

    def test_summary_sheet_matches_independently_computed_totals(self):
        self.gl.record_transaction("2026-01-05", "Income", [("Checking Account", 5000, 0), ("Salary Income", 0, 5000)])
        self.gl.record_transaction("2026-01-06", "Dues", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])
        self.gl.record_transaction("2026-01-07", "CE", [(self.ce_acc, 300, 0), ("Checking Account", 0, 300)])

        expected_income = self.gl.business_income_total("2026-01-01", "2026-01-31")
        expected_expenses = sum(self.gl.expenses_by_category("2026-01-01", "2026-01-31", category_map=DENTIST_TAX_CATEGORIES).values(), Decimal("0.00"))
        expected_net = expected_income - expected_expenses

        wb = self._export()
        summary = {row["Metric"]: row["Value"] for row in _sheet_rows(wb["Summary"])}

        self.assertEqual(Decimal(str(summary["Gross Business Income"])), expected_income)
        self.assertEqual(Decimal(str(summary["Total Expenses"])), expected_expenses)
        self.assertEqual(Decimal(str(summary["Net Business Income (Loss)"])), expected_net)
        self.assertEqual(summary["Period Start"], "2026-01-01")
        self.assertEqual(summary["Period End"], "2026-01-31")

    def test_summary_net_equals_income_minus_expenses_arithmetic(self):
        self.gl.record_transaction("2026-01-05", "Income", [("Checking Account", 4321.55, 0), ("Salary Income", 0, 4321.55)])
        self.gl.record_transaction("2026-01-06", "Dues", [(self.dues_acc, 111.11, 0), ("Checking Account", 0, 111.11)])

        wb = self._export()
        summary = {row["Metric"]: row["Value"] for row in _sheet_rows(wb["Summary"])}
        income = Decimal(str(summary["Gross Business Income"]))
        expenses = Decimal(str(summary["Total Expenses"]))
        net = Decimal(str(summary["Net Business Income (Loss)"]))
        self.assertEqual(net, income - expenses)

    # ---------------- Expenses_by_Category sheet ----------------

    def test_expenses_by_category_sheet_matches_dict(self):
        self.gl.record_transaction("2026-01-06", "Dues", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])
        self.gl.record_transaction("2026-01-07", "CE", [(self.ce_acc, 300, 0), ("Checking Account", 0, 300)])
        self.gl.record_transaction("2026-01-08", "Uncategorized", [("Uncategorized Expense", 45, 0), ("Checking Account", 0, 45)])

        expected = self.gl.expenses_by_category("2026-01-01", "2026-01-31", category_map=DENTIST_TAX_CATEGORIES)

        wb = self._export()
        sheet_totals = {row["Category"]: Decimal(str(row["Amount"])) for row in _sheet_rows(wb["Expenses_by_Category"])}

        for category, amount in expected.items():
            if amount == 0:
                # Zero categories are filtered out of the export -- confirm that, don't expect a row.
                self.assertNotIn(category, sheet_totals, f"'{category}' has $0 and should not appear in the export")
            else:
                self.assertIn(category, sheet_totals)
                self.assertEqual(sheet_totals[category], amount)

    def test_zero_categories_excluded_from_export(self):
        # Post to only one category -- every other category should have
        # $0 and therefore not appear as a row at all.
        self.gl.record_transaction("2026-01-06", "Dues", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])

        wb = self._export()
        sheet_categories = {row["Category"] for row in _sheet_rows(wb["Expenses_by_Category"])}
        self.assertEqual(sheet_categories, {self.dues_key})

    def test_signed_category_map_export_subtracts_instead_of_crashing(self):
        # The tax profile dialog persists subtract entries as
        # {"account": name, "sign": -1}. The XLSX export must normalise those
        # entries to their account name before membership tests, and keep the
        # sign so the amount nets against the bucket instead of adding to it.
        self.gl.record_transaction(
            "2026-01-06", "Reversed Dues", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)]
        )
        signed_map = {
            "Professional Dues": [{"account": self.dues_acc, "sign": -1}],
            "Continuing Education": [self.ce_acc],
        }

        wb = self._export(category_map=signed_map)

        sheet_totals = {
            row["Category"]: Decimal(str(row["Amount"]))
            for row in _sheet_rows(wb["Expenses_by_Category"])
        }
        self.assertEqual(sheet_totals.get("Professional Dues"), Decimal("-800.00"))
        # The signed entry is still an eligible business-expense account, so
        # its transaction must reach the Business_Transactions sheet keyed by
        # the account name, not by a dict.
        biz_accounts = {row["Account"] for row in _sheet_rows(wb["Business_Transactions"])}
        self.assertIn(self.dues_acc, biz_accounts)

    def test_plain_string_category_map_export_is_unchanged(self):
        # The legacy shape is a plain account name per entry; it must keep
        # adding to the bucket exactly as before the signed-entry fix.
        self.gl.record_transaction(
            "2026-01-06", "Dues", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)]
        )

        wb = self._export()  # DENTIST_TAX_CATEGORIES holds plain strings

        sheet_totals = {
            row["Category"]: Decimal(str(row["Amount"]))
            for row in _sheet_rows(wb["Expenses_by_Category"])
        }
        self.assertEqual(sheet_totals.get(self.dues_key), Decimal("800.00"))

    # ---------------- Business_Transactions sheet ----------------

    def test_business_transactions_sheet_contains_expected_rows(self):
        self.gl.record_transaction("2026-01-06", "Dues Payment", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])

        wb = self._export()
        rows = list(_sheet_rows(wb["Business_Transactions"]))
        matching = [r for r in rows if r["Description"] == "Dues Payment"]
        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["Account"], self.dues_acc)
        self.assertEqual(Decimal(str(matching[0]["Amount"])), Decimal("800.00"))
        self.assertEqual(matching[0]["Date"], "2026-01-06")

    def test_business_transactions_excludes_out_of_range_dates(self):
        self.gl.record_transaction("2026-01-06", "In Range", [(self.dues_acc, 100, 0), ("Checking Account", 0, 100)])
        self.gl.record_transaction("2026-02-01", "Out Of Range", [(self.dues_acc, 200, 0), ("Checking Account", 0, 200)])

        wb = self._export(start="2026-01-01", end="2026-01-31")
        descriptions = {row["Description"] for row in _sheet_rows(wb["Business_Transactions"])}
        self.assertIn("In Range", descriptions)
        self.assertNotIn("Out Of Range", descriptions)

    def test_business_transactions_excludes_non_expense_lines(self):
        # A pure asset transfer (no Expense-type account touched) should
        # never show up on the business transactions sheet.
        self.gl.create_account("Savings", "Asset")
        self.gl.transfer_funds("2026-01-06", "Move to Savings", "Checking Account", "Savings", 500)

        wb = self._export()
        descriptions = {row["Description"] for row in _sheet_rows(wb["Business_Transactions"])}
        self.assertNotIn("Move to Savings", descriptions)

    def test_business_transactions_excludes_income_lines(self):
        self.gl.record_transaction("2026-01-06", "Client Payment", [("Checking Account", 1000, 0), ("Salary Income", 0, 1000)])

        wb = self._export()
        descriptions = {row["Description"] for row in _sheet_rows(wb["Business_Transactions"])}
        self.assertNotIn("Client Payment", descriptions)

    # ---------------- Medical_Expenses sheet ----------------

    def test_medical_expenses_sheet_only_contains_medical_accounts(self):
        self.gl.record_transaction("2026-01-06", "Medical Bill", [(self.medical_acc, 250, 0), ("Checking Account", 0, 250)])
        self.gl.record_transaction("2026-01-07", "Dues Payment", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])

        wb = self._export(include_medical=True)
        self.assertIn("Medical_Expenses", wb.sheetnames)
        med_rows = list(_sheet_rows(wb["Medical_Expenses"]))
        descriptions = {r["Description"] for r in med_rows}
        self.assertIn("Medical Bill", descriptions)
        self.assertNotIn("Dues Payment", descriptions)

    def test_medical_expenses_total_matches_ledger_method(self):
        self.gl.record_transaction("2026-01-06", "Medical Bill", [(self.medical_acc, 250.75, 0), ("Checking Account", 0, 250.75)])

        expected_total = self.gl.medical_expenses_total("2026-01-01", "2026-01-31", medical_accounts=DEFAULT_MEDICAL_ACCOUNTS)

        wb = self._export(include_medical=True)
        med_rows = list(_sheet_rows(wb["Medical_Expenses"]))
        sheet_total = sum((Decimal(str(r["Amount"])) for r in med_rows), Decimal("0.00"))
        self.assertEqual(sheet_total, expected_total)

    def test_medical_sheet_absent_when_include_medical_false(self):
        self.gl.record_transaction("2026-01-06", "Medical Bill", [(self.medical_acc, 250, 0), ("Checking Account", 0, 250)])

        wb = self._export(include_medical=False)
        self.assertNotIn("Medical_Expenses", wb.sheetnames)

    def test_medical_sheet_absent_when_no_medical_expenses_in_range(self):
        # include_medical=True, but nothing was actually posted to a
        # medical account -- the sheet should be omitted, not present-but-empty.
        self.gl.record_transaction("2026-01-06", "Dues Payment", [(self.dues_acc, 800, 0), ("Checking Account", 0, 800)])

        wb = self._export(include_medical=True)
        self.assertNotIn("Medical_Expenses", wb.sheetnames)


# ---------------- Tab export wiring (card t_3kuwgxqf) ----------------
#
# The two tax screens read the profile section and must hand the ledger only
# the "category_map" member, not the whole section (which also holds
# user_inputs, skipped_inputs, variant, ...). These tests drive the real
# TaxTab.export_report / SimpleTaxTab.export_report methods against a real
# ledger + TaxProfileManager, replacing only the file dialog, the message
# boxes, and -- for the wiring checks -- the export call itself, so the
# value that actually reaches the ledger is observable.

import pytest

import simple_tax_tab
import tax_tab as tax_tab_module
from tax_profile import TaxProfileManager

PROFILE_SECTION = "CA/Default"
SAVED_CATEGORY_MAP = {
    "Professional Dues": ["RCDSO Dues"],
    "Continuing Education": ["CE Courses"],
}


class _Period:
    label = "2026"
    start = "2026-01-01"
    end = "2026-01-31"


class _CurrentSet:
    tax_period = _Period()
    currency = "CAD"


class _TabDouble:
    """The small surface the two export_report methods actually touch."""

    def __init__(self, gl):
        self.gl = gl
        self.profile_manager = TaxProfileManager(gl)
        self.current_set = _CurrentSet()

    def tr(self, text):
        return text

    def _section_name(self):
        return PROFILE_SECTION

    def _period_dates(self):
        return self.current_set.tax_period.start, self.current_set.tax_period.end


class _Messages:
    def __init__(self):
        self.calls = []

    def information(self, *args, **kwargs):
        self.calls.append(("information", args))

    def warning(self, *args, **kwargs):
        self.calls.append(("warning", args))

    def critical(self, *args, **kwargs):
        self.calls.append(("critical", args))


def _fake_file_dialog(path):
    class _Dialog:
        @staticmethod
        def getSaveFileName(*args, **kwargs):
            return str(path), "Excel Files (*.xlsx);;All Files (*)"

    return _Dialog


def _fresh_tab(tmp_path):
    gl = GeneralLedger(str(tmp_path / "tab_export.db"), DUMMY_DEK_HEX)
    return _TabDouble(gl)


_EXPORTERS = [
    pytest.param(
        tax_tab_module, tax_tab_module.TaxTab.export_report, id="pro-tax-tab"
    ),
    pytest.param(
        simple_tax_tab, simple_tax_tab.SimpleTaxTab.export_report, id="simple-tax-tab"
    ),
]


@pytest.mark.parametrize("module, exporter", _EXPORTERS)
@pytest.mark.parametrize("saved", [True, False], ids=["saved-map", "no-section"])
def test_export_hands_the_ledger_only_the_category_map(
    module, exporter, saved, monkeypatch, tmp_path
):
    tab = _fresh_tab(tmp_path)
    if saved:
        assert tab.profile_manager.save_section(
            PROFILE_SECTION, SAVED_CATEGORY_MAP, {}, []
        )

    captured = {}

    def fake_export(start, end, path, **kwargs):
        captured.update(start=start, end=end, path=path, **kwargs)

    monkeypatch.setattr(tab.gl, "export_tax_report_xlsx", fake_export)
    monkeypatch.setattr(module, "QFileDialog", _fake_file_dialog(tmp_path / "tax.xlsx"))
    messages = _Messages()
    monkeypatch.setattr(module, "QMessageBox", messages)

    exporter(tab)

    assert "category_map" in captured
    expected = SAVED_CATEGORY_MAP if saved else {}
    assert captured["category_map"] == expected
    # The ledger's contract is Dict[str, List[str]]; the whole section dict has
    # nested user_inputs/variant members and must never arrive here.
    assert all(isinstance(v, list) for v in captured["category_map"].values())
    assert [kind for kind, _ in messages.calls] == ["information"]


@pytest.mark.parametrize("module, exporter", _EXPORTERS)
def test_export_writes_the_workbook_with_a_saved_map(
    module, exporter, monkeypatch, tmp_path
):
    tab = _fresh_tab(tmp_path)
    assert tab.profile_manager.save_section(PROFILE_SECTION, SAVED_CATEGORY_MAP, {}, [])

    out_path = tmp_path / "tax.xlsx"
    monkeypatch.setattr(module, "QFileDialog", _fake_file_dialog(out_path))
    messages = _Messages()
    monkeypatch.setattr(module, "QMessageBox", messages)

    exporter(tab)

    kinds = [kind for kind, _ in messages.calls]
    assert "critical" not in kinds, messages.calls
    assert kinds == ["information"]
    assert out_path.exists()
    wb = load_workbook(out_path, data_only=True)
    assert "Summary" in wb.sheetnames


if __name__ == "__main__":
    unittest.main()
