"""Slice 1 #17: balance-sheet section headers carry no 0.00 amount."""
from decimal import Decimal as D
from types import SimpleNamespace

import html_renderers
import report_builders


def _built():
    header = SimpleNamespace(
        label="Current Assets", amount=D("0"), indent=0, is_total=False,
        is_section_header=True, compare_amount=None)
    data = SimpleNamespace(
        label="Checking Account", amount=D("10"), indent=1, is_total=False,
        is_section_header=False, compare_amount=None)
    return {
        "sections": [SimpleNamespace(title="Assets", lines=[header, data])],
        "balance_check": {"balanced": True},
    }


def test_html_header_row_has_no_zero_amount():
    html = html_renderers.render_balance_sheet_statement_html(_built(), "As of")
    assert ">0.00<" not in html


def test_xlsx_header_row_has_no_zero_amount(tmp_path):
    import openpyxl

    path = tmp_path / "balance.xlsx"
    report_builders.export_balance_sheet_xlsx(_built(), str(path), "As of")
    sheet = openpyxl.load_workbook(path).active
    for row in sheet.iter_rows():
        if row[0].value == "Current Assets":
            assert row[1].value is None
            return
    raise AssertionError("header row not found in the workbook")
