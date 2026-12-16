"""Slice 1 #17: balance-sheet section headers carry no 0.00 amount.

Both renderers are fed the structure returned by the real
``build_balance_sheet()`` over a real ledger, not a hand-built namespace: a
regression in the builder or in either renderer has to show up here.
"""
import re

import html_renderers
import report_builders
from ledger import GeneralLedger

DEK = "ab" * 32
AS_OF = "2026-01-31"


def _real_balance_sheet(tmp_path):
    gl = GeneralLedger(str(tmp_path / "balance.db"), DEK)
    ok, msg = gl.set_base_currency("CAD")
    assert ok, msg
    # A balanced posting so the statement carries real amounts. The default
    # chart also emits zero-balance account lines (e.g. Credit Card), so
    # "no 0.00 anywhere in the output" would be wrong -- the claim is about
    # the header rows only.
    ok, msg = gl.record_transaction(
        "2026-01-05", "lunch",
        [("Groceries", "5.00", "0"), ("Checking Account", "0", "5.00")],
    )
    assert ok, msg
    built = report_builders.build_balance_sheet(gl, AS_OF)
    headers = [line for section in built["sections"] for line in section.lines
               if line.is_section_header]
    assert headers, "build_balance_sheet emitted no section headers"
    return built, headers


def _html_row_for(html: str, label: str):
    """The <tr> whose first cell is exactly `label`, or None."""
    marker = f">{label}</td>"
    index = html.find(marker)
    if index < 0:
        return None
    start = html.rfind("<tr>", 0, index)
    end = html.find("</tr>", index)
    if start < 0 or end < 0:
        return None
    return html[start:end + len("</tr>")]


def test_html_header_row_has_no_zero_amount(tmp_path):
    built, headers = _real_balance_sheet(tmp_path)
    html = html_renderers.render_balance_sheet_statement_html(built, "As of")

    for header in headers:
        row = _html_row_for(html, header.label)
        assert row is not None, f"header {header.label!r} missing from the HTML"
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S)
        assert len(cells) == 2, f"unexpected header row shape: {row!r}"
        assert cells[1] == "", (
            f"header {header.label!r} rendered an amount cell {cells[1]!r} "
            "instead of a blank"
        )


def test_xlsx_header_row_has_no_zero_amount(tmp_path):
    import openpyxl

    built, headers = _real_balance_sheet(tmp_path)
    path = tmp_path / "balance.xlsx"
    report_builders.export_balance_sheet_xlsx(built, str(path), "As of")
    sheet = openpyxl.load_workbook(path).active

    for header in headers:
        wanted = ("    " * header.indent) + header.label
        for row in sheet.iter_rows():
            if row[0].value == wanted:
                amount = sheet.cell(row=row[0].row, column=2).value
                assert amount is None, (
                    f"header {header.label!r} exported amount {amount!r} "
                    "instead of a blank"
                )
                break
        else:
            raise AssertionError(f"header row {wanted!r} not found in the workbook")
