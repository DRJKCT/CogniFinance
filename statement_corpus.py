"""statement_corpus.py ver 0.1
For CogniFinance ver 0.9.73

Qt-free labelled-corpus schema, validation, digest and deterministic synthetic
generator for the statement measurement harness (Local AI Slice 2a).

A corpus directory holds ``manifest.json``, ``documents/*.pdf`` and
``labels/*.json``.  The same schema serves the generated synthetic corpus
(``generate_synthetic_corpus``; written into a temporary directory, never
committed) and a private real corpus supplied with ``statement_eval.py
--corpus DIR``.  The manifest and label rules are the Component 1 contract in
``docs/designs/measurement_and_positional_extraction.md``; the labelling guide
is ``docs/statement_corpus.md``.

The generator draws reportlab PDFs from ``SYNTHETIC_SPECS`` with a fixed
geometry (612x792 pt page, 40 pt margins, 9 pt Helvetica, 12 pt leading, fixed
column x positions per layout).  Every word stays inside a column span -- the
column boundaries are the midpoints between adjacent header spans and the outer
columns extend to the page margins -- and at least 12 pt from a boundary, so a
coordinate-based extractor cannot misassign a word.  The only exceptions are
the header line's currency markers (``(EUR)``) and the boilerplate title/footer
lines, which are never row cells; the fixture still keeps those inside the
outer margins.  Two generations produce byte-identical manifest, labels and
PDFs with the pinned reportlab 5.0.1 (``Canvas(..., invariant=1)``; no
timestamps).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

__all__ = [
    "CONTENT_LEFT",
    "Corpus",
    "CorpusDocument",
    "CorpusError",
    "DocLabels",
    "FOOTER_RIGHT",
    "LabelRow",
    "LAYOUT_COLUMNS",
    "MARGIN",
    "PAGE_HEIGHT",
    "PAGE_WIDTH",
    "SCHEMA_VERSION",
    "SYNTHETIC_CORPUS_ID",
    "SYNTHETIC_SPECS",
    "bank_truth",
    "corpus_digest",
    "credit_truth",
    "generate_corpus",
    "generate_synthetic_corpus",
    "load_corpus",
    "make_spec",
    "render_document",
    "validate_corpus",
    "write_json",
]

SCHEMA_VERSION = 1
SYNTHETIC_CORPUS_ID = "cognifinance_statements_synthetic_v1"

# --- page geometry (Component 1) -------------------------------------------
PAGE_WIDTH = 612.0
PAGE_HEIGHT = 792.0
MARGIN = 40.0
#: Text starts 12 pt inside the 40 pt margin so even the edge words are at
#: least 12 pt from the page margin (the outer column boundary).
CONTENT_LEFT = MARGIN + 12.0
#: Right-aligned titles and footers end 12 pt inside the right margin.
FOOTER_RIGHT = PAGE_WIDTH - MARGIN - 12.0
FONT_NAME = "Helvetica"
FONT_SIZE = 9.0
LEADING = 12.0
#: Top baseline: the first line's cap height sits inside the 40 pt top margin.
TOP_BASELINE = PAGE_HEIGHT - MARGIN - FONT_SIZE
BOTTOM_BASELINE = MARGIN

#: Per-word jitter for the jitter fixture: +-0.8 pt vertically, +-1.2 pt
#: horizontally, so a row's within-line spread is at most 1.6 pt (the
#: positional cluster tolerance is 2.0 pt).
JITTER_X = 1.2
JITTER_Y = 0.8
#: Word gap used when the jitter fixture draws a row word by word (a 6 pt gap
#: keeps the words separate under pdfplumber's 3 pt x tolerance).
JITTER_GAP = 6.0

#: Fixed column x positions per layout.  ``title`` is only used by the CIBC
#: header line, which carries the title and the column headings together.
_LAYOUTS: dict[str, dict[str, Any]] = {
    "cibc_credit_card": {
        "columns": {
            "title": 52.0,
            "date": 190.0,
            "post_date": 258.0,
            "description": 322.0,
            "category": 412.0,
            "amount": 478.0,
        },
        "column_order": ("date", "post_date", "description", "category", "amount"),
    },
    "tangerine_bank": {
        "columns": {
            "date": 52.0,
            "description": 224.0,
            "amount": 372.0,
            "balance": 442.0,
        },
        "column_order": ("date", "description", "amount", "balance"),
    },
    "tangerine_credit_card": {
        "columns": {
            "date": 52.0,
            "post_date": 146.0,
            "description": 226.0,
            "category": 364.0,
            "amount": 426.0,
        },
        "column_order": ("date", "post_date", "description", "category", "amount"),
    },
    "generic_bank_columns": {
        "columns": {
            "date": 54.0,
            "description": 190.0,
            "amount": 394.0,
            "balance": 452.0,
        },
        "column_order": ("date", "description", "amount", "balance"),
    },
    "european_comma_bank": {
        "columns": {
            "date": 54.0,
            "description": 190.0,
            "amount": 394.0,
            "balance": 480.0,
        },
        "column_order": ("date", "description", "amount", "balance"),
    },
    "cr_dr_bank": {
        "columns": {
            "date": 54.0,
            "description": 190.0,
            "amount": 394.0,
        },
        "column_order": ("date", "description", "amount"),
    },
    "generic_credit_card_columns": {
        "columns": {
            "date": 54.0,
            "description": 238.0,
            "amount": 400.0,
        },
        "column_order": ("date", "description", "amount"),
    },
    "headerless": {
        "columns": {
            "date": 54.0,
            "description": 190.0,
            "amount": 394.0,
            "balance": 452.0,
        },
        "column_order": ("date", "description", "amount", "balance"),
    },
    # Local AI Slice 3a (D12): unusual headers that bind no positional column
    # (none of when/narrative/ref/money/running is in the default vocabulary
    # or any shipped template), at fixed x positions.
    "odd_headers": {
        "columns": {
            "when": 54.0,
            "narrative": 150.0,
            "ref": 340.0,
            "money": 400.0,
            "running": 470.0,
        },
        "column_order": ("when", "narrative", "ref", "money", "running"),
    },
    "scanned": {"columns": {}, "column_order": ()},
}

#: Logical column order per layout, used to join a body line's cells into its
#: extracted row text and to draw the cells at their fixed x positions.
LAYOUT_COLUMNS: dict[str, tuple[str, ...]] = {
    name: layout["column_order"] for name, layout in _LAYOUTS.items()
}


# ---------------------------------------------------------------------------
# dataclasses (Component 1)
# ---------------------------------------------------------------------------

@dataclass
class LabelRow:
    """One labelled truth row."""

    index: int
    date: str
    description: str
    amount: Decimal
    balance: Decimal | None
    direction: str
    contra_account: str


@dataclass
class DocLabels:
    """The label file for one document."""

    document_id: str
    rows: list[LabelRow]
    opening_balance: Decimal | None
    closing_balance: Decimal | None
    expected_candidates: int
    oracle: str


@dataclass
class CorpusDocument:
    """One manifest document; ``labels`` is the loaded label file."""

    id: str
    file: str
    bank: str | None
    statement_type: str
    layout: str
    locale: str
    currency: str
    pages: int
    truth_rows: int
    labels: DocLabels
    tags: list[str]
    synthetic: bool
    expected_outcome: str


@dataclass
class Corpus:
    """A validated corpus directory."""

    root: Path
    id: str
    documents: list[CorpusDocument]
    digest: str


class CorpusError(ValueError):
    """Raised by ``load_corpus`` with every validation error joined by newlines."""


# ---------------------------------------------------------------------------
# synthetic specs
# ---------------------------------------------------------------------------

def _truth(date_value: str, description: str, amount: str,
           balance: str | None, direction: str, contra_account: str) -> dict:
    return {
        "date": date_value,
        "description": description,
        "amount": Decimal(amount),
        "balance": None if balance is None else Decimal(balance),
        "direction": direction,
        "contra_account": contra_account,
    }


def _spec(
    *,
    id: str,
    layout: str,
    bank: str | None,
    statement_type: str,
    locale: str = "en-CA",
    currency: str = "CAD",
    pages: int = 1,
    title: tuple[str, ...] = (),
    title_align: str = "left",
    header: tuple[tuple[str, str], ...] = (),
    body: tuple[tuple[dict, ...], ...] = (),
    row_texts: tuple[str, ...] = (),
    footer: tuple[str, ...] = (),
    rows: tuple[dict, ...] = (),
    opening_balance: str | None = None,
    closing_balance: str | None = None,
    declared_total: str | None = None,
    oracle: str = "none",
    expected_candidates: int | None = None,
    expected_outcome: str = "rows",
    tags: tuple[str, ...] = (),
    jitter: bool = False,
) -> dict:
    return {
        "id": id,
        "layout": layout,
        "bank": bank,
        "statement_type": statement_type,
        "locale": locale,
        "currency": currency,
        "pages": pages,
        "expected_outcome": expected_outcome,
        "oracle": oracle,
        "expected_candidates": (
            len(rows) if expected_candidates is None else expected_candidates),
        "opening_balance": (
            None if opening_balance is None else Decimal(opening_balance)),
        "closing_balance": (
            None if closing_balance is None else Decimal(closing_balance)),
        "declared_total": (
            None if declared_total is None else Decimal(declared_total)),
        "tags": list(tags),
        "title": list(title),
        "title_align": title_align,
        "header": [list(cell) for cell in header],
        "body": [[dict(line) for line in page] for page in body],
        "row_texts": list(row_texts),
        "footer": list(footer),
        "rows": [dict(row) for row in rows],
        "jitter": jitter,
    }


def _cibc_rows(descriptions_and_amounts: tuple[tuple[str, str, str, str], ...],
               ) -> list[dict]:
    """Truth rows for the CIBC credit-card fixtures (one-word descriptions)."""
    return [
        _truth(date_value, description, amount, None, "outflow", "Credit Card")
        for date_value, description, amount, _category in descriptions_and_amounts
    ]


_CIBC_HEADER = (
    ("title", "CIBC Credit Card Statement"),
    ("date", "Trans date"),
    ("post_date", "Post date"),
    ("description", "Description"),
    ("category", "Category"),
    ("amount", "Amount"),
)
_CIBC_FOOTER = ("Card number 1234", "Page 1 of 1")

_BANK_HEADER = (
    ("date", "Date"),
    ("description", "Description"),
    ("amount", "Amount"),
    ("balance", "Balance"),
)
_BANK_FOOTER = ("Page 1 of 1",)
_MULTIPAGE_FOOTER = ("Page {page} of {pages}",)

_CIBC_CLEAN_ROWS = (
    ("11-05", "COFFEE", "20.00", "Dining"),
    ("11-08", "GROCERY", "45.00", "Groceries"),
    ("11-12", "TRANSIT", "30.00", "Transit"),
)


def _build_large_spec() -> dict:
    """The ten-page, 350-row generic bank statement."""
    body_pages: list[list[dict]] = []
    row_texts: list[str] = []
    truth: list[dict] = []
    running = Decimal("1000.00")
    start = date(2025, 1, 1)
    current_page: list[dict] = [{"description": "Opening Balance", "balance": "1,000.00"}]
    row_texts.append("Opening Balance 1,000.00")
    for number in range(1, 351):
        printed_amount = "1.00" if number % 2 == 1 else "2.00"
        delta = Decimal("-1.00") if number % 2 == 1 else Decimal("2.00")
        running += delta
        day = (start + timedelta(days=number - 1)).isoformat()
        description = f"ITEM {number:03d}"
        balance_text = f"{running:,.2f}"
        current_page.append({
            "date": day,
            "description": description,
            "amount": printed_amount,
            "balance": balance_text,
        })
        row_texts.append(f"{day} {description} {printed_amount} {balance_text}")
        truth.append(_truth(
            day, description, str(delta), f"{running:.2f}",
            "outflow" if delta < 0 else "inflow", "Checking Account"))
        if number % 35 == 0:
            body_pages.append(current_page)
            current_page = []
    body_pages[-1].append({"description": "Closing Balance", "balance": "1,175.00"})
    row_texts.append("Closing Balance 1,175.00")
    return _spec(
        id="generic_bank_large",
        layout="generic_bank_columns",
        bank=None,
        statement_type="bank",
        pages=10,
        title=("Bank Statement",),
        header=_BANK_HEADER,
        body=tuple(tuple(page) for page in body_pages),
        row_texts=tuple(row_texts),
        footer=_MULTIPAGE_FOOTER,
        rows=tuple(truth),
        opening_balance="1000.00",
        closing_balance="1175.00",
        oracle="balance_chain",
        tags=("generic", "bank", "large", "balance_chain"),
    )


_TANGERINE_BANK_HEADER = (
    ("date", "Transaction Date"),
    ("description", "Transaction Description"),
    ("amount", "Amount($)"),
    ("balance", "Balance($)"),
)
_TANGERINE_BANK_FOOTER = ("Tangerine Bank - Page 1 of 1",)
_TANGERINE_CREDIT_HEADER = (
    ("date", "Transaction Date"),
    ("post_date", "Posted Date"),
    ("description", "Description"),
    ("category", "Category"),
    ("amount", "Amount"),
)
_TANGERINE_CREDIT_FOOTER = ("Tangerine Bank - Page 1 of 1",)
_EUROPEAN_HEADER = (
    ("date", "Date"),
    ("description", "Description"),
    ("amount", "Amount (EUR)"),
    ("balance", "Balance (EUR)"),
)
_CR_DR_HEADER = (
    ("date", "Date"),
    ("description", "Description"),
    ("amount", "Amount"),
)
_CREDIT_HEADER = (
    ("date", "Date"),
    ("description", "Description"),
    ("amount", "Amount"),
)


def _bank_truth(date_value: str, description: str, amount: str, balance: str,
                direction: str, contra: str = "Checking Account") -> dict:
    return _truth(date_value, description, amount, balance, direction, contra)


def _credit_truth(day: str, description: str, amount: str) -> dict:
    return _truth(day, description, amount, None, "outflow", "Credit Card")


SYNTHETIC_SPECS: list[dict] = [
    # 1. Clean CIBC credit-card shape: title and column headings on one line.
    _spec(
        id="cibc_credit_clean",
        layout="cibc_credit_card",
        bank="cibc",
        statement_type="credit_card",
        header=_CIBC_HEADER,
        body=((
            {"date": "Nov 05", "post_date": "Nov 06", "description": "COFFEE",
             "category": "Dining", "amount": "20.00"},
            {"date": "Nov 08", "post_date": "Nov 10", "description": "GROCERY",
             "category": "Groceries", "amount": "45.00"},
            {"date": "Nov 12", "post_date": "Nov 13", "description": "TRANSIT",
             "category": "Transit", "amount": "30.00"},
        ),),
        row_texts=(
            "Nov 05 Nov 06 COFFEE Dining 20.00",
            "Nov 08 Nov 10 GROCERY Groceries 45.00",
            "Nov 12 Nov 13 TRANSIT Transit 30.00",
        ),
        footer=_CIBC_FOOTER,
        rows=tuple(_cibc_rows(_CIBC_CLEAN_ROWS)),
        oracle="none",
        tags=("cibc", "credit_card", "clean"),
    ),
    # 2. CIBC credit card with a wrapped row: the parser reads "AMAZON".
    _spec(
        id="cibc_credit_wrapped",
        layout="cibc_credit_card",
        bank="cibc",
        statement_type="credit_card",
        header=_CIBC_HEADER,
        body=((
            {"date": "Nov 05", "post_date": "Nov 06", "description": "COFFEE",
             "category": "Dining", "amount": "20.00"},
            {"date": "Nov 08", "post_date": "Nov 10", "description": "AMAZON",
             "category": "Dining", "amount": "45.00"},
            {"description": "ORDER 5678"},
            {"date": "Nov 12", "post_date": "Nov 13", "description": "TRANSIT",
             "category": "Transit", "amount": "30.00"},
        ),),
        row_texts=(
            "Nov 05 Nov 06 COFFEE Dining 20.00",
            "Nov 08 Nov 10 AMAZON Dining 45.00",
            "ORDER 5678",
            "Nov 12 Nov 13 TRANSIT Transit 30.00",
        ),
        footer=_CIBC_FOOTER,
        rows=(
            _truth("11-05", "COFFEE", "20.00", None, "outflow", "Credit Card"),
            _truth("11-08", "AMAZON ORDER 5678", "45.00", None, "outflow",
                   "Credit Card"),
            _truth("11-12", "TRANSIT", "30.00", None, "outflow", "Credit Card"),
        ),
        oracle="none",
        tags=("cibc", "credit_card", "wrapped"),
    ),
    # 3. Clean Tangerine bank shape: balance chain, census oracle.
    _spec(
        id="tangerine_bank_clean",
        layout="tangerine_bank",
        bank="tangerine",
        statement_type="bank",
        title=("Tangerine Bank Statement",),
        header=_TANGERINE_BANK_HEADER,
        body=((
            {"description": "Opening Balance", "balance": "1,000.00"},
            {"date": "05 Nov 2025", "description": "COFFEE SHOP", "amount": "20.00",
             "balance": "980.00"},
            {"date": "10 Nov 2025", "description": "BILL PAYMENT", "amount": "45.00",
             "balance": "935.00"},
            {"date": "25 Nov 2025", "description": "PAYROLL DEPOSIT", "amount": "30.00",
             "balance": "965.00"},
            {"description": "Closing Balance", "balance": "965.00"},
        ),),
        row_texts=(
            "Opening Balance 1,000.00",
            "05 Nov 2025 COFFEE SHOP 20.00 980.00",
            "10 Nov 2025 BILL PAYMENT 45.00 935.00",
            "25 Nov 2025 PAYROLL DEPOSIT 30.00 965.00",
            "Closing Balance 965.00",
        ),
        footer=_TANGERINE_BANK_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-10", "BILL PAYMENT", "-45.00", "935.00", "outflow"),
            _bank_truth("2025-11-25", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow"),
        ),
        opening_balance="1000.00",
        closing_balance="965.00",
        oracle="balance_chain",
        tags=("tangerine", "bank", "clean", "balance_chain"),
    ),
    # 4. Tangerine bank with a wrapped row: the parser reads "AMAZON MARKETPLACE".
    _spec(
        id="tangerine_bank_wrapped",
        layout="tangerine_bank",
        bank="tangerine",
        statement_type="bank",
        title=("Tangerine Bank Statement",),
        header=_TANGERINE_BANK_HEADER,
        body=((
            {"description": "Opening Balance", "balance": "1,000.00"},
            {"date": "05 Nov 2025", "description": "COFFEE SHOP", "amount": "20.00",
             "balance": "980.00"},
            {"date": "10 Nov 2025", "description": "AMAZON MARKETPLACE",
             "amount": "45.00", "balance": "935.00"},
            {"description": "ORDER 5678"},
            {"date": "25 Nov 2025", "description": "PAYROLL DEPOSIT", "amount": "30.00",
             "balance": "965.00"},
            {"description": "Closing Balance", "balance": "965.00"},
        ),),
        row_texts=(
            "Opening Balance 1,000.00",
            "05 Nov 2025 COFFEE SHOP 20.00 980.00",
            "10 Nov 2025 AMAZON MARKETPLACE 45.00 935.00",
            "ORDER 5678",
            "25 Nov 2025 PAYROLL DEPOSIT 30.00 965.00",
            "Closing Balance 965.00",
        ),
        footer=_TANGERINE_BANK_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-10", "AMAZON MARKETPLACE ORDER 5678", "-45.00",
                        "935.00", "outflow"),
            _bank_truth("2025-11-25", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow"),
        ),
        opening_balance="1000.00",
        closing_balance="965.00",
        oracle="balance_chain",
        tags=("tangerine", "bank", "wrapped", "balance_chain"),
    ),
    # 5. Tangerine credit card carrying a printed total (`$` amounts, blank
    # Category column).  The deterministic parser reports no oracle, so the
    # baseline records ORACLE_MISMATCH here.
    _spec(
        id="tangerine_credit_total",
        layout="tangerine_credit_card",
        bank="tangerine",
        statement_type="credit_card",
        # Right-aligned: the long title would otherwise cross the date/post-date
        # column boundary at the 612 pt page width.
        title=("Tangerine Credit Card Statement",),
        title_align="right",
        header=_TANGERINE_CREDIT_HEADER,
        body=((
            {"date": "05-Nov-2025", "post_date": "06-Nov-2025",
             "description": "COFFEE SHOP", "amount": "$20.00"},
            {"date": "08-Nov-2025", "post_date": "10-Nov-2025",
             "description": "GROCERY STORE", "amount": "$30.00"},
            {"date": "12-Nov-2025", "post_date": "13-Nov-2025",
             "description": "TRANSIT PASS", "amount": "$70.00"},
            {"description": "Total purchases", "amount": "$120.00"},
        ),),
        row_texts=(
            "05-Nov-2025 06-Nov-2025 COFFEE SHOP $20.00",
            "08-Nov-2025 10-Nov-2025 GROCERY STORE $30.00",
            "12-Nov-2025 13-Nov-2025 TRANSIT PASS $70.00",
            "Total purchases $120.00",
        ),
        footer=_TANGERINE_CREDIT_FOOTER,
        rows=(
            _credit_truth("2025-11-05", "COFFEE SHOP", "20.00"),
            _credit_truth("2025-11-08", "GROCERY STORE", "30.00"),
            _credit_truth("2025-11-12", "TRANSIT PASS", "70.00"),
        ),
        declared_total="120.00",
        oracle="statement_total",
        tags=("tangerine", "credit_card", "total", "statement_total"),
    ),
    # 6. Generic bank layout with a running balance.
    _spec(
        id="generic_bank_columns",
        layout="generic_bank_columns",
        bank=None,
        statement_type="bank",
        title=("Bank Statement",),
        header=_BANK_HEADER,
        body=((
            {"description": "Opening Balance", "balance": "1,000.00"},
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00",
             "balance": "980.00"},
            {"date": "2025-11-08", "description": "GROCERY STORE", "amount": "45.00",
             "balance": "935.00"},
            {"date": "2025-11-12", "description": "PAYROLL DEPOSIT", "amount": "30.00",
             "balance": "965.00"},
            {"date": "2025-11-20", "description": "TRANSIT PASS", "amount": "15.00",
             "balance": "950.00"},
            {"description": "Closing Balance", "balance": "950.00"},
        ),),
        row_texts=(
            "Opening Balance 1,000.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-08 GROCERY STORE 45.00 935.00",
            "2025-11-12 PAYROLL DEPOSIT 30.00 965.00",
            "2025-11-20 TRANSIT PASS 15.00 950.00",
            "Closing Balance 950.00",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-08", "GROCERY STORE", "-45.00", "935.00", "outflow"),
            _bank_truth("2025-11-12", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow"),
            _bank_truth("2025-11-20", "TRANSIT PASS", "-15.00", "950.00", "outflow"),
        ),
        opening_balance="1000.00",
        closing_balance="950.00",
        oracle="balance_chain",
        tags=("generic", "bank", "balance_chain"),
    ),
    # 7. Three-page generic bank statement: repeated title/header/footer and a
    # continuation line at the top of page 2, after the repeated header.
    _spec(
        id="generic_bank_multipage",
        layout="generic_bank_columns",
        bank=None,
        statement_type="bank",
        pages=3,
        title=("Bank Statement",),
        header=_BANK_HEADER,
        body=(
            (
                {"description": "Opening Balance", "balance": "1,000.00"},
                {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00",
                 "balance": "980.00"},
                {"date": "2025-11-07", "description": "GROCERY STORE", "amount": "25.00",
                 "balance": "955.00"},
                {"date": "2025-11-12", "description": "AMAZON MARKETPLACE",
                 "amount": "45.00", "balance": "910.00"},
            ),
            (
                {"description": "ORDER 5678"},
                {"date": "2025-11-14", "description": "TRANSIT PASS", "amount": "15.00",
                 "balance": "895.00"},
                {"date": "2025-11-18", "description": "PAYROLL DEPOSIT", "amount": "30.00",
                 "balance": "925.00"},
                {"date": "2025-11-22", "description": "COFFEE SHOP", "amount": "10.00",
                 "balance": "915.00"},
            ),
            (
                {"date": "2025-11-26", "description": "GROCERY STORE", "amount": "25.00",
                 "balance": "890.00"},
                {"date": "2025-11-28", "description": "TRANSIT PASS", "amount": "15.00",
                 "balance": "875.00"},
                {"description": "Closing Balance", "balance": "875.00"},
            ),
        ),
        row_texts=(
            "Opening Balance 1,000.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-07 GROCERY STORE 25.00 955.00",
            "2025-11-12 AMAZON MARKETPLACE 45.00 910.00",
            "ORDER 5678",
            "2025-11-14 TRANSIT PASS 15.00 895.00",
            "2025-11-18 PAYROLL DEPOSIT 30.00 925.00",
            "2025-11-22 COFFEE SHOP 10.00 915.00",
            "2025-11-26 GROCERY STORE 25.00 890.00",
            "2025-11-28 TRANSIT PASS 15.00 875.00",
            "Closing Balance 875.00",
        ),
        footer=_MULTIPAGE_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-07", "GROCERY STORE", "-25.00", "955.00", "outflow"),
            _bank_truth("2025-11-12", "AMAZON MARKETPLACE ORDER 5678", "-45.00",
                        "910.00", "outflow"),
            _bank_truth("2025-11-14", "TRANSIT PASS", "-15.00", "895.00", "outflow"),
            _bank_truth("2025-11-18", "PAYROLL DEPOSIT", "30.00", "925.00", "inflow"),
            _bank_truth("2025-11-22", "COFFEE SHOP", "-10.00", "915.00", "outflow"),
            _bank_truth("2025-11-26", "GROCERY STORE", "-25.00", "890.00", "outflow"),
            _bank_truth("2025-11-28", "TRANSIT PASS", "-15.00", "875.00", "outflow"),
        ),
        opening_balance="1000.00",
        closing_balance="875.00",
        oracle="balance_chain",
        tags=("generic", "bank", "multi_page", "balance_chain"),
    ),
    # 8. Ten pages x 35 rows = 350 rows.
    _build_large_spec(),
    # 9. Coordinate-jittered and word-split generic bank statement.
    _spec(
        id="generic_bank_jitter",
        layout="generic_bank_columns",
        bank=None,
        statement_type="bank",
        title=("Bank Statement",),
        header=_BANK_HEADER,
        body=((
            {"description": "Opening Balance", "balance": "1,000.00"},
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00",
             "balance": "980.00"},
            {"date": "2025-11-08", "description": "GROCERY STORE", "amount": "45.00",
             "balance": "935.00"},
            {"date": "2025-11-12", "description": "PAYROLL DEPOSIT", "amount": "30.00",
             "balance": "965.00"},
            {"date": "2025-11-20", "description": "TRANSIT PASS", "amount": "15.00",
             "balance": "950.00"},
            {"description": "Closing Balance", "balance": "950.00"},
        ),),
        row_texts=(
            "Opening Balance 1,000.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-08 GROCERY STORE 45.00 935.00",
            "2025-11-12 PAYROLL DEPOSIT 30.00 965.00",
            "2025-11-20 TRANSIT PASS 15.00 950.00",
            "Closing Balance 950.00",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-08", "GROCERY STORE", "-45.00", "935.00", "outflow"),
            _bank_truth("2025-11-12", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow"),
            _bank_truth("2025-11-20", "TRANSIT PASS", "-15.00", "950.00", "outflow"),
        ),
        opening_balance="1000.00",
        closing_balance="950.00",
        oracle="balance_chain",
        tags=("generic", "bank", "jitter", "balance_chain"),
        jitter=True,
    ),
    # 10. Comma-decimal EUR bank statement.
    _spec(
        id="european_comma_bank",
        layout="european_comma_bank",
        bank=None,
        statement_type="bank",
        locale="de-DE",
        currency="EUR",
        title=("Bank Statement",),
        header=_EUROPEAN_HEADER,
        body=((
            {"description": "Opening Balance", "balance": "1.000,00"},
            {"date": "05.11.2025", "description": "COFFEE SHOP", "amount": "20,00",
             "balance": "980,00"},
            {"date": "08.11.2025", "description": "GROCERY STORE", "amount": "45,00",
             "balance": "935,00"},
            {"date": "12.11.2025", "description": "PAYROLL DEPOSIT", "amount": "30,00",
             "balance": "965,00"},
            {"date": "20.11.2025", "description": "TRANSIT PASS", "amount": "15,00",
             "balance": "950,00"},
            {"description": "Closing Balance", "balance": "950,00"},
        ),),
        row_texts=(
            "Opening Balance 1.000,00",
            "05.11.2025 COFFEE SHOP 20,00 980,00",
            "08.11.2025 GROCERY STORE 45,00 935,00",
            "12.11.2025 PAYROLL DEPOSIT 30,00 965,00",
            "20.11.2025 TRANSIT PASS 15,00 950,00",
            "Closing Balance 950,00",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-08", "GROCERY STORE", "-45.00", "935.00", "outflow"),
            _bank_truth("2025-11-12", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow"),
            _bank_truth("2025-11-20", "TRANSIT PASS", "-15.00", "950.00", "outflow"),
        ),
        opening_balance="1000.00",
        closing_balance="950.00",
        oracle="balance_chain",
        tags=("generic", "bank", "comma_decimal", "eur", "balance_chain"),
    ),
    # 11. CR/DR-suffix bank layout without a balance.
    _spec(
        id="cr_dr_bank",
        layout="cr_dr_bank",
        bank=None,
        statement_type="bank",
        title=("Bank Statement",),
        header=_CR_DR_HEADER,
        body=((
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00 DR"},
            {"date": "2025-11-08", "description": "REFUND", "amount": "45.00 CR"},
            {"date": "2025-11-12", "description": "TRANSIT PASS", "amount": "15.00 DR"},
        ),),
        row_texts=(
            "2025-11-05 COFFEE SHOP 20.00 DR",
            "2025-11-08 REFUND 45.00 CR",
            "2025-11-12 TRANSIT PASS 15.00 DR",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", None, "outflow"),
            _bank_truth("2025-11-08", "REFUND", "45.00", None, "inflow"),
            _bank_truth("2025-11-12", "TRANSIT PASS", "-15.00", None, "outflow"),
        ),
        oracle="none",
        tags=("generic", "bank", "cr_dr", "no_balance"),
    ),
    # 12. Generic credit-card layout with a matching printed total.
    _spec(
        id="generic_credit_card_columns",
        layout="generic_credit_card_columns",
        bank=None,
        statement_type="credit_card",
        title=("Credit Card Statement",),
        header=_CREDIT_HEADER,
        body=((
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00"},
            {"date": "2025-11-08", "description": "GROCERY STORE", "amount": "30.00"},
            {"date": "2025-11-12", "description": "TRANSIT PASS", "amount": "70.00"},
            {"description": "Total purchases", "amount": "120.00"},
        ),),
        row_texts=(
            "2025-11-05 COFFEE SHOP 20.00",
            "2025-11-08 GROCERY STORE 30.00",
            "2025-11-12 TRANSIT PASS 70.00",
            "Total purchases 120.00",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _credit_truth("2025-11-05", "COFFEE SHOP", "20.00"),
            _credit_truth("2025-11-08", "GROCERY STORE", "30.00"),
            _credit_truth("2025-11-12", "TRANSIT PASS", "70.00"),
        ),
        declared_total="120.00",
        oracle="statement_total",
        tags=("generic", "credit_card", "statement_total"),
    ),
    # 13. The same layout with a deliberately non-matching printed total.
    _spec(
        id="generic_credit_card_mismatch",
        layout="generic_credit_card_columns",
        bank=None,
        statement_type="credit_card",
        title=("Credit Card Statement",),
        header=_CREDIT_HEADER,
        body=((
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00"},
            {"date": "2025-11-08", "description": "GROCERY STORE", "amount": "30.00"},
            {"date": "2025-11-12", "description": "TRANSIT PASS", "amount": "70.00"},
            {"description": "Total purchases", "amount": "121.00"},
        ),),
        row_texts=(
            "2025-11-05 COFFEE SHOP 20.00",
            "2025-11-08 GROCERY STORE 30.00",
            "2025-11-12 TRANSIT PASS 70.00",
            "Total purchases 121.00",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _credit_truth("2025-11-05", "COFFEE SHOP", "20.00"),
            _credit_truth("2025-11-08", "GROCERY STORE", "30.00"),
            _credit_truth("2025-11-12", "TRANSIT PASS", "70.00"),
        ),
        declared_total="121.00",
        oracle="statement_total",
        tags=("generic", "credit_card", "statement_total", "total_mismatch"),
    ),
    # 14. Generic credit-card statement whose payee contains "CIBC": Auto Detect
    # dispatches it to the CIBC parser, which returns zero rows (the decoy).
    _spec(
        id="generic_credit_card_cibc_payee",
        layout="generic_credit_card_columns",
        bank=None,
        statement_type="credit_card",
        title=("Credit Card Statement",),
        header=_CREDIT_HEADER,
        body=((
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00"},
            {"date": "2025-11-08", "description": "CIBC VISA PAYMENT", "amount": "30.00"},
            {"date": "2025-11-12", "description": "TRANSIT PASS", "amount": "70.00"},
            {"description": "Total purchases", "amount": "120.00"},
        ),),
        row_texts=(
            "2025-11-05 COFFEE SHOP 20.00",
            "2025-11-08 CIBC VISA PAYMENT 30.00",
            "2025-11-12 TRANSIT PASS 70.00",
            "Total purchases 120.00",
        ),
        footer=_BANK_FOOTER,
        rows=(
            _credit_truth("2025-11-05", "COFFEE SHOP", "20.00"),
            _credit_truth("2025-11-08", "CIBC VISA PAYMENT", "30.00"),
            _credit_truth("2025-11-12", "TRANSIT PASS", "70.00"),
        ),
        declared_total="120.00",
        oracle="statement_total",
        tags=("generic", "credit_card", "cibc_payee", "decoy", "statement_total"),
    ),
    # 15. Headerless/ambiguous layout: headerless, no oracle, expected abstain.
    _spec(
        id="headerless_ambiguous",
        layout="headerless",
        bank=None,
        statement_type="bank",
        title=("Statement",),
        header=(),
        body=((
            {"date": "2025-11-05", "description": "COFFEE SHOP", "amount": "20.00",
             "balance": "980.00"},
            {"date": "2025-11-08", "description": "GROCERY STORE", "amount": "45.00",
             "balance": "935.00"},
            {"date": "2025-11-12", "description": "PAYROLL DEPOSIT", "amount": "30.00",
             "balance": "965.00"},
        ),),
        row_texts=(
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-08 GROCERY STORE 45.00 935.00",
            "2025-11-12 PAYROLL DEPOSIT 30.00 965.00",
        ),
        rows=(
            _bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow"),
            _bank_truth("2025-11-08", "GROCERY STORE", "-45.00", "935.00", "outflow"),
            _bank_truth("2025-11-12", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow"),
        ),
        oracle="none",
        expected_outcome="abstain",
        tags=("generic", "ambiguous", "headerless"),
    ),
    # 16. Text-less (scanned) PDF: a rectangle only, no text.
    _spec(
        id="scanned_empty",
        layout="scanned",
        bank=None,
        statement_type="bank",
        body=((),),
        row_texts=(),
        footer=(),
        rows=(),
        oracle="none",
        expected_outcome="abstain",
        tags=("generic", "scanned", "no_text"),
    ),
]

_SPEC_BY_ID: dict[str, dict] = {spec["id"]: spec for spec in SYNTHETIC_SPECS}


# ---------------------------------------------------------------------------
# validation (Component 1)
# ---------------------------------------------------------------------------

_MISSING = object()
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_MONEY_RE = re.compile(r"^-?\d+\.\d{2}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MMDD_DATE_RE = re.compile(r"^\d{2}-\d{2}$")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_money(value: Any) -> bool:
    return isinstance(value, str) and bool(_MONEY_RE.match(value))


def _valid_label_date(value: str) -> bool:
    if _ISO_DATE_RE.match(value):
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            return False
        return True
    if _MMDD_DATE_RE.match(value):
        # A fixed leap year avoids Python 3.14's year-less strptime ambiguity
        # and still accepts 02-29.
        try:
            datetime.strptime(f"2000-{value}", "%Y-%m-%d")
        except ValueError:
            return False
        return True
    return False


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path) -> tuple[Any, str | None]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle), None
    except FileNotFoundError:
        return None, "file not found"
    except (OSError, ValueError) as error:
        return None, f"not valid JSON: {error}"


def _resolve_relative(root: Path, relative: str) -> tuple[Path | None, str | None]:
    """Resolve a manifest path inside ``root``; reject absolute/escaping paths."""
    if not isinstance(relative, str) or not relative.strip():
        return None, "must be a relative path string"
    candidate = Path(relative)
    if candidate.is_absolute():
        return None, f"must be a relative path: {relative}"
    resolved = (root / candidate).resolve()
    root_resolved = root.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        return None, f"escapes the corpus directory: {relative}"
    return resolved, None


def _validate_labels(
    labels: dict,
    where: str,
    document_id: str | None,
    truth_rows: int | None,
    errors: list[str],
) -> None:
    schema_version = labels.get("schema_version", _MISSING)
    if not _is_int(schema_version) or schema_version != SCHEMA_VERSION:
        errors.append(
            f"{where}: schema_version must be {SCHEMA_VERSION} "
            f"(got {schema_version!r})")
    if document_id is not None and labels.get("document_id") != document_id:
        errors.append(
            f"{where}: document_id {labels.get('document_id')!r} does not "
            f"match the document id {document_id!r}")
    rows = labels.get("rows", _MISSING)
    if not isinstance(rows, list):
        errors.append(f"{where}: rows must be a list")
    else:
        for position, row in enumerate(rows):
            row_where = f"{where}.rows[{position}]"
            if not isinstance(row, dict):
                errors.append(f"{row_where}: must be an object")
                continue
            index = row.get("index", _MISSING)
            if not _is_int(index) or index != position:
                errors.append(
                    f"{row_where}: index must equal its position ({position})")
            date_value = row.get("date")
            if not isinstance(date_value, str) or not _valid_label_date(date_value):
                errors.append(
                    f"{row_where}: date must be YYYY-MM-DD or MM-DD "
                    f"(got {date_value!r})")
            description = row.get("description")
            if not isinstance(description, str) or not description.strip():
                errors.append(
                    f"{row_where}: description must be a non-empty string")
            elif len(description) > 80:
                errors.append(
                    f"{row_where}: description must be at most 80 characters "
                    f"(got {len(description)})")
            amount = row.get("amount", _MISSING)
            if not _is_money(amount):
                errors.append(
                    f"{row_where}: amount must be a two-decimal string "
                    f"(got {amount!r})")
            balance = row.get("balance", _MISSING)
            if balance is not _MISSING and balance is not None and not _is_money(balance):
                errors.append(
                    f"{row_where}: balance must be null or a two-decimal string "
                    f"(got {balance!r})")
            if row.get("direction") not in ("inflow", "outflow"):
                errors.append(
                    f"{row_where}: direction must be 'inflow' or 'outflow' "
                    f"(got {row.get('direction')!r})")
            if row.get("contra_account") not in ("Checking Account", "Credit Card"):
                errors.append(
                    f"{row_where}: contra_account must be 'Checking Account' or "
                    f"'Credit Card' (got {row.get('contra_account')!r})")
        if truth_rows is not None and len(rows) != truth_rows:
            errors.append(
                f"{where}: truth_rows is {truth_rows} but the labels carry "
                f"{len(rows)} rows")
    for field_name in ("opening_balance", "closing_balance"):
        value = labels.get(field_name, _MISSING)
        if value is _MISSING:
            errors.append(
                f"{where}: {field_name} is required (null or a two-decimal string)")
        elif value is not None and not _is_money(value):
            errors.append(
                f"{where}: {field_name} must be null or a two-decimal string "
                f"(got {value!r})")
    expected_candidates = labels.get("expected_candidates", _MISSING)
    if not _is_int(expected_candidates) or expected_candidates < 0:
        errors.append(
            f"{where}: expected_candidates must be an integer >= 0 "
            f"(got {expected_candidates!r})")
    if labels.get("oracle") not in ("balance_chain", "statement_total", "none"):
        errors.append(
            f"{where}: oracle must be 'balance_chain', 'statement_total' or "
            f"'none' (got {labels.get('oracle')!r})")


def validate_corpus(root) -> list[str]:
    """Return every manifest/label error for the corpus at ``root`` ([] if valid).

    Collects all errors instead of stopping at the first; never raises for a
    missing directory, an unreadable manifest or malformed label JSON.
    """
    root = Path(root)
    errors: list[str] = []
    if not root.is_dir():
        return [f"corpus directory not found: {root}"]
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return [f"manifest.json: file not found in {root}"]
    manifest, error = _load_json(manifest_path)
    if error:
        return [f"manifest.json: {error}"]
    if not isinstance(manifest, dict):
        return ["manifest.json: top-level value must be an object"]

    schema_version = manifest.get("schema_version", _MISSING)
    if not _is_int(schema_version) or schema_version != SCHEMA_VERSION:
        errors.append(
            f"manifest: schema_version must be {SCHEMA_VERSION} "
            f"(got {schema_version!r})")
    corpus_id = manifest.get("corpus_id", _MISSING)
    if not isinstance(corpus_id, str) or not corpus_id.strip():
        errors.append("manifest: corpus_id must be a non-empty string")
    documents = manifest.get("documents", _MISSING)
    if not isinstance(documents, list) or not documents:
        errors.append("manifest: documents must be a non-empty list")
        return errors

    seen_ids: set[str] = set()
    for position, document in enumerate(documents):
        where = f"manifest.documents[{position}]"
        if not isinstance(document, dict):
            errors.append(f"{where}: must be an object")
            continue
        document_id = document.get("id", _MISSING)
        if isinstance(document_id, str):
            where = f"manifest.documents[{position}] ({document_id})"
        if not isinstance(document_id, str) or not _SLUG_RE.match(document_id):
            errors.append(
                f"{where}: id must be a slug (lowercase letters, digits, '_' "
                f"or '-'; got {document_id!r})")
        elif document_id in seen_ids:
            errors.append(f"{where}: duplicate document id {document_id!r}")
        else:
            seen_ids.add(document_id)

        # `file`: relative, inside the corpus, exists and is a .pdf.
        file_relative = document.get("file", _MISSING)
        pdf_path: Path | None = None
        if not isinstance(file_relative, str):
            errors.append(
                f"{where}: file must be a relative path string "
                f"(got {file_relative!r})")
        else:
            pdf_path, resolve_error = _resolve_relative(root, file_relative)
            if resolve_error:
                errors.append(f"{where}: file {resolve_error}")
                pdf_path = None
            elif not pdf_path.is_file():
                errors.append(f"{where}: file does not exist: {file_relative}")
            elif pdf_path.suffix.lower() != ".pdf":
                errors.append(f"{where}: file must be a .pdf: {file_relative}")

        # `labels`: relative, inside the corpus, exists.
        label_relative = document.get("labels", _MISSING)
        label_path: Path | None = None
        if not isinstance(label_relative, str):
            errors.append(
                f"{where}: labels must be a relative path string "
                f"(got {label_relative!r})")
        else:
            label_path, resolve_error = _resolve_relative(root, label_relative)
            if resolve_error:
                errors.append(f"{where}: labels {resolve_error}")
                label_path = None
            elif not label_path.is_file():
                errors.append(
                    f"{where}: labels file does not exist: {label_relative}")

        bank = document.get("bank", _MISSING)
        if bank is _MISSING:
            errors.append(f"{where}: bank is required (a string or null)")
        elif bank is not None and not isinstance(bank, str):
            errors.append(
                f"{where}: bank must be a string or null (got {bank!r})")
        if document.get("statement_type") not in ("bank", "credit_card"):
            errors.append(
                f"{where}: statement_type must be 'bank' or 'credit_card' "
                f"(got {document.get('statement_type')!r})")
        for field_name in ("layout", "locale"):
            value = document.get(field_name, _MISSING)
            if not isinstance(value, str) or not value.strip():
                errors.append(
                    f"{where}: {field_name} must be a non-empty string "
                    f"(got {value!r})")
        currency = document.get("currency", _MISSING)
        if not isinstance(currency, str) or not _CURRENCY_RE.match(currency):
            errors.append(
                f"{where}: currency must be 3 uppercase letters (got {currency!r})")
        pages = document.get("pages", _MISSING)
        if not _is_int(pages) or pages < 1:
            errors.append(
                f"{where}: pages must be an integer >= 1 (got {pages!r})")
        truth_rows = document.get("truth_rows", _MISSING)
        truth_rows_value: int | None = None
        if not _is_int(truth_rows) or truth_rows < 0:
            errors.append(
                f"{where}: truth_rows must be an integer >= 0 (got {truth_rows!r})")
        else:
            truth_rows_value = truth_rows
        expected_outcome = document.get("expected_outcome", "rows")
        if expected_outcome not in ("rows", "abstain"):
            errors.append(
                f"{where}: expected_outcome must be 'rows' or 'abstain' "
                f"(got {expected_outcome!r})")
        tags = document.get("tags", _MISSING)
        if (
            tags is _MISSING
            or not isinstance(tags, list)
            or not all(isinstance(tag, str) for tag in tags)
        ):
            errors.append(f"{where}: tags must be a list of strings")
        synthetic = document.get("synthetic", True)
        if not isinstance(synthetic, bool):
            errors.append(
                f"{where}: synthetic must be a boolean (got {synthetic!r})")
        if "sha256" in document and document["sha256"] is not None:
            declared_hash = document["sha256"]
            if not isinstance(declared_hash, str):
                errors.append(f"{where}: sha256 must be a string")
            elif pdf_path is not None and pdf_path.is_file():
                actual_hash = _sha256_file(pdf_path)
                if declared_hash.lower() != actual_hash:
                    errors.append(
                        f"{where}: sha256 does not match the PDF "
                        f"({declared_hash[:12]}... != {actual_hash[:12]}...)")

        if label_path is not None and label_path.is_file():
            label_where = f"labels {label_relative}"
            labels, label_error = _load_json(label_path)
            if label_error:
                errors.append(f"{label_where}: {label_error}")
            elif not isinstance(labels, dict):
                errors.append(f"{label_where}: top-level value must be an object")
            else:
                _validate_labels(
                    labels,
                    label_where,
                    document_id if isinstance(document_id, str) else None,
                    truth_rows_value,
                    errors,
                )
    return errors


def load_corpus(root) -> Corpus:
    """Validate and load ``root``; raises ``CorpusError`` with every error."""
    root = Path(root)
    errors = validate_corpus(root)
    if errors:
        raise CorpusError("\n".join(errors))
    manifest, _error = _load_json(root / "manifest.json")
    if not isinstance(manifest, dict):  # pragma: no cover - validate guarantees it
        raise CorpusError("manifest.json: top-level value must be an object")
    documents: list[CorpusDocument] = []
    for raw in manifest["documents"]:
        label_path = (root / raw["labels"]).resolve()
        labels_data, _label_error = _load_json(label_path)
        assert isinstance(labels_data, dict)  # validate guarantees it
        rows = [
            LabelRow(
                index=int(row["index"]),
                date=row["date"],
                description=row["description"],
                amount=Decimal(row["amount"]),
                balance=(
                    None if row["balance"] is None else Decimal(row["balance"])),
                direction=row["direction"],
                contra_account=row["contra_account"],
            )
            for row in labels_data["rows"]
        ]
        labels = DocLabels(
            document_id=labels_data["document_id"],
            rows=rows,
            opening_balance=(
                None if labels_data["opening_balance"] is None
                else Decimal(labels_data["opening_balance"])),
            closing_balance=(
                None if labels_data["closing_balance"] is None
                else Decimal(labels_data["closing_balance"])),
            expected_candidates=int(labels_data["expected_candidates"]),
            oracle=labels_data["oracle"],
        )
        documents.append(CorpusDocument(
            id=raw["id"],
            file=raw["file"],
            bank=raw.get("bank"),
            statement_type=raw["statement_type"],
            layout=raw["layout"],
            locale=raw["locale"],
            currency=raw["currency"],
            pages=int(raw["pages"]),
            truth_rows=int(raw["truth_rows"]),
            labels=labels,
            tags=list(raw.get("tags", [])),
            synthetic=bool(raw.get("synthetic", True)),
            expected_outcome=raw.get("expected_outcome", "rows"),
        ))
    return Corpus(
        root=root.resolve(),
        id=manifest["corpus_id"],
        documents=documents,
        digest=corpus_digest(root),
    )


def corpus_digest(root) -> str:
    """SHA-256 over sorted (relative path, sha256) of manifest, labels, PDFs."""
    root = Path(root)
    entries: list[tuple[str, str]] = []
    manifest = root / "manifest.json"
    if manifest.is_file():
        entries.append(("manifest.json", _sha256_file(manifest)))
    for pattern in ("labels/*.json", "documents/*.pdf"):
        for path in sorted(root.glob(pattern)):
            if path.is_file():
                entries.append((path.relative_to(root).as_posix(), _sha256_file(path)))
    entries.sort(key=lambda item: item[0])
    digest = hashlib.sha256()
    for relative, file_hash in entries:
        digest.update(f"{relative}\0{file_hash}\n".encode("utf-8"))
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# deterministic synthetic generator (Component 1)
# ---------------------------------------------------------------------------

def _draw_text(canvas: Canvas, x: float, y: float, text: str) -> None:
    canvas.drawString(x, y, text)


def _draw_right_aligned(canvas: Canvas, text: str, y: float) -> None:
    width = stringWidth(text, FONT_NAME, FONT_SIZE)
    canvas.drawString(FOOTER_RIGHT - width, y, text)


def _jitter_offset(seed: str) -> tuple[float, float]:
    """Deterministic per-word (dx, dy) within (+-1.2, +-0.8) pt."""
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    dx = (digest[0] / 127.5 - 1.0) * JITTER_X
    dy = (digest[1] / 127.5 - 1.0) * JITTER_Y
    return dx, dy


def _draw_jittered_line(
    canvas: Canvas,
    spec_id: str,
    page_index: int,
    line_index: int,
    line: dict,
    y: float,
    columns: dict[str, float],
    column_order: tuple[str, ...],
) -> None:
    """Draw one body line word by word with per-word jitter and 6/12 pt gaps."""
    for column_index, column in enumerate(column_order):
        cell = line.get(column)
        if cell is None:
            continue
        gap = 12.0 if cell == "GROCERY STORE" else JITTER_GAP
        cursor = columns[column]
        for word_index, word in enumerate(cell.split(" ")):
            dx, dy = _jitter_offset(
                f"{spec_id}|{page_index}|{line_index}|{column_index}|{word_index}")
            _draw_text(canvas, cursor + dx, y + dy, word)
            cursor += stringWidth(word, FONT_NAME, FONT_SIZE) + gap


def _draw_document(spec: dict, pdf_path: Path) -> None:
    """Draw one synthetic document; deterministic bytes under reportlab 5.0.1."""
    canvas = Canvas(str(pdf_path), pagesize=(PAGE_WIDTH, PAGE_HEIGHT), invariant=1)
    canvas.setFont(FONT_NAME, FONT_SIZE)

    if spec["layout"] == "scanned":
        # A rectangle only: no text layer.  pdfplumber extracts no words.
        canvas.rect(CONTENT_LEFT, 400.0, 300.0, 200.0, stroke=1, fill=0)
        canvas.showPage()
        canvas.save()
        return

    layout = _LAYOUTS[spec["layout"]]
    columns = layout["columns"]
    column_order = layout["column_order"]
    pages = spec["pages"]
    footer = spec["footer"]
    jitter = bool(spec.get("jitter"))
    title_align = spec.get("title_align", "left")
    for page_index in range(pages):
        page_number = page_index + 1
        # reportlab resets the font state at each page start; set it per page.
        canvas.setFont(FONT_NAME, FONT_SIZE)
        y = TOP_BASELINE
        for title_line in spec["title"]:
            if title_align == "right":
                _draw_right_aligned(canvas, title_line, y)
            else:
                _draw_text(canvas, CONTENT_LEFT, y, title_line)
            y -= LEADING
        if spec["header"]:
            for key, text in spec["header"]:
                _draw_text(canvas, columns[key], y, text)
            y -= LEADING
        for line_index, line in enumerate(spec["body"][page_index]):
            if jitter:
                _draw_jittered_line(
                    canvas, spec["id"], page_index, line_index, line, y,
                    columns, column_order)
            else:
                for column in column_order:
                    cell = line.get(column)
                    if cell is not None:
                        _draw_text(canvas, columns[column], y, cell)
            y -= LEADING
        footer_y = BOTTOM_BASELINE + (len(footer) - 1) * LEADING
        for offset, template in enumerate(footer):
            text = template.format(page=page_number, pages=pages)
            _draw_right_aligned(canvas, text, footer_y - offset * LEADING)
        canvas.showPage()
    canvas.save()


def _write_json(path: Path, data: Any) -> None:
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


# Public aliases (Local AI Slice 3a): the challenge corpus is built through the
# same spec/render/write path; these names keep the private helpers reachable
# without renaming them (the 16-document generator still calls the originals).
make_spec = _spec
bank_truth = _bank_truth
credit_truth = _credit_truth
render_document = _draw_document
write_json = _write_json


def _labels_document(spec: dict) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "document_id": spec["id"],
        "rows": [
            {
                "index": index,
                "date": row["date"],
                "description": row["description"],
                "amount": f"{row['amount']:.2f}",
                "balance": (
                    None if row["balance"] is None else f"{row['balance']:.2f}"),
                "direction": row["direction"],
                "contra_account": row["contra_account"],
            }
            for index, row in enumerate(spec["rows"])
        ],
        "opening_balance": (
            None if spec["opening_balance"] is None
            else f"{spec['opening_balance']:.2f}"),
        "closing_balance": (
            None if spec["closing_balance"] is None
            else f"{spec['closing_balance']:.2f}"),
        "expected_candidates": spec["expected_candidates"],
        "oracle": spec["oracle"],
    }


def _manifest_document(spec: dict, pdf_hash: str) -> dict:
    return {
        "id": spec["id"],
        "file": f"documents/{spec['id']}.pdf",
        "labels": f"labels/{spec['id']}.json",
        "bank": spec["bank"],
        "statement_type": spec["statement_type"],
        "layout": spec["layout"],
        "locale": spec["locale"],
        "currency": spec["currency"],
        "pages": spec["pages"],
        "truth_rows": len(spec["rows"]),
        "expected_outcome": spec["expected_outcome"],
        "tags": list(spec["tags"]),
        "synthetic": True,
        "sha256": pdf_hash,
    }


def generate_corpus(root, specs, corpus_id) -> Corpus:
    """Write ``specs`` into ``root`` under ``corpus_id`` and return the corpus.

    The generalised generation loop behind :func:`generate_synthetic_corpus`
    (Local AI Slice 3a): writes ``manifest.json``, ``labels/<id>.json``
    (indent=2, sort_keys=True) and ``documents/<id>.pdf``; creates ``root`` if
    needed.  Two generations of the same specs produce identical bytes.  The
    corpus is never written into the repository by the harness
    (``statement_eval`` refuses in-repo fixtures); callers that write it
    themselves are responsible for keeping it out of the repo.
    """
    root = Path(root)
    (root / "documents").mkdir(parents=True, exist_ok=True)
    (root / "labels").mkdir(parents=True, exist_ok=True)
    manifest_documents: list[dict] = []
    for spec in specs:
        pdf_path = root / "documents" / f"{spec['id']}.pdf"
        _draw_document(spec, pdf_path)
        pdf_hash = _sha256_file(pdf_path)
        _write_json(root / "labels" / f"{spec['id']}.json", _labels_document(spec))
        manifest_documents.append(_manifest_document(spec, pdf_hash))
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "corpus_id": corpus_id,
        "documents": manifest_documents,
    }
    _write_json(root / "manifest.json", manifest)
    return load_corpus(root)


def generate_synthetic_corpus(root) -> Corpus:
    """Write the sixteen synthetic documents into ``root`` and return the corpus.

    Delegates to :func:`generate_corpus` with :data:`SYNTHETIC_SPECS` and
    :data:`SYNTHETIC_CORPUS_ID`; the output stays byte-identical (the pinned
    digest test in ``test/test_statement_corpus.py``).  The corpus is never
    written into the repository by the harness (``statement_eval`` refuses
    in-repo fixtures).
    """
    return generate_corpus(root, SYNTHETIC_SPECS, SYNTHETIC_CORPUS_ID)
