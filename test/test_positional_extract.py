"""Local AI Slice 2b-1: the positional extraction engine (Component 6).

Covers ``positional_extract.py``: line clustering (anchor tolerance, jittered
fixture), header/column detection with and without a template (longest-token-
first ``Post date`` vs ``date``; the CIBC title's "Credit" is not a column),
boilerplate and title-area recognition, wrapped descriptions across a page
break, the candidate count independent of date/amount parsing, ``parse_amount``
and ``parse_date``, the three sign rules (``balance_chain`` ok/mismatch/
unverified, ``cr_dr``, ``credit_card_charges`` with an
``UNSUPPORTED_CREDIT_ROW`` credit), ``statement_total`` matched/mismatch/
ambiguous, account-type/sign-rule/currency inference and abstention,
``read_text_sample``, the per-document rows/states for ``template`` and
``positional``, ``raw_rows_to_import_lines`` reuse and the row-source
contract, ``statement_currency`` on the EUR document, and the CAD-ledger EUR
check (all rows ``Cannot post`` with the currency-guard message; the EUR-based
run keeps them ``Ready`` with ``statement_currency="EUR"``).
"""
from __future__ import annotations

from decimal import Decimal as D

import pytest
from reportlab.pdfgen import canvas as _canvas

import positional_extract as pe
from import_rules import normalize_statement_date
from ledger import GeneralLedger
from parser_integration import UnsupportedStatementError
from positional_extract import (
    LAYOUT_INTERNAL_MESSAGE,
    LAYOUT_UNRESOLVED_MESSAGE,
    NO_TEXT_LAYER_MESSAGE,
    NO_TEMPLATE_INTERNAL_MESSAGE,
    AutoRowSource,
    PositionalRowSource,
    TemplateRowSource,
    cluster_lines,
    extract_statement,
    infer_account_type,
    infer_currency,
    infer_sign_rule,
    parse_amount,
    parse_date,
    read_text_sample,
)
from statement_corpus import generate_synthetic_corpus, load_corpus
from statement_templates import match_template
from worksheet import (
    READY,
    REJECTED,
    UNVERIFIED,
    default_selected_keys,
    postable_keys,
    prepare_worksheet,
    recompute_statement_total,
)

GUARD_EUR_CAD = (
    "This statement is in EUR, but the ledger's base currency is CAD. "
    "Posting would label the amounts with the wrong currency."
)
TOTAL_121 = (
    "Statement total does not match the rows read: printed 121.00, "
    "rows sum to 120.00."
)

#: The 14 expected-rows documents: template id that matches, and where each
#: doc's rows end up.  ``balance_chain`` docs are Ready; the mismatch doc's
#: rows are Cannot post; every other documented row is Unverified.
TEMPLATE_IDS = {
    "cibc_credit_clean": "cibc_credit_card",
    "cibc_credit_wrapped": "cibc_credit_card",
    "tangerine_bank_clean": "tangerine_bank",
    "tangerine_bank_wrapped": "tangerine_bank",
    "tangerine_credit_total": "tangerine_credit_card",
    "generic_bank_columns": "generic_bank_columns",
    "generic_bank_multipage": "generic_bank_columns",
    "generic_bank_large": "generic_bank_columns",
    "generic_bank_jitter": "generic_bank_columns",
    "european_comma_bank": "european_comma_bank",
    "cr_dr_bank": "cr_dr_bank",
    "generic_credit_card_columns": "generic_credit_card_columns",
    "generic_credit_card_mismatch": "generic_credit_card_columns",
    "generic_credit_card_cibc_payee": "generic_credit_card_columns",
}
BALANCE_CHAIN_DOCS = {
    "tangerine_bank_clean", "tangerine_bank_wrapped", "generic_bank_columns",
    "generic_bank_multipage", "generic_bank_large", "generic_bank_jitter",
    "european_comma_bank",
}
STATEMENT_TOTAL_DOCS = {
    "tangerine_credit_total": "120.00",
    "generic_credit_card_columns": "120.00",
    "generic_credit_card_cibc_payee": "120.00",
    "generic_credit_card_mismatch": "121.00",
}


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("positional_corpus")
    generate_synthetic_corpus(root)
    return load_corpus(root)


def _doc(corpus, doc_id):
    return next(doc for doc in corpus.documents if doc.id == doc_id)


def _pdf(corpus, doc_id):
    return str(corpus.root / _doc(corpus, doc_id).file)


def _ledger(tmp_path, name, currency="CAD"):
    gl = GeneralLedger(str(tmp_path / f"{name}.db"), "00" * 32)
    assert gl.set_base_currency(currency)[0]
    return gl


def _prepare(corpus, doc_id, source, tmp_path, currency=None):
    """Run one row source for one document through the real worksheet."""
    doc = _doc(corpus, doc_id)
    gl = _ledger(tmp_path, doc_id, currency or doc.currency)
    try:
        return prepare_worksheet(
            [_pdf(corpus, doc_id)], gl, row_source=source,
            bank=doc.bank, statement_type=doc.statement_type)
    finally:
        gl.close()


# ---------------------------------------------------------------------------
# custom PDF builder for hand-made layouts (unparseable dates, credit rows,
# ambiguous totals, inference conflicts)
# ---------------------------------------------------------------------------

_BANK_X = {"date": 54, "description": 190, "amount": 394, "balance": 452}
_CREDIT_X = {"date": 54, "description": 238, "amount": 400}


def _write_pdf(path, lines):
    """Draw ``lines`` (each a list of ``(x, text)`` cells) with Helvetica 9."""
    c = _canvas.Canvas(str(path), pagesize=(612, 792), invariant=1)
    c.setFont("Helvetica", 9)
    y = 792 - 40 - 9
    for cells in lines:
        for x, text in cells:
            c.drawString(x, y, text)
        y -= 12
    c.showPage()
    c.save()
    return str(path)


def _bank_lines(*, title="Bank Statement", header=True, rows=(),
                opening="1,000.00", closing=None, totals=(),
                after_header=(), footer="Page 1 of 1"):
    """A generic-bank-shaped page: Date / Description / Amount / Balance."""
    lines = [[(52, title)]]
    if header:
        lines.append([(54, "Date"), (190, "Description"), (394, "Amount"),
                      (452, "Balance")])
    if opening is not None:
        lines.append([(190, "Opening Balance"), (452, opening)])
    lines.extend(after_header)
    for row in rows:
        date, description, amount = row[0], row[1], row[2]
        balance = row[3] if len(row) > 3 else None
        cells = [(54, date), (190, description), (394, amount)]
        if balance is not None:
            cells.append((452, balance))
        lines.append(cells)
    for label, amount in totals:
        lines.append([(190, label), (394, amount)])
    if closing is not None:
        lines.append([(190, "Closing Balance"), (452, closing)])
    if footer:
        lines.append([(530, footer)])
    return lines


def _credit_lines(*, title="Credit Card Statement", rows=(), totals=(),
                  footer="Page 1 of 1"):
    """A generic credit-card-shaped page: Date / Description / Amount."""
    lines = [[(52, title)], [(54, "Date"), (238, "Description"), (400, "Amount")]]
    for row in rows:
        lines.append([(54, row[0]), (238, row[1]), (400, row[2])])
    for label, amount in totals:
        lines.append([(238, label), (400, amount)])
    if footer:
        lines.append([(530, footer)])
    return lines


# ===========================================================================
# line clustering and the text sample
# ===========================================================================

def test_cluster_lines_joins_within_two_points_of_the_anchor():
    words = [
        {"text": "B", "x0": 30.0, "x1": 36.0, "top": 100.5},
        {"text": "A", "x0": 10.0, "x1": 16.0, "top": 100.0},
        {"text": "C", "x0": 50.0, "x1": 56.0, "top": 101.9},
        {"text": "D", "x0": 10.0, "x1": 16.0, "top": 102.1},  # 2.1 from anchor
        {"text": "E", "x0": 30.0, "x1": 36.0, "top": 103.5},  # joins D's line
    ]
    lines = cluster_lines(words)
    assert [line["text"] for line in lines] == ["A B C", "D E"]
    # Within a line, words are sorted by x0; the anchor is the first word's top.
    assert [word["text"] for word in lines[0]["words"]] == ["A", "B", "C"]
    assert lines[0]["anchor"] == 100.0
    assert lines[1]["anchor"] == 102.1


def test_cluster_lines_uses_the_first_word_as_anchor_not_the_previous_word():
    # 100.0 -> 101.8 (<= 2.0) -> 103.9: 3.9 from the anchor, so a new line even
    # though it is 2.1 from the previous word.
    words = [
        {"text": "A", "x0": 10.0, "x1": 16.0, "top": 100.0},
        {"text": "B", "x0": 26.0, "x1": 32.0, "top": 101.8},
        {"text": "C", "x0": 42.0, "x1": 48.0, "top": 103.9},
    ]
    lines = cluster_lines(words)
    assert [line["text"] for line in lines] == ["A B", "C"]


def test_cluster_lines_ignores_empty_words_and_empty_input():
    assert cluster_lines([]) == []
    words = [
        {"text": "  ", "x0": 1.0, "x1": 2.0, "top": 10.0},
        {"text": "A", "x0": 10.0, "x1": 16.0, "top": 20.0},
    ]
    assert [line["text"] for line in cluster_lines(words)] == ["A"]


def test_read_text_sample_is_all_pages_lines_joined_by_newlines(corpus):
    sample = read_text_sample(_pdf(corpus, "generic_bank_columns"))
    assert sample.splitlines()[0] == "Bank Statement"
    assert "Date Description Amount Balance" in sample.splitlines()
    assert "2025-11-05 COFFEE SHOP 20.00 980.00" in sample.splitlines()
    assert "Page 1 of 1" in sample.splitlines()

    multipage = read_text_sample(_pdf(corpus, "generic_bank_multipage"))
    assert multipage.count("Bank Statement") == 3
    assert multipage.count("Date Description Amount Balance") == 3
    assert "2025-11-12 AMAZON MARKETPLACE 45.00 910.00" in multipage.splitlines()
    assert "ORDER 5678" in multipage.splitlines()

    # The scanned document has no words on any page: the sample is empty.
    assert read_text_sample(_pdf(corpus, "scanned_empty")) == ""
    assert read_text_sample(_pdf(corpus, "headerless_ambiguous")) != ""


def test_read_text_sample_empty_iff_no_words(tmp_path):
    no_text = tmp_path / "blank.pdf"
    _write_pdf(no_text, [])
    assert read_text_sample(no_text) == ""
    one_word = tmp_path / "one.pdf"
    _write_pdf(one_word, [[(52, "Statement")]])
    assert read_text_sample(one_word) == "Statement"
    # A page with words after an empty page is still non-empty.
    c = _canvas.Canvas(str(tmp_path / "two_pages.pdf"), pagesize=(612, 792),
                       invariant=1)
    c.setFont("Helvetica", 9)
    c.showPage()
    c.drawString(52, 740, "Hello")
    c.showPage()
    c.save()
    assert read_text_sample(tmp_path / "two_pages.pdf") == "Hello"


# ===========================================================================
# parse_amount
# ===========================================================================

@pytest.mark.parametrize(
    "text, style, expected",
    [
        ("20.00", None, D("20.00")),
        ("$20.00", None, D("20.00")),
        ("$ 20.00", None, D("20.00")),
        # 'USD' is not a currency symbol; only the configured symbols and the
        # currency codes in a header/title are recognised.
        ("USD 20.00", None, None),
        ("€20,00", None, D("20.00")),
        ("£20.00", None, D("20.00")),
        ("1,234.56", None, D("1234.56")),
        ("1.234,56", None, D("1234.56")),
        ("1,000", None, D("1000.00")),
        ("1.000", None, D("1000.00")),
        ("1,234,567.89", None, D("1234567.89")),
        ("1.234.567,89", None, D("1234567.89")),
        ("(20.00)", None, D("-20.00")),
        ("($20.00)", None, D("-20.00")),
        ("-20.00", None, D("-20.00")),
        ("- 20.00", None, D("-20.00")),
        ("+20.00", None, D("20.00")),
        ("20.00 DR", None, D("-20.00")),
        ("45.00 CR", None, D("45.00")),
        ("DR 20.00", None, D("-20.00")),
        ("CR 45.00", None, D("45.00")),
        ("$20.00 DR", None, D("-20.00")),
        ("20.00DR", None, D("-20.00")),
        ("0.00", None, D("0.00")),
        ("12.5", None, D("12.50")),
        # Explicit styles.
        ("20.00", {"decimal": ".", "thousands": ",",
                   "parentheses_negative": True, "currency_symbols": ["$"]},
         D("20.00")),
        ("1,000.00", {"decimal": ".", "thousands": ",",
                      "parentheses_negative": True, "currency_symbols": ["$"]},
         D("1000.00")),
        ("20,00", {"decimal": ",", "thousands": ".",
                   "parentheses_negative": True, "currency_symbols": ["€"]},
         D("20.00")),
        ("1.000,00", {"decimal": ",", "thousands": ".",
                      "parentheses_negative": True, "currency_symbols": ["€"]},
         D("1000.00")),
        ("€1.000,00", {"decimal": ",", "thousands": ".",
                       "parentheses_negative": True, "currency_symbols": ["€"]},
         D("1000.00")),
        # Unparseable.
        ("", None, None),
        ("   ", None, None),
        ("not-a-number", None, None),
        ("$", None, None),
        ("20.00.00x", None, None),
        ("20.00 XX", None, None),
        ("DR", None, None),
        ("-", None, None),
        (None, None, None),
    ],
)
def test_parse_amount(text, style, expected):
    assert parse_amount(text, style) == expected


def test_parse_amount_auto_rightmost_separator_decides():
    # 1,234.56 -> dot decimal; 1.234,56 -> comma decimal.
    assert parse_amount("1,234.56") == D("1234.56")
    assert parse_amount("1.234,56") == D("1234.56")
    # A lone separator followed by 1-2 digits is the decimal.
    assert parse_amount("12,5") == D("12.50")
    assert parse_amount("12.5") == D("12.50")
    # A lone separator followed by three digits is thousands.
    assert parse_amount("1,234") == D("1234.00")


# ===========================================================================
# parse_date
# ===========================================================================

@pytest.mark.parametrize(
    "text, formats, expected",
    [
        ("2025-11-05", None, "2025-11-05"),
        ("05 Nov 2025", None, "2025-11-05"),
        ("Nov 05 2025", None, "2025-11-05"),
        ("5 Nov 25", None, "2025-11-05"),
        ("05-Nov-2025", None, "2025-11-05"),
        ("05.11.2025", None, "2025-11-05"),
        ("05/11/2025", None, "2025-11-05"),
        # "%d/%m/%Y" is tried before "%m/%d/%Y" in the default order.
        ("11/05/2025", None, "2025-05-11"),
        ("11/05/2025", ["%m/%d/%Y"], "2025-11-05"),
        # Year-less: emitted as the raw matched text.
        ("Nov 05", None, "Nov 05"),
        ("Nov 05", ["%b %d"], "Nov 05"),
        ("Nov 5", ["%b %d"], "Nov 5"),
        # Template formats are tried in order.
        ("05-Nov-2025", ["%d-%b-%Y"], "2025-11-05"),
        ("Nov 05", ["%b %d"], "Nov 05"),
        ("2025-11-05", ["%Y-%m-%d"], "2025-11-05"),
        # Unparseable.
        ("2025-13-45", None, None),
        ("not a date", None, None),
        ("Nov 05", ["%Y-%m-%d"], None),
        ("05/11/2025", ["%Y-%m-%d"], None),
        ("", None, None),
        (None, None, None),
    ],
)
def test_parse_date(text, formats, expected):
    assert parse_date(text, formats) == expected


def test_parse_date_cibc_yearless_is_raw_and_ciBC_format_is_ordered():
    # The CIBC template's only format is "%b %d": Nov 05 is emitted raw so
    # normalize_statement_date assigns the year exactly as the parser does.
    assert parse_date("Nov 05", ["%b %d"]) == "Nov 05"
    # A token with a year comes back ISO even under a "%b %d %Y" format.
    assert parse_date("Nov 05 2025", ["%b %d %Y"]) == "2025-11-05"


# ===========================================================================
# inference and abstention
# ===========================================================================

def test_infer_currency_markers_and_default():
    assert infer_currency("Bank Statement Date Description Amount (EUR) Balance (EUR)") == "EUR"
    assert infer_currency("CIBC Credit Card Statement Amount($)") == "CAD"
    assert infer_currency("US$ Account Statement") == "USD"
    assert infer_currency("C$ Account Statement") == "CAD"
    assert infer_currency("Statement in £") == "GBP"
    assert infer_currency("Bank Statement Date Description Amount Balance") == "CAD"
    # An explicit code wins over an unmarked title.
    assert infer_currency("USD Statement Amount Balance") == "USD"
    assert infer_currency("GBP Statement") == "GBP"


@pytest.mark.parametrize(
    "text",
    [
        "USD Statement Amount ($) Balance",
        "Bank Statement USD Amount (EUR) Balance",
        "C$ / US$ Account",
        "Amount (EUR) Balance (£)",
    ],
)
def test_infer_currency_conflicting_markers_abstains(text):
    with pytest.raises(UnsupportedStatementError) as caught:
        infer_currency(text)
    assert caught.value.code == "LAYOUT_UNRESOLVED"
    assert str(caught.value) == LAYOUT_INTERNAL_MESSAGE


def test_infer_account_type_rules_and_explicit_override():
    assert infer_account_type(
        "auto", "Bank Statement", {"date", "description", "amount", "balance"},
    ) == ("BANK", "bank")
    assert infer_account_type(
        "auto", "Credit Card Statement", {"date", "description", "amount"},
    ) == ("CREDIT_CARD", "credit_card")
    # A "bank"/"chequing"/"savings" title without a balance column is still
    # a bank layout.
    assert infer_account_type(
        "auto", "Chequing Account Statement", {"date", "description", "amount"},
    ) == ("BANK", "bank")
    assert infer_account_type(
        "auto", "Savings Statement", {"date", "description", "amount"},
    ) == ("BANK", "bank")
    # The explicit statement_type argument wins over the title/header.
    assert infer_account_type(
        "credit_card", "Bank Statement",
        {"date", "description", "amount", "balance"},
    ) == ("CREDIT_CARD", "credit_card")
    assert infer_account_type(
        "bank", "Credit Card Statement", {"date", "description", "amount"},
    ) == ("BANK", "bank")
    # "Credit" alone is not "credit card".
    with pytest.raises(UnsupportedStatementError) as caught:
        infer_account_type("auto", "Statement", {"date", "description", "amount"})
    assert caught.value.code == "LAYOUT_UNRESOLVED"


def test_infer_sign_rule_three_rules_only():
    assert infer_sign_rule(
        "BANK", {"date", "description", "amount", "balance"}, ["20.00"],
    ) == "balance_chain"
    assert infer_sign_rule(
        "BANK", {"date", "description", "amount"}, ["20.00 DR", "45.00 CR"],
    ) == "cr_dr"
    assert infer_sign_rule(
        "CREDIT_CARD", {"date", "description", "amount"}, ["20.00"],
    ) == "credit_card_charges"
    # CR/DR markers are checked before the CREDIT_CARD fallback.
    assert infer_sign_rule(
        "CREDIT_CARD", {"date", "description", "amount"}, ["20.00 CR"],
    ) == "cr_dr"
    # A bank layout with neither a balance column nor CR/DR has no safe sign.
    with pytest.raises(UnsupportedStatementError) as caught:
        infer_sign_rule("BANK", {"date", "description", "amount"}, ["20.00"])
    assert caught.value.code == "LAYOUT_UNRESOLVED"
    assert str(caught.value) == LAYOUT_INTERNAL_MESSAGE
    # There is no debit_credit or default_outflow rule.
    assert infer_sign_rule(
        "CREDIT_CARD", {"date", "description", "amount"}, ["20.00"],
    ) != "debit_credit"


# ===========================================================================
# per-document extraction: template and positional
# ===========================================================================

@pytest.mark.parametrize("producer", ["template", "positional"])
@pytest.mark.parametrize("doc_id", list(TEMPLATE_IDS))
def test_per_document_rows_states_and_record(corpus, tmp_path, producer, doc_id):
    doc = _doc(corpus, doc_id)
    expected_rows = len(doc.labels.rows)
    source = TemplateRowSource() if producer == "template" else PositionalRowSource()
    data = _prepare(corpus, doc_id, source, tmp_path)
    record = data.files[0]
    rows = data.rows

    assert record.failure_code is None
    assert record.error is None
    assert record.rows_parsed == expected_rows
    assert record.rows_on_document == expected_rows
    assert record.shortfall == 0
    assert record.lines_skipped == 0
    assert len(rows) == expected_rows
    assert data.skipped_lines == []
    assert data.balance_mismatches == []
    assert record.producer == (
        f"template:{TEMPLATE_IDS[doc_id]}" if producer == "template"
        else "positional")
    assert record.failure_code is None

    state_counts = {
        READY: sum(1 for row in rows if row.state == READY),
        UNVERIFIED: sum(1 for row in rows if row.state == UNVERIFIED),
        REJECTED: sum(1 for row in rows if row.state == REJECTED),
    }
    if doc_id == "generic_credit_card_mismatch":
        assert state_counts == {READY: 0, UNVERIFIED: 0, REJECTED: expected_rows}
        for row in rows:
            assert row.reasons == (TOTAL_121,)
            assert row.total_rejected is True
            assert row.tx["statement_currency"] == "CAD"
    elif doc_id in BALANCE_CHAIN_DOCS:
        assert state_counts == {READY: expected_rows, UNVERIFIED: 0, REJECTED: 0}
        for row in rows:
            assert row.tx["balance_check"] == "ok"
            assert row.reasons == ()
            assert row.total_rejected is False
    else:
        assert state_counts == {READY: 0, UNVERIFIED: expected_rows, REJECTED: 0}
        for row in rows:
            assert row.reasons == ()
            assert row.total_rejected is False

    # Oracle / total fields.
    if doc_id in BALANCE_CHAIN_DOCS:
        assert record.oracle == "balance_chain"
        assert record.declared_total is None
        assert record.rows_total is None
        assert record.statement_total_ok is None
    elif doc_id in STATEMENT_TOTAL_DOCS:
        expected_total = D(STATEMENT_TOTAL_DOCS[doc_id])
        assert record.oracle == "statement_total"
        assert record.declared_total == expected_total
        matched = doc_id != "generic_credit_card_mismatch"
        rows_sum = sum(row.tx["amount"] for row in rows)
        assert rows_sum == D("120.00")  # 20.00 + 30.00 + 70.00
        assert record.rows_total == rows_sum
        assert record.statement_total_ok is matched
        if matched:
            assert rows_sum == expected_total
    else:
        assert record.oracle == "none"
        assert record.declared_total is None
        assert record.rows_total is None
        assert record.statement_total_ok is None

    # Currency is carried on every raw row; only the EUR document differs.
    expected_currency = "EUR" if doc_id == "european_comma_bank" else "CAD"
    assert all(row.tx["statement_currency"] == expected_currency for row in rows)


@pytest.mark.parametrize("doc_id", list(TEMPLATE_IDS))
def test_template_and_positional_extract_the_same_rows(corpus, tmp_path, doc_id):
    doc = _doc(corpus, doc_id)
    template_data = _prepare(corpus, doc_id, TemplateRowSource(), tmp_path)
    positional_data = _prepare(corpus, doc_id, PositionalRowSource(), tmp_path)

    def view(data):
        return [
            (
                row.tx["date"], row.tx["description"], row.tx["amount"],
                row.tx["direction"], row.tx["contra_account"],
                row.tx["statement_currency"], row.state,
            )
            for row in data.rows
        ]

    assert view(template_data) == view(positional_data)
    assert len(template_data.rows) == len(doc.labels.rows)
    # Descriptions and amounts match the labels; the date matches too, with
    # the CIBC year-less "Nov 05" compared by month and day as MM-DD (the
    # labels of the year-less document carry "11-05").
    for row, label in zip(template_data.rows, doc.labels.rows):
        assert row.tx["description"] == label.description
        assert row.tx["amount"] == label.amount
        extracted = normalize_statement_date(row.tx["date"])
        assert extracted is not None
        if len(label.date) == 5:
            assert extracted[5:] == label.date
        else:
            assert extracted == label.date


def test_expected_rows_and_states_match_the_corpus_labels(corpus, tmp_path):
    """Spot-check the concrete values the harness asserts in aggregate."""
    clean_cibc = _prepare(corpus, "cibc_credit_clean", PositionalRowSource(), tmp_path)
    assert [
        (row.tx["date"], row.tx["description"], row.tx["amount"],
         row.tx["direction"], row.tx["contra_account"])
        for row in clean_cibc.rows
    ] == [
        ("Nov 05", "COFFEE", D("20.00"), "outflow", "Credit Card"),
        ("Nov 08", "GROCERY", D("45.00"), "outflow", "Credit Card"),
        ("Nov 12", "TRANSIT", D("30.00"), "outflow", "Credit Card"),
    ]
    assert all(row.state == UNVERIFIED for row in clean_cibc.rows)

    clean_bank = _prepare(corpus, "tangerine_bank_clean", PositionalRowSource(), tmp_path)
    assert [
        (row.tx["date"], row.tx["description"], row.tx["amount"],
         row.tx["direction"], row.tx["contra_account"])
        for row in clean_bank.rows
    ] == [
        ("2025-11-05", "COFFEE SHOP", D("-20.00"), "outflow", "Checking Account"),
        ("2025-11-10", "BILL PAYMENT", D("-45.00"), "outflow", "Checking Account"),
        ("2025-11-25", "PAYROLL DEPOSIT", D("30.00"), "inflow", "Checking Account"),
    ]
    assert all(row.state == READY for row in clean_bank.rows)

    cr_dr = _prepare(corpus, "cr_dr_bank", PositionalRowSource(), tmp_path)
    assert [
        (row.tx["date"], row.tx["description"], row.tx["amount"],
         row.tx["direction"], row.tx["contra_account"])
        for row in cr_dr.rows
    ] == [
        ("2025-11-05", "COFFEE SHOP", D("-20.00"), "outflow", "Checking Account"),
        ("2025-11-08", "REFUND", D("45.00"), "inflow", "Checking Account"),
        ("2025-11-12", "TRANSIT PASS", D("-15.00"), "outflow", "Checking Account"),
    ]
    assert all(row.state == UNVERIFIED for row in cr_dr.rows)

    euro = _prepare(corpus, "european_comma_bank", PositionalRowSource(), tmp_path)
    assert [row.tx["amount"] for row in euro.rows] == [
        D("-20.00"), D("-45.00"), D("30.00"), D("-15.00")]
    assert [row.tx["statement_currency"] for row in euro.rows] == ["EUR"] * 4
    assert all(row.state == READY for row in euro.rows)


@pytest.mark.parametrize("producer", ["template", "positional"])
@pytest.mark.parametrize("doc_id", ["headerless_ambiguous", "scanned_empty"])
def test_abstaining_documents_carry_the_structured_failure_code(
        corpus, tmp_path, producer, doc_id):
    source = TemplateRowSource() if producer == "template" else PositionalRowSource()
    data = _prepare(corpus, doc_id, source, tmp_path)
    record = data.files[0]
    assert data.rows == []
    assert record.rows_parsed == 0
    if doc_id == "headerless_ambiguous":
        assert record.failure_code == "LAYOUT_UNRESOLVED"
        assert record.error == (
            NO_TEMPLATE_INTERNAL_MESSAGE if producer == "template"
            else LAYOUT_INTERNAL_MESSAGE)
    else:
        assert record.failure_code == "NO_TEXT_LAYER"
        assert record.error == NO_TEXT_LAYER_MESSAGE


@pytest.mark.parametrize("producer", ["template", "positional"])
def test_cibc_wrapped_continuation_is_joined_and_not_a_candidate(
        corpus, tmp_path, producer):
    source = TemplateRowSource() if producer == "template" else PositionalRowSource()
    data = _prepare(corpus, "cibc_credit_wrapped", source, tmp_path)
    record = data.files[0]
    assert record.rows_on_document == 3  # 3 rows, not 4 candidates
    assert record.shortfall == 0
    assert [row.tx["description"] for row in data.rows] == [
        "COFFEE", "AMAZON ORDER 5678", "TRANSIT"]
    assert [row.tx["amount"] for row in data.rows] == [
        D("20.00"), D("45.00"), D("30.00")]
    assert all(row.state == UNVERIFIED for row in data.rows)


@pytest.mark.parametrize("producer", ["template", "positional"])
def test_tangerine_bank_wrapped_continuation_is_joined_and_balance_chain_ok(
        corpus, tmp_path, producer):
    source = TemplateRowSource() if producer == "template" else PositionalRowSource()
    data = _prepare(corpus, "tangerine_bank_wrapped", source, tmp_path)
    record = data.files[0]
    assert record.oracle == "balance_chain"
    assert record.rows_on_document == 3
    assert [row.tx["description"] for row in data.rows] == [
        "COFFEE SHOP", "AMAZON MARKETPLACE ORDER 5678", "PAYROLL DEPOSIT"]
    assert all(row.state == READY for row in data.rows)
    assert [row.tx["statement_balance"] for row in data.rows] == [
        D("980.00"), D("935.00"), D("965.00")]


# ===========================================================================
# header detection, columns and boilerplate
# ===========================================================================

def test_trans_date_is_used_not_the_post_date(corpus, tmp_path):
    data = _prepare(corpus, "tangerine_credit_total", PositionalRowSource(), tmp_path)
    # 05-Nov-2025 is the trans date; the post date (06-Nov-2025) sits in its
    # own column and is not the row's date.
    assert [row.tx["date"] for row in data.rows] == [
        "2025-11-05", "2025-11-08", "2025-11-12"]
    assert data.files[0].oracle == "statement_total"
    assert data.files[0].declared_total == D("120.00")


def test_ciBC_title_credit_word_does_not_create_a_column(corpus, tmp_path):
    # The positional engine detects the CIBC columns from the shared header
    # line (Trans date / Post date / Description / Category / Amount); "Credit"
    # and "Card" in the title bind nothing.  The result is a credit-card sign
    # rule: positive charges post as outflows to Credit Card.
    gl = _ledger(tmp_path, "cibc_title", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "cibc_credit_clean"), gl, template=None,
            statement_type="credit_card", bank="cibc")
    finally:
        gl.close()
    assert diagnostics["producer"] == "positional"
    assert diagnostics["statement_type"] == "credit_card"
    assert diagnostics["oracle"] == "none"
    assert diagnostics["rows_on_document"] == 3
    assert [row["amount"] for row in rows] == [D("20.00"), D("45.00"), D("30.00")]
    assert [row["direction"] for row in rows] == ["outflow"] * 3
    assert [row["contra_account"] for row in rows] == ["Credit Card"] * 3
    assert [row["description"] for row in rows] == ["COFFEE", "GROCERY", "TRANSIT"]


def test_boilerplate_title_header_footer_and_balances_are_recognised(corpus, tmp_path):
    gl = _ledger(tmp_path, "boilerplate", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "tangerine_bank_clean"), gl, template=None,
            statement_type="bank", bank="tangerine")
    finally:
        gl.close()
    # Title, header, opening, closing, and the page footer all disappear: no
    # row is created for them and no skipped line is reported.
    assert len(rows) == 3
    assert diagnostics["rows_on_document"] == 3
    assert diagnostics["skipped_lines"] == []
    assert diagnostics["opening_balance"] == D("1000.00")
    assert diagnostics["closing_balance"] == D("965.00")
    assert diagnostics["oracle"] == "balance_chain"
    # The closing balance did not append itself to the last row's description.
    assert [row["description"] for row in rows] == [
        "COFFEE SHOP", "BILL PAYMENT", "PAYROLL DEPOSIT"]


def test_multipage_repeated_title_and_header_and_page_turn_continuation(
        corpus, tmp_path):
    gl = _ledger(tmp_path, "multipage", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "generic_bank_multipage"), gl, template=None,
            statement_type="bank")
    finally:
        gl.close()
    assert len(rows) == 8
    assert diagnostics["rows_on_document"] == 8
    assert diagnostics["skipped_lines"] == []
    # The continuation at the top of page 2 (after the repeated title and
    # header) attaches to the last row of page 1.
    assert rows[2]["description"] == "AMAZON MARKETPLACE ORDER 5678"
    assert rows[2]["date"] == "2025-11-12"
    assert rows[2]["amount"] == D("-45.00")
    assert rows[2]["statement_balance"] == D("910.00")
    assert [row["date"] for row in rows] == [
        "2025-11-05", "2025-11-07", "2025-11-12", "2025-11-14",
        "2025-11-18", "2025-11-22", "2025-11-26", "2025-11-28"]


def test_jittered_and_word_split_fixture_clusters_into_four_rows(corpus, tmp_path):
    data = _prepare(corpus, "generic_bank_jitter", PositionalRowSource(), tmp_path)
    record = data.files[0]
    assert record.rows_on_document == 4
    assert record.shortfall == 0
    assert [row.tx["description"] for row in data.rows] == [
        "COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT", "TRANSIT PASS"]
    assert [row.tx["amount"] for row in data.rows] == [
        D("-20.00"), D("-45.00"), D("30.00"), D("-15.00")]
    assert all(row.state == READY for row in data.rows)


def test_large_ten_page_document_parses_350_rows(corpus, tmp_path):
    data = _prepare(corpus, "generic_bank_large", PositionalRowSource(), tmp_path)
    record = data.files[0]
    assert record.rows_parsed == 350
    assert record.rows_on_document == 350
    assert record.shortfall == 0
    assert sum(1 for row in data.rows if row.state == READY) == 350
    assert data.rows[0].tx["description"] == "ITEM 001"
    assert data.rows[0].tx["amount"] == D("-1.00")
    assert data.rows[1].tx["amount"] == D("2.00")
    assert data.rows[-1].tx["description"] == "ITEM 350"
    assert data.rows[-1].tx["statement_balance"] == D("1175.00")


# ===========================================================================
# candidate count independent of date/amount parsing
# ===========================================================================

def test_unparseable_date_row_is_a_candidate_and_a_shortfall(tmp_path):
    # The unreadable row's balance does not change the trial balance (it is
    # skipped, not a row): the chain from 980.00 to 965.00 still balances the
    # 15.00 row, so both parsed rows are Ready.
    path = _write_pdf(tmp_path / "bad_date.pdf", _bank_lines(
        rows=[
            ("2025-11-05", "COFFEE SHOP", "20.00", "980.00"),
            ("2025-13-45", "BAD DATE ROW", "10.00", "980.00"),
            ("2025-11-07", "TRANSIT PASS", "15.00", "965.00"),
        ],
        opening="1,000.00", closing="965.00",
    ))
    gl = _ledger(tmp_path, "bad_date", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="bank")
    finally:
        gl.close()
    # The date-shaped row is still counted as a candidate even though it did
    # not parse; rows_on_document 3 vs 2 parsed rows is the shortfall.
    assert diagnostics["rows_on_document"] == 3
    assert len(rows) == 2
    assert [row["description"] for row in rows] == ["COFFEE SHOP", "TRANSIT PASS"]
    skipped = diagnostics["skipped_lines"]
    assert len(skipped) == 1
    assert skipped[0]["code"] == "DATE_UNPARSEABLE"
    assert skipped[0]["line"] == "2025-13-45 BAD DATE ROW 10.00 980.00"

    # Through the worksheet the shortfall is reported and gates posting.
    gl = _ledger(tmp_path, "bad_date_prepare", "CAD")
    try:
        data = prepare_worksheet(
            [path], gl, row_source=PositionalRowSource(),
            bank=None, statement_type="bank")
    finally:
        gl.close()
    record = data.files[0]
    assert record.rows_on_document == 3
    assert record.rows_parsed == 2
    assert record.shortfall == 1
    assert record.oracle == "balance_chain"
    assert [row.state for row in data.rows] == [READY, READY]


def test_candidate_predicate_b_two_money_tokens_without_a_date(tmp_path):
    # A non-boilerplate line with no date-shaped token but two money-shaped
    # tokens is counted as a candidate (independent of date parsing); with no
    # pending row it is a skipped wrapped line, so the census shows a
    # shortfall.
    path = _write_pdf(tmp_path / "money_only.pdf", _bank_lines(
        rows=[
            ("2025-11-05", "COFFEE SHOP", "20.00", "980.00"),
            ("2025-11-07", "TRANSIT PASS", "15.00", "965.00"),
        ],
        opening="1,000.00", closing="965.00",
        after_header=[
            [(190, "MISC LINE"), (394, "20.00"), (452, "980.00")],
        ],
    ))
    gl = _ledger(tmp_path, "money_only", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="bank")
    finally:
        gl.close()
    assert diagnostics["rows_on_document"] == 3
    assert len(rows) == 2
    assert [entry["code"] for entry in diagnostics["skipped_lines"]] == [
        "WRAPPED_LINE"]
    # Not a row and not a balance line.
    assert diagnostics["opening_balance"] == D("1000.00")


def test_candidate_predicate_continuation_without_amounts_is_not_a_candidate(
        tmp_path):
    lines = _bank_lines(
        rows=[("2025-11-05", "COFFEE SHOP", "20.00", "980.00"),
              ("2025-11-07", "AMAZON MARKETPLACE", "15.00", "965.00")],
        opening="1,000.00", closing="965.00",
    )
    # Insert "ORDER 5678" (description column only) after the second row:
    # title(0), header(1), opening(2), row1(3), row2(4), closing(5), footer(6).
    lines = lines[:5] + [[(190, "ORDER 5678")]] + lines[5:]
    path = _write_pdf(tmp_path / "continuation.pdf", lines)
    gl = _ledger(tmp_path, "continuation", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="bank")
    finally:
        gl.close()
    # The continuation has neither a date-shaped date cell nor two money
    # tokens: it is not a candidate, and it joins the pending row.
    assert diagnostics["rows_on_document"] == 2
    assert len(rows) == 2
    assert rows[1]["description"] == "AMAZON MARKETPLACE ORDER 5678"
    assert diagnostics["skipped_lines"] == []


# ===========================================================================
# sign rules
# ===========================================================================

def test_balance_chain_ok_signs_from_the_delta_and_oracle_balance_chain(
        corpus, tmp_path):
    gl = _ledger(tmp_path, "chain_ok", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "generic_bank_columns"), gl, template=None,
            statement_type="bank")
    finally:
        gl.close()
    assert diagnostics["oracle"] == "balance_chain"
    assert diagnostics["opening_balance"] == D("1000.00")
    assert diagnostics["closing_balance"] == D("950.00")
    assert diagnostics["balance_mismatches"] == []
    assert [row["amount"] for row in rows] == [
        D("-20.00"), D("-45.00"), D("30.00"), D("-15.00")]
    assert [row["balance_check"] for row in rows] == ["ok"] * 4


def test_balance_chain_mismatch_keeps_printed_amount_and_reports_a_detail(tmp_path):
    path = _write_pdf(tmp_path / "chain_mismatch.pdf", _bank_lines(
        rows=[
            ("2025-11-05", "COFFEE SHOP", "20.00", "980.00"),
            ("2025-11-08", "GROCERY STORE", "45.00", "900.00"),  # moved 80
            ("2025-11-12", "PAYROLL DEPOSIT", "30.00", "930.00"),
        ],
        opening="1,000.00", closing="930.00",
    ))
    gl = _ledger(tmp_path, "chain_mismatch", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="bank")
    finally:
        gl.close()
    assert [row["balance_check"] for row in rows] == ["ok", "mismatch", "ok"]
    # A mismatch keeps the originally parsed amount, never the delta.
    assert rows[1]["amount"] == D("45.00")
    assert rows[1]["balance_check_detail"] == (
        "statement balance moved by -80.00 but the parsed amount was 45.00")
    assert diagnostics["balance_mismatches"] == [{
        "date": "2025-11-08",
        "description": "GROCERY STORE",
        "detail": "statement balance moved by -80.00 but the parsed amount was 45.00",
    }]
    assert diagnostics["oracle"] == "balance_chain"

    # Through the worksheet the mismatch row is Needs a check (not Ready).
    gl = _ledger(tmp_path, "chain_mismatch_prepare", "CAD")
    try:
        data = prepare_worksheet(
            [path], gl, row_source=PositionalRowSource(),
            bank=None, statement_type="bank")
    finally:
        gl.close()
    assert [row.state for row in data.rows] == [READY, "Needs a check", READY]
    assert data.balance_mismatches == [{
        "file": "chain_mismatch.pdf",
        "date": "2025-11-08",
        "description": "GROCERY STORE",
        "detail": "statement balance moved by -80.00 but the parsed amount was 45.00",
    }]


def test_balance_chain_without_an_opening_balance_is_unverified_and_oracle_none(
        tmp_path):
    path = _write_pdf(tmp_path / "no_opening.pdf", _bank_lines(
        rows=[
            ("2025-11-05", "COFFEE SHOP", "20.00", "980.00"),
            ("2025-11-08", "GROCERY STORE", "45.00", "935.00"),
        ],
        opening=None, closing=None,
    ))
    gl = _ledger(tmp_path, "no_opening", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="bank")
    finally:
        gl.close()
    assert diagnostics["opening_balance"] is None
    assert diagnostics["oracle"] == "none"
    assert [row["balance_check"] for row in rows] == ["unverified", "unverified"]
    # No opening seed: the printed amounts are kept as printed (positive);
    # the balance trail is not chained.
    assert [row["amount"] for row in rows] == [D("20.00"), D("45.00")]
    assert diagnostics["balance_mismatches"] == []


def test_cr_dr_rule_cr_positive_dr_negative(corpus, tmp_path):
    gl = _ledger(tmp_path, "cr_dr", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "cr_dr_bank"), gl, template=None,
            statement_type="bank")
    finally:
        gl.close()
    assert diagnostics["oracle"] == "none"
    assert diagnostics["opening_balance"] is None
    assert [row["amount"] for row in rows] == [D("-20.00"), D("45.00"), D("-15.00")]
    assert [row["direction"] for row in rows] == ["outflow", "inflow", "outflow"]
    assert [row["contra_account"] for row in rows] == ["Checking Account"] * 3
    assert [row["balance_check"] for row in rows] == ["unverified"] * 3
    assert diagnostics["balance_mismatches"] == []
    assert diagnostics["declared_total"] is None


def test_credit_card_charges_rule_positive_charge_is_an_outflow(corpus, tmp_path):
    gl = _ledger(tmp_path, "credit_charges", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "generic_credit_card_columns"), gl, template=None,
            statement_type="credit_card")
    finally:
        gl.close()
    assert diagnostics["oracle"] == "statement_total"
    assert diagnostics["declared_total"] == D("120.00")
    assert [row["amount"] for row in rows] == [D("20.00"), D("30.00"), D("70.00")]
    assert [row["direction"] for row in rows] == ["outflow"] * 3
    assert [row["contra_account"] for row in rows] == ["Credit Card"] * 3
    assert [row["balance_check"] for row in rows] == ["unverified"] * 3


@pytest.mark.parametrize("credit_amount", ["-10.00", "(10.00)", "10.00 CR"])
def test_credit_row_is_unsupported_credit_row_skipped_and_counted(
        tmp_path, credit_amount):
    path = _write_pdf(tmp_path / "credit_row.pdf", _credit_lines(
        rows=[
            ("2025-11-05", "COFFEE SHOP", "20.00"),
            ("2025-11-08", "REFUND", credit_amount),
            ("2025-11-12", "TRANSIT PASS", "30.00"),
        ],
        totals=[("Total purchases", "50.00")],
    ))
    # "10.00 CR" carries a CR suffix, so with NO template the sign-rule
    # inference would pick cr_dr (CR/DR suffixes come before the CREDIT_CARD
    # fallback); the credit-card template supplies credit_card_charges, which
    # is the rule that classifies a CR amount as an unsupported credit row.
    template = None
    source = PositionalRowSource()
    if "CR" in credit_amount:
        template = match_template(read_text_sample(path))
        assert template is not None
        assert template.id == "generic_credit_card_columns"
        source = TemplateRowSource()
    gl = _ledger(tmp_path, "credit_row", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=template, statement_type="credit_card")
    finally:
        gl.close()
    # The credit row is a candidate, is skipped with UNSUPPORTED_CREDIT_ROW,
    # and is never posted: 3 candidates, 2 parsed rows -> shortfall 1.
    assert diagnostics["rows_on_document"] == 3
    assert len(rows) == 2
    assert [row["description"] for row in rows] == ["COFFEE SHOP", "TRANSIT PASS"]
    assert [row["amount"] for row in rows] == [D("20.00"), D("30.00")]
    skipped = diagnostics["skipped_lines"]
    assert len(skipped) == 1
    assert skipped[0]["code"] == "UNSUPPORTED_CREDIT_ROW"
    # The two real charges still sum to the printed total.
    assert diagnostics["declared_total"] == D("50.00")
    assert diagnostics["oracle"] == "statement_total"
    assert diagnostics["balance_mismatches"] == []

    gl = _ledger(tmp_path, "credit_row_prepare", "CAD")
    try:
        data = prepare_worksheet(
            [path], gl, row_source=source,
            bank=None, statement_type="credit_card")
    finally:
        gl.close()
    record = data.files[0]
    assert record.rows_on_document == 3
    assert record.rows_parsed == 2
    assert record.shortfall == 1
    assert record.statement_total_ok is True
    assert record.rows_total == D("50.00")
    assert [row.state for row in data.rows] == [UNVERIFIED, UNVERIFIED]


# ===========================================================================
# statement_total: matched, mismatch, ambiguous -> none
# ===========================================================================

def test_statement_total_matched_vs_mismatch(corpus, tmp_path):
    gl = _ledger(tmp_path, "total_match", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "generic_credit_card_columns"), gl, template=None,
            statement_type="credit_card")
    finally:
        gl.close()
    assert diagnostics["oracle"] == "statement_total"
    assert diagnostics["declared_total"] == D("120.00")
    assert len(rows) == 3

    gl = _ledger(tmp_path, "total_mismatch", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "generic_credit_card_mismatch"), gl, template=None,
            statement_type="credit_card")
    finally:
        gl.close()
    assert diagnostics["oracle"] == "statement_total"
    assert diagnostics["declared_total"] == D("121.00")
    assert len(rows) == 3
    assert diagnostics["skipped_lines"] == []


@pytest.mark.parametrize(
    "totals",
    [
        # Two total-like lines: ambiguous -> no declared total, oracle none.
        [("Total purchases", "120.00"), ("Total charges", "5.00")],
        # One total-like line with two money tokens: ambiguous.
        [("Total purchases", "120.00 5.00")],
        # One total-like line whose single token is not a readable amount.
        [("Total purchases", "n/a")],
    ],
)
def test_ambiguous_or_unreadable_total_is_none_not_a_mismatch(tmp_path, totals):
    path = _write_pdf(tmp_path / "ambiguous_total.pdf", _credit_lines(
        rows=[
            ("2025-11-05", "COFFEE SHOP", "20.00"),
            ("2025-11-08", "GROCERY STORE", "30.00"),
            ("2025-11-12", "TRANSIT PASS", "70.00"),
        ],
        totals=totals,
    ))
    gl = _ledger(tmp_path, "ambiguous_total", "CAD")
    try:
        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="credit_card")
    finally:
        gl.close()
    assert diagnostics["oracle"] == "none"
    assert diagnostics["declared_total"] is None
    assert diagnostics["rows_on_document"] == 3
    assert len(rows) == 3
    assert diagnostics["skipped_lines"] == []

    # No total override: through the worksheet the rows stay Unverified and
    # postable (the engine never manufactures a mismatch).
    gl = _ledger(tmp_path, "ambiguous_total_prepare", "CAD")
    try:
        data = prepare_worksheet(
            [path], gl, row_source=PositionalRowSource(),
            bank=None, statement_type="credit_card")
    finally:
        gl.close()
    record = data.files[0]
    assert record.oracle == "none"
    assert record.statement_total_ok is None
    assert [row.state for row in data.rows] == [UNVERIFIED] * 3
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]
    assert postable_keys(data) == ["0:0", "0:1", "0:2"]


# ===========================================================================
# template vs positional and the explicit statement_type argument
# ===========================================================================

def test_extract_statement_template_supplies_the_columns_and_rules(corpus, tmp_path):
    gl = _ledger(tmp_path, "template_supplied", "CAD")
    try:
        template_rows, template_diag = extract_statement(
            _pdf(corpus, "cibc_credit_clean"), gl,
            template=match_template(
                read_text_sample(_pdf(corpus, "cibc_credit_clean"))),
            statement_type="auto", bank=None)
        positional_rows, positional_diag = extract_statement(
            _pdf(corpus, "cibc_credit_clean"), gl, template=None,
            statement_type="credit_card", bank=None)
    finally:
        gl.close()
    assert template_diag["producer"] == "template:cibc_credit_card"
    assert positional_diag["producer"] == "positional"
    assert template_diag["statement_type"] == "credit_card"
    assert positional_diag["statement_type"] == "credit_card"
    assert [row["description"] for row in template_rows] == [
        "COFFEE", "GROCERY", "TRANSIT"]
    assert [
        (row["date"], row["description"], row["amount"], row["direction"],
         row["contra_account"], row["statement_currency"])
        for row in template_rows
    ] == [
        (row["date"], row["description"], row["amount"], row["direction"],
         row["contra_account"], row["statement_currency"])
        for row in positional_rows
    ]


def test_explicit_statement_type_is_forwarded_and_resolves_an_ambiguous_title(
        tmp_path):
    # "Statement" neither says bank nor credit card; the header has no Balance
    # column and the amounts carry no CR/DR marker.  Auto Detect must abstain;
    # an explicit statement_type resolves the account type and the sign rule.
    lines = [
        [(52, "Statement")],
        [(54, "Date"), (190, "Description"), (394, "Amount")],
        [(54, "2025-11-05"), (190, "COFFEE SHOP"), (394, "20.00")],
        [(54, "2025-11-08"), (190, "TRANSIT PASS"), (394, "70.00")],
        [(530, "Page 1 of 1")],
    ]
    path = _write_pdf(tmp_path / "ambiguous.pdf", lines)
    gl = _ledger(tmp_path, "ambiguous", "CAD")
    try:
        with pytest.raises(UnsupportedStatementError) as caught:
            extract_statement(path, gl, template=None, statement_type="auto")
        assert caught.value.code == "LAYOUT_UNRESOLVED"
        assert str(caught.value) == LAYOUT_INTERNAL_MESSAGE

        rows, diagnostics = extract_statement(
            path, gl, template=None, statement_type="credit_card")
    finally:
        gl.close()
    assert diagnostics["statement_type"] == "credit_card"
    assert diagnostics["oracle"] == "none"
    assert diagnostics["rows_on_document"] == 2
    assert [row["amount"] for row in rows] == [D("20.00"), D("70.00")]
    assert [row["direction"] for row in rows] == ["outflow"] * 2
    assert [row["contra_account"] for row in rows] == ["Credit Card"] * 2


def test_european_statement_infers_eur_from_the_header_marker(corpus, tmp_path):
    gl = _ledger(tmp_path, "eur_marker", "EUR")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "european_comma_bank"), gl, template=None,
            statement_type="bank")
    finally:
        gl.close()
    assert [row["statement_currency"] for row in rows] == ["EUR"] * 4
    assert [row["amount"] for row in rows] == [
        D("-20.00"), D("-45.00"), D("30.00"), D("-15.00")]
    assert diagnostics["opening_balance"] == D("1000.00")
    assert diagnostics["closing_balance"] == D("950.00")
    assert diagnostics["oracle"] == "balance_chain"


def test_conflicting_currency_markers_abstain_in_the_engine(tmp_path):
    # Title says USD, the amount header says ($) -> two distinct currencies;
    # currency cannot be determined, so the engine abstains.
    path = _write_pdf(tmp_path / "conflict.pdf", [
        [(52, "Bank Statement USD")],
        [(54, "Date"), (190, "Description"), (394, "Amount ($)"),
         (452, "Balance")],
        [(190, "Opening Balance"), (452, "1,000.00")],
        [(54, "2025-11-05"), (190, "COFFEE SHOP"), (394, "20.00"),
         (452, "980.00")],
        [(530, "Page 1 of 1")],
    ])
    gl = _ledger(tmp_path, "conflict", "USD")
    try:
        with pytest.raises(UnsupportedStatementError) as caught:
            extract_statement(path, gl, template=None, statement_type="bank")
    finally:
        gl.close()
    assert caught.value.code == "LAYOUT_UNRESOLVED"
    assert str(caught.value) == LAYOUT_INTERNAL_MESSAGE


def test_dollar_only_statement_defaults_to_cad(corpus, tmp_path):
    gl = _ledger(tmp_path, "dollar_cad", "CAD")
    try:
        rows, _diagnostics = extract_statement(
            _pdf(corpus, "generic_bank_columns"), gl, template=None,
            statement_type="bank")
    finally:
        gl.close()
    assert [row["statement_currency"] for row in rows] == ["CAD"] * 4


# ===========================================================================
# row-source contract and raw_rows_to_import_lines reuse
# ===========================================================================

def test_row_sources_have_the_contract_and_producer_names():
    positional = PositionalRowSource()
    template = TemplateRowSource()
    auto = AutoRowSource()
    for source, name in ((positional, "positional"), (template, "template"),
                         (auto, "auto")):
        assert source.producer_name == name
        assert callable(source.parse)
    # AutoRowSource takes an injectable parser; the default leaves it None.
    assert AutoRowSource()._parser is None
    parser = lambda *args, **kwargs: ([], {})
    assert AutoRowSource(parser=parser)._parser is parser


def test_extract_statement_returns_ledger_ready_lines_via_raw_rows_to_import_lines(
        corpus, tmp_path):
    gl = _ledger(tmp_path, "contract", "CAD")
    try:
        rows, diagnostics = extract_statement(
            _pdf(corpus, "tangerine_bank_clean"), gl, template=None,
            statement_type="bank", bank="tangerine")
    finally:
        gl.close()
    assert diagnostics["producer"] == "positional"
    assert diagnostics["bank"] == "tangerine"  # the caller's bank, for diagnostics
    assert diagnostics["statement_type"] == "bank"
    first = rows[0]
    # raw_rows_to_import_lines shape: accounts, Decimal amounts, direction,
    # contra account, statement currency and balance fields are all present.
    assert first["description"] == "COFFEE SHOP"
    assert first["date"] == "2025-11-05"
    assert first["amount"] == D("-20.00")
    assert first["direction"] == "outflow"
    assert first["contra_account"] == "Checking Account"
    assert first["statement_currency"] == "CAD"
    assert first["statement_balance"] == D("980.00")
    assert first["balance_check"] == "ok"
    assert first["lines"] == [
        ("Uncategorized Expense", D("20.00"), 0.0),
        ("Checking Account", 0.0, D("20.00")),
    ]


# ===========================================================================
# the CAD-ledger EUR check
# ===========================================================================

def test_cad_ledger_eur_rows_are_all_cannot_post_with_the_currency_guard(
        corpus, tmp_path):
    """The same EUR rows through TemplateRowSource against a CAD-based ledger."""
    doc = _doc(corpus, "european_comma_bank")
    gl = _ledger(tmp_path, "eur_on_cad", "CAD")
    try:
        data = prepare_worksheet(
            [_pdf(corpus, "european_comma_bank")], gl,
            row_source=TemplateRowSource(), bank=doc.bank,
            statement_type=doc.statement_type)
    finally:
        gl.close()
    record = data.files[0]
    assert record.failure_code is None
    assert record.producer == "template:european_comma_bank"
    assert record.rows_parsed == 4
    assert record.rows_on_document == 4
    assert record.oracle == "balance_chain"
    assert len(data.rows) == 4
    # Every row is Cannot post with the guard message; the balance chain
    # itself is fine (balance_check stays ok), the currency is the refusal.
    for row in data.rows:
        assert row.state == REJECTED
        assert row.reasons == (GUARD_EUR_CAD,)
        assert row.total_rejected is False
        assert row.tx["statement_currency"] == "EUR"
        assert row.tx["balance_check"] == "ok"
    assert postable_keys(data) == []
    assert default_selected_keys(data) == []


def test_eur_based_run_keeps_the_eur_rows_ready_with_statement_currency_eur(
        corpus, tmp_path):
    doc = _doc(corpus, "european_comma_bank")
    gl = _ledger(tmp_path, "eur_on_eur", "EUR")
    try:
        data = prepare_worksheet(
            [_pdf(corpus, "european_comma_bank")], gl,
            row_source=TemplateRowSource(), bank=doc.bank,
            statement_type=doc.statement_type)
    finally:
        gl.close()
    record = data.files[0]
    assert record.rows_parsed == 4
    assert record.oracle == "balance_chain"
    assert len(data.rows) == 4
    for row in data.rows:
        assert row.state == READY
        assert row.reasons == ()
        assert row.tx["statement_currency"] == "EUR"
        assert row.tx["balance_check"] == "ok"
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2", "0:3"]
    assert postable_keys(data) == ["0:0", "0:1", "0:2", "0:3"]
