"""Local AI Slice 2b-1/2b-2: the automatic row-source chain and app default.

Covers ``AutoRowSource`` (2b-1): deterministic accepted for clean
CIBC/Tangerine (template/positional not called); escalation on zero rows (the
``generic_credit_card_cibc_payee`` decoy and a fake zero-row parser), on
skipped lines (wrapped CIBC/Tangerine; the Tangerine credit-card total line),
and on a census shortfall/over-count; non-unsupported exceptions propagate;
all-abstain raises the canonical ``LAYOUT_UNRESOLVED`` message; a scanned PDF
with a bank selected raises ``NO_TEXT_LAYER``; template/positional zero rows
on a text PDF raise the canonical ``LAYOUT_UNRESOLVED``; a matched template
that raises ``LAYOUT_UNRESOLVED`` falls through to the positional engine;
``match_template`` finds the CIBC/Tangerine templates on the wrapped fixtures
with ``bank=None`` and with the bank selected; ``UnsupportedStatementError``
is a ``ValueError`` and the four ``parser_integration`` sites keep their
messages; ``DeterministicRowSource.producer_name`` and the ``AutoRowSource``
diagnostics copy; and the per-document rows/states/producers for the ``auto``
producer on the synthetic corpus (deterministic for ``cibc_credit_clean`` and
``tangerine_bank_clean``, template for the other twelve expected-rows
documents).

Covers the 2b-2 default flip: ``PdfWorksheetThread``'s default row source is
``AutoRowSource`` with the late-bound ``parse_statement_to_transactions``
seam, while the compatibility ``PDFImportThread`` and ``_default_row_source``
stay deterministic. The app-default cases drive synthetic PDFs through
``PdfWorksheetThread``'s default path into ``prepare_worksheet`` and assert
the rows, states, coverage, census, oracle, posting and refusal behaviour for
CUJ 3-9 and CUJ 11 (a parser ``RuntimeError`` still fails the file).
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import sys
import threading
import time
from ctypes import wintypes
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import parser_integration
import pdf_import
import positional_extract as pe
from import_worksheet_dialog import census_text, coverage_text
from ledger import GeneralLedger
from model_runtime import MODEL_MESSAGES
from parser_integration import UnsupportedStatementError
from positional_extract import (
    LAYOUT_UNRESOLVED_MESSAGE,
    NO_TEXT_LAYER_MESSAGE,
    AutoRowSource,
    PositionalRowSource,
    TemplateRowSource,
    read_text_sample,
)
from row_source import (
    DeterministicRowSource,
    ModelRowSource,
    build_model_row_source,
)
from statement_challenge import generate_challenge_corpus
from statement_corpus import (
    bank_truth,
    generate_corpus,
    generate_synthetic_corpus,
    load_corpus,
    make_spec,
)
from statement_templates import match_template
from worksheet import (
    ALREADY_IMPORTED,
    READY,
    REJECTED,
    UNVERIFIED,
    apply_amount_edit,
    default_selected_keys,
    post_worksheet_rows,
    postable_keys,
    prepare_worksheet,
    primary_action,
    recompute_statement_total,
    validate_after_edit,
)

AUTO_TEMPLATE_IDS = {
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
DETERMINISTIC_DOCS = {"cibc_credit_clean", "tangerine_bank_clean"}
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
TOTAL_121 = (
    "Statement total does not match the rows read: printed 121.00, "
    "rows sum to 120.00."
)
TOTAL_MATCHED_COVERAGE = (
    "Statement total matched all 3 rows. The total checks the sum only; "
    "rows are unverified."
)
TOTAL_MISMATCH_COVERAGE = (
    "Statement total did not match the rows read; nothing from the affected "
    "file can be posted."
)
GUARD_EUR_CAD = (
    "This statement is in EUR, but the ledger's base currency is CAD. "
    "Posting would label the amounts with the wrong currency."
)
NO_INDEPENDENT_CHECK = (
    "No independent balance check; rows are postable but unverified."
)


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("auto_corpus")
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
    doc = _doc(corpus, doc_id)
    gl = _ledger(tmp_path, doc_id, currency or doc.currency)
    try:
        return prepare_worksheet(
            [_pdf(corpus, doc_id)], gl, row_source=source,
            bank=doc.bank, statement_type=doc.statement_type)
    finally:
        gl.close()


class _NoRules:
    """A ledger double for direct ``AutoRowSource.parse`` calls: the category
    rule engine has no rules, so ``raw_rows_to_import_lines`` builds the rows."""

    def apply_category_rules(self, description):
        return None


def _fake_row(description="FAKE ROW", amount=-20.00, date="2025-11-05",
              contras=("Checking Account",)):
    value = abs(D(str(amount)))
    if amount >= 0:
        lines = [("Checking Account", value, D("0.00")),
                 ("Uncategorized Income", D("0.00"), value)]
        direction = "inflow"
    else:
        lines = [("Uncategorized Expense", value, D("0.00")),
                 ("Checking Account", D("0.00"), value)]
        direction = "outflow"
    return {
        "date": date,
        "description": description,
        "amount": D(str(amount)),
        "lines": lines,
        "contra_account": "Checking Account",
        "direction": direction,
        "statement_currency": "CAD",
    }


def _write_pdf(path, lines):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792), invariant=1)
    c.setFont("Helvetica", 9)
    y = 792 - 40 - 9
    for cells in lines:
        for x, text in cells:
            c.drawString(x, y, text)
        y -= 12
    c.showPage()
    c.save()
    return str(path)


def _zero_row_parser(calls):
    def parser(path, ledger, bank=None, statement_type="auto"):
        calls.append((bank, statement_type))
        return [], {"skipped_lines": [], "balance_mismatches": [],
                    "oracle": "none", "rows_on_document": 0}
    return parser


def _boom(*args, **kwargs):
    raise AssertionError("template/positional must not be called here")


# ===========================================================================
# Local AI Slice 3a: the model step in the automatic chain and the public
# positional wrappers
# ===========================================================================

class _ModelSourceDouble:
    """Minimal ``ModelRowSource`` double for the chain's model step."""

    def __init__(self, rows=None, error=None, diagnostics=None):
        self.rows = list(rows or [])
        self.error = error
        self.diagnostics = diagnostics if diagnostics is not None else {
            "producer": "model",
            "skipped_lines": [],
            "balance_mismatches": [],
            "oracle": "none",
            "rows_on_document": len(self.rows),
        }
        self.calls = []
        self.closed = 0
        self.last_diagnostics = None

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        self.calls.append({
            "path": str(path), "bank": bank,
            "statement_type": statement_type,
        })
        if self.error is not None:
            self.last_diagnostics = None
            raise self.error
        self.last_diagnostics = (list(self.rows), dict(self.diagnostics))
        return list(self.rows), dict(self.diagnostics)

    def close(self):
        self.closed += 1


def test_model_step_is_not_called_when_a_pre_model_step_resolves(corpus):
    model = _ModelSourceDouble(rows=[_fake_row(description="MODEL ROW")])
    source = AutoRowSource(model_source=model)
    rows, diagnostics = source.parse(
        _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
        statement_type="credit_card")
    assert len(rows) == 3
    assert diagnostics["producer"] == "deterministic"
    assert model.calls == []
    assert source.last_diagnostics is None


def test_model_step_is_not_called_when_the_template_resolves(corpus):
    model = _ModelSourceDouble(rows=[_fake_row(description="MODEL ROW")])
    source = AutoRowSource(model_source=model)
    rows, diagnostics = source.parse(
        _pdf(corpus, "generic_bank_columns"), _NoRules(), bank=None,
        statement_type="bank")
    assert rows and diagnostics["producer"].startswith("template:")
    assert model.calls == []


def test_model_step_runs_on_geometry_abstention_and_keeps_its_rows(corpus):
    model_row = _fake_row(description="MODEL ROW")
    model = _ModelSourceDouble(rows=[model_row], diagnostics={
        "producer": "model", "skipped_lines": [], "balance_mismatches": [],
        "oracle": "none", "rows_on_document": 1})
    source = AutoRowSource(model_source=model)
    rows, diagnostics = source.parse(
        _pdf(corpus, "headerless_ambiguous"), _NoRules(), bank=None,
        statement_type="bank")
    assert rows == [model_row]
    assert diagnostics["producer"] == "model"
    assert len(model.calls) == 1
    call = model.calls[0]
    assert call["path"] == _pdf(corpus, "headerless_ambiguous")
    assert call["bank"] is None
    assert call["statement_type"] == "bank"
    assert source.last_diagnostics == (rows, diagnostics)


def test_model_step_is_never_reached_for_a_text_less_pdf(corpus):
    model = _ModelSourceDouble(rows=[_fake_row()])
    source = AutoRowSource(model_source=model)
    with pytest.raises(UnsupportedStatementError) as caught:
        source.parse(_pdf(corpus, "scanned_empty"), _NoRules())
    assert caught.value.code == "NO_TEXT_LAYER"
    assert caught.value.args[0] == NO_TEXT_LAYER_MESSAGE
    assert model.calls == []


def test_model_failure_codes_propagate_instead_of_layout_unresolved(corpus):
    for code, message in (
        ("MODEL_UNRESOLVED", "The local model could not read this statement. "
                             "The PDF was not imported."),
        ("MODEL_UNAVAILABLE", "The local model is not available. "
                              "The PDF was not imported."),
        ("MODEL_TIMEOUT", "The local model did not finish in time. "
                          "The PDF was not imported."),
    ):
        error = UnsupportedStatementError(message, code=code)
        model = _ModelSourceDouble(error=error)
        source = AutoRowSource(model_source=model)
        with pytest.raises(UnsupportedStatementError) as caught:
            source.parse(_pdf(corpus, "headerless_ambiguous"), _NoRules())
        assert caught.value.code == code
        assert str(caught.value) == message
        assert len(model.calls) == 1


def test_model_source_with_no_rows_still_abstains_as_layout_unresolved(corpus):
    model = _ModelSourceDouble(rows=[])
    source = AutoRowSource(model_source=model)
    with pytest.raises(UnsupportedStatementError) as caught:
        source.parse(_pdf(corpus, "headerless_ambiguous"), _NoRules())
    assert caught.value.code == "LAYOUT_UNRESOLVED"
    assert str(caught.value) == LAYOUT_UNRESOLVED_MESSAGE


def test_auto_row_source_close_forwards_to_the_model_source(corpus):
    model = _ModelSourceDouble(rows=[_fake_row()])
    source = AutoRowSource(model_source=model)
    source.close()
    assert model.closed == 1
    # No model source: close is a no-op, not an error.
    AutoRowSource().close()


def test_auto_row_source_last_diagnostics_is_none_without_a_model_source(corpus):
    source = AutoRowSource()
    assert source.last_diagnostics is None
    source.parse(_pdf(corpus, "cibc_credit_clean"), _NoRules())
    assert source.last_diagnostics is None


def test_partial_template_read_is_not_retried_by_the_model(corpus):
    """The model runs only when steps 1-3 produced no rows; a template that
    returns rows (even with a skipped line) is returned as-is."""
    model = _ModelSourceDouble(rows=[_fake_row(description="MODEL ROW")])
    source = AutoRowSource(model_source=model)
    # generic_credit_card_cibc_payee: the deterministic parser yields zero rows,
    # the generic credit-card template yields the three rows plus the total line.
    rows, diagnostics = source.parse(
        _pdf(corpus, "generic_credit_card_cibc_payee"), _NoRules(), bank=None,
        statement_type="credit_card")
    assert len(rows) == 3
    assert diagnostics["producer"] == "template:generic_credit_card_columns"
    assert model.calls == []


# --- public positional wrappers -------------------------------------------

def test_read_document_lines_returns_plain_lines_with_words_unchanged(tmp_path):
    path = _write_pdf(tmp_path / "wrapped.pdf", [
        [(54, "2025-11-05"), (190, "COFFEE-SHOP"), (394, "20.00")],
        [(190, "ORDER"), (260, "5678")],
        [(54, "2025-11-08"), (190, "FARM"), (394, "1,000.00")],
    ])
    pages = pe._read_pages(path)
    expected = [
        {"page": line["page"], "text": line["text"], "words": line["words"]}
        for page in pages for line in page["lines"]
    ]
    lines = pe.read_document_lines(path)
    assert lines == expected
    assert [line["text"] for line in lines] == [
        "2025-11-05 COFFEE-SHOP 20.00", "ORDER 5678",
        "2025-11-08 FARM 1,000.00",
    ]
    # The word list is the single token list: a hyphenated word and a
    # thousands-separated amount stay one word each (never re-tokenised).
    assert [word["text"] for word in lines[0]["words"]] == [
        "2025-11-05", "COFFEE-SHOP", "20.00"]
    assert [word["text"] for word in lines[2]["words"]] == [
        "2025-11-08", "FARM", "1,000.00"]


def test_read_document_lines_returns_an_empty_list_for_a_text_less_pdf(corpus):
    assert pe.read_document_lines(_pdf(corpus, "scanned_empty")) == []


def test_money_tokens_in_line_lists_money_shaped_words():
    line = {"text": "2025-11-05 COFFEE 20.00 1,000.00 DR (5.00)",
            "words": [
                {"text": "2025-11-05"}, {"text": "COFFEE"}, {"text": "20.00"},
                {"text": "1,000.00"}, {"text": "DR"}, {"text": "(5.00)"},
            ]}
    assert pe.money_tokens_in_line(line) == ["20.00", "1,000.00", "(5.00)"]
    assert pe.money_tokens_in_line({"words": [{"text": "Page"}]}) == []


def test_parse_amount_with_marker_returns_the_signed_decimal_and_marker():
    assert pe.parse_amount_with_marker("20.00 DR") == (D("-20.00"), "DR")
    assert pe.parse_amount_with_marker("45.00 CR") == (D("45.00"), "CR")
    assert pe.parse_amount_with_marker("1,000.00") == (D("1000.00"), None)
    assert pe.parse_amount_with_marker("(5.00)") == (D("-5.00"), None)
    assert pe.parse_amount_with_marker("not money") == (None, None)
    assert pe.parse_amount_with_marker(None) == (None, None)
    # The wrapper is the existing parser, not a second implementation.
    for value in ("20.00 DR", "45.00 CR", "1,234.56", "(9.99)", "garbage"):
        assert pe.parse_amount_with_marker(value) == pe._parse_amount_with_marker(value)


def test_cr_dr_marker_recognises_the_engine_markers():
    for value in ("DR", "CR", "dr", "cr", "20.00 DR", "DR 20.00"):
        assert pe.cr_dr_marker(value) is True, value
    for value in ("20.00", "CREDIT", "DRAMA", "DR20.00", "", None, "COFFEE"):
        assert pe.cr_dr_marker(value) is False, value


def test_public_wrappers_are_exported_in_all():
    for name in ("read_document_lines", "money_tokens_in_line",
                 "parse_amount_with_marker", "cr_dr_marker"):
        assert name in pe.__all__
        assert callable(getattr(pe, name))
    # Existing exports are unchanged.
    for name in ("AutoRowSource", "PositionalRowSource", "TemplateRowSource",
                 "extract_statement", "infer_account_type", "infer_sign_rule",
                 "infer_currency", "parse_amount", "parse_date",
                 "read_text_sample"):
        assert name in pe.__all__


# ===========================================================================
# per-document rows / states / producers / census for the auto chain
# ===========================================================================

@pytest.mark.parametrize("doc_id", list(AUTO_TEMPLATE_IDS))
def test_auto_per_document_rows_states_producer_oracle_and_census(
        corpus, tmp_path, doc_id):
    doc = _doc(corpus, doc_id)
    expected_rows = len(doc.labels.rows)
    data = _prepare(corpus, doc_id, AutoRowSource(), tmp_path)
    record = data.files[0]
    rows = data.rows

    assert record.failure_code is None
    assert record.error is None
    assert record.rows_parsed == expected_rows
    assert record.lines_skipped == 0
    assert len(rows) == expected_rows
    assert data.skipped_lines == []

    # Producer attribution: deterministic for clean CIBC and Tangerine bank;
    # template for the other twelve expected-rows documents.
    if doc_id in DETERMINISTIC_DOCS:
        assert record.producer == "deterministic"
    else:
        assert record.producer == f"template:{AUTO_TEMPLATE_IDS[doc_id]}"
        assert record.rows_on_document == expected_rows
        assert record.shortfall == 0

    # Census: clean CIBC is unknown (deterministic path reports no count);
    # clean Tangerine bank's deterministic census is 3 of 3; template docs
    # report the positional candidate count.
    if doc_id == "cibc_credit_clean":
        assert record.rows_on_document is None
        assert record.shortfall is None
    elif doc_id == "tangerine_bank_clean":
        assert record.rows_on_document == 3
        assert record.shortfall == 0
    else:
        assert record.rows_on_document == expected_rows
        assert record.shortfall == 0

    if doc_id in DETERMINISTIC_DOCS:
        # The deterministic source reports no rows_on_document for CIBC; the
        # Tangerine bank census is the deterministic count of 3.
        assert record.rows_on_document == (
            None if doc_id == "cibc_credit_clean" else 3)

    # States.
    state_counts = {
        READY: sum(1 for row in rows if row.state == READY),
        UNVERIFIED: sum(1 for row in rows if row.state == UNVERIFIED),
        REJECTED: sum(1 for row in rows if row.state == REJECTED),
    }
    if doc_id == "generic_credit_card_mismatch":
        assert state_counts == {READY: 0, UNVERIFIED: 0, REJECTED: expected_rows}
        assert all(row.reasons == (TOTAL_121,) for row in rows)
        assert all(row.total_rejected for row in rows)
    elif doc_id in BALANCE_CHAIN_DOCS:
        assert state_counts == {READY: expected_rows, UNVERIFIED: 0, REJECTED: 0}
        assert all(row.tx["balance_check"] == "ok" for row in rows)
    else:
        assert state_counts == {READY: 0, UNVERIFIED: expected_rows, REJECTED: 0}

    # Oracle and total fields.
    if doc_id in BALANCE_CHAIN_DOCS:
        assert record.oracle == "balance_chain"
        assert record.declared_total is None
        assert record.statement_total_ok is None
    elif doc_id in STATEMENT_TOTAL_DOCS:
        matched = doc_id != "generic_credit_card_mismatch"
        assert record.oracle == "statement_total"
        assert record.declared_total == D(STATEMENT_TOTAL_DOCS[doc_id])
        assert record.rows_total == D("120.00")
        assert record.statement_total_ok is matched
    else:
        assert record.oracle == "none"
        assert record.declared_total is None
        assert record.statement_total_ok is None

    expected_currency = "EUR" if doc_id == "european_comma_bank" else "CAD"
    assert all(row.tx["statement_currency"] == expected_currency for row in rows)


@pytest.mark.parametrize("doc_id", ["headerless_ambiguous", "scanned_empty"])
def test_auto_abstentions_use_the_canonical_messages(corpus, tmp_path, doc_id):
    data = _prepare(corpus, doc_id, AutoRowSource(), tmp_path)
    record = data.files[0]
    assert data.rows == []
    assert record.rows_parsed == 0
    if doc_id == "headerless_ambiguous":
        assert record.failure_code == "LAYOUT_UNRESOLVED"
        assert record.error == (
            "Unrecognised statement layout. The PDF was not imported.")
        assert record.error == LAYOUT_UNRESOLVED_MESSAGE
    else:
        assert record.failure_code == "NO_TEXT_LAYER"
        assert record.error == NO_TEXT_LAYER_MESSAGE


def test_auto_clean_cibc_and_tangerine_are_deterministic_and_keep_their_states(
        corpus, tmp_path):
    cibc = _prepare(corpus, "cibc_credit_clean", AutoRowSource(), tmp_path)
    assert cibc.files[0].producer == "deterministic"
    assert cibc.files[0].oracle == "none"
    assert cibc.files[0].rows_on_document is None
    assert [row.state for row in cibc.rows] == [UNVERIFIED] * 3
    assert [row.tx["description"] for row in cibc.rows] == [
        "COFFEE", "GROCERY", "TRANSIT"]
    assert [row.tx["contra_account"] for row in cibc.rows] == ["Credit Card"] * 3

    bank = _prepare(corpus, "tangerine_bank_clean", AutoRowSource(), tmp_path)
    assert bank.files[0].producer == "deterministic"
    assert bank.files[0].oracle == "balance_chain"
    assert bank.files[0].rows_on_document == 3
    assert [row.state for row in bank.rows] == [READY] * 3
    assert [row.tx["description"] for row in bank.rows] == [
        "COFFEE SHOP", "BILL PAYMENT", "PAYROLL DEPOSIT"]
    assert [row.tx["amount"] for row in bank.rows] == [
        D("-20.00"), D("-45.00"), D("30.00")]


def test_auto_wrapped_fixtures_escalate_to_the_template_and_join_descriptions(
        corpus, tmp_path):
    cibc = _prepare(corpus, "cibc_credit_wrapped", AutoRowSource(), tmp_path)
    assert cibc.files[0].producer == "template:cibc_credit_card"
    assert cibc.files[0].failure_code is None
    assert cibc.skipped_lines == []
    assert cibc.files[0].lines_skipped == 0
    assert cibc.files[0].rows_on_document == 3
    assert [row.tx["description"] for row in cibc.rows] == [
        "COFFEE", "AMAZON ORDER 5678", "TRANSIT"]
    assert [row.state for row in cibc.rows] == [UNVERIFIED] * 3

    bank = _prepare(corpus, "tangerine_bank_wrapped", AutoRowSource(), tmp_path)
    assert bank.files[0].producer == "template:tangerine_bank"
    assert bank.skipped_lines == []
    assert bank.files[0].rows_on_document == 3
    assert [row.tx["description"] for row in bank.rows] == [
        "COFFEE SHOP", "AMAZON MARKETPLACE ORDER 5678", "PAYROLL DEPOSIT"]
    assert [row.state for row in bank.rows] == [READY] * 3


def test_auto_tangerine_credit_total_escalates_and_carries_the_total(
        corpus, tmp_path):
    data = _prepare(corpus, "tangerine_credit_total", AutoRowSource(), tmp_path)
    record = data.files[0]
    assert record.producer == "template:tangerine_credit_card"
    assert record.oracle == "statement_total"
    assert record.declared_total == D("120.00")
    assert record.rows_total == D("120.00")
    assert record.statement_total_ok is True
    assert record.rows_on_document == 3
    assert record.shortfall == 0
    assert [row.tx["description"] for row in data.rows] == [
        "COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"]
    assert [row.tx["amount"] for row in data.rows] == [
        D("20.00"), D("30.00"), D("70.00")]
    assert [row.state for row in data.rows] == [UNVERIFIED] * 3
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]


def test_auto_cibc_payee_decoy_escalates_on_zero_rows_to_the_generic_template(
        corpus, tmp_path):
    data = _prepare(
        corpus, "generic_credit_card_cibc_payee", AutoRowSource(), tmp_path)
    record = data.files[0]
    assert record.producer == "template:generic_credit_card_columns"
    assert record.oracle == "statement_total"
    assert record.declared_total == D("120.00")
    assert record.statement_total_ok is True
    assert record.rows_on_document == 3
    assert [row.tx["description"] for row in data.rows] == [
        "COFFEE SHOP", "CIBC VISA PAYMENT", "TRANSIT PASS"]
    assert [row.state for row in data.rows] == [UNVERIFIED] * 3


# ===========================================================================
# escalation rules with scripted deterministic parsers
# ===========================================================================

def test_clean_deterministic_result_does_not_call_template_or_positional(
        corpus, monkeypatch):
    # If the template/positional steps were reached, these would explode.
    monkeypatch.setattr(pe, "match_template", _boom)
    monkeypatch.setattr(pe, "extract_statement", _boom)
    for doc_id in ("cibc_credit_clean", "tangerine_bank_clean"):
        doc = _doc(corpus, doc_id)
        rows, diagnostics = AutoRowSource().parse(
            _pdf(corpus, doc_id), _NoRules(), bank=doc.bank,
            statement_type=doc.statement_type)
        assert len(rows) == 3
        assert diagnostics["producer"] == "deterministic"


def test_escalation_on_zero_rows_from_a_fake_parser(corpus, monkeypatch):
    calls = []
    source = AutoRowSource(parser=_zero_row_parser(calls))
    rows, diagnostics = source.parse(
        _pdf(corpus, "cibc_credit_clean"), _NoRules(),
        bank="cibc", statement_type="credit_card")
    assert calls == [("cibc", "credit_card")]  # the deterministic step ran
    assert diagnostics["producer"] == "template:cibc_credit_card"
    assert len(rows) == 3
    assert [row["description"] for row in rows] == [
        "COFFEE", "GROCERY", "TRANSIT"]


def test_escalation_on_skipped_lines_from_a_fake_parser(corpus):
    one_row = _fake_row("ONLY ROW")
    skipped_diag = {
        "skipped_lines": [{"line": "ORDER 5678", "code": "WRAPPED_LINE",
                           "reason": "continuation"}],
        "balance_mismatches": [], "oracle": "none",
        "rows_on_document": None,
    }

    def parser(path, ledger, bank=None, statement_type="auto"):
        return [dict(one_row)], dict(skipped_diag)

    rows, diagnostics = AutoRowSource(parser=parser).parse(
        _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
        statement_type="credit_card")
    # The deterministic result has one row and no shortfall, but skipped
    # lines make it incomplete, so the template is tried.
    assert diagnostics["producer"] == "template:cibc_credit_card"
    assert [row["description"] for row in rows] == [
        "COFFEE", "GROCERY", "TRANSIT"]


def test_escalation_on_a_census_shortfall_or_overcount(corpus):
    one_row = _fake_row("ONLY ROW")
    two_rows = [_fake_row("ROW ONE"), _fake_row("ROW TWO", -10.00)]

    for rows, on_document in (
        ([dict(one_row)], 3),        # shortfall: 1 parsed of 3 candidates
        ([dict(row) for row in two_rows], 1),  # over-count: 2 parsed of 1
    ):
        def parser(path, ledger, bank=None, statement_type="auto",
                   _rows=rows, _on_document=on_document):
            return [dict(row) for row in _rows], {
                "skipped_lines": [], "balance_mismatches": [],
                "oracle": "none", "rows_on_document": _on_document,
            }

        rows_out, diagnostics = AutoRowSource(parser=parser).parse(
            _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
            statement_type="credit_card")
        assert diagnostics["producer"] == "template:cibc_credit_card"
        assert len(rows_out) == 3


def test_a_complete_deterministic_result_is_accepted_with_or_without_a_count(
        corpus):
    row = _fake_row("FAKE ROW")
    for on_document in (None, 1):
        def parser(path, ledger, bank=None, statement_type="auto",
                   _on_document=on_document):
            return [dict(row)], {
                "skipped_lines": [], "balance_mismatches": [],
                "oracle": "none", "rows_on_document": _on_document,
            }

        rows, diagnostics = AutoRowSource(parser=parser).parse(
            _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
            statement_type="credit_card")
        assert diagnostics["producer"] == "deterministic"
        assert [r["description"] for r in rows] == ["FAKE ROW"]


def test_non_unsupported_exception_propagates_without_fallback(corpus, monkeypatch):
    monkeypatch.setattr(pe, "match_template", _boom)
    monkeypatch.setattr(pe, "extract_statement", _boom)

    def exploding(path, ledger, bank=None, statement_type="auto"):
        raise RuntimeError("parser exploded")

    with pytest.raises(RuntimeError, match="parser exploded"):
        AutoRowSource(parser=exploding).parse(
            _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
            statement_type="credit_card")


def test_all_abstain_raises_the_canonical_layout_unresolved_message(corpus):
    source = AutoRowSource()
    with pytest.raises(UnsupportedStatementError) as caught:
        source.parse(_pdf(corpus, "headerless_ambiguous"), _NoRules(),
                     bank=None, statement_type="bank")
    assert isinstance(caught.value, ValueError)
    assert caught.value.code == "LAYOUT_UNRESOLVED"
    assert str(caught.value) == (
        "Unrecognised statement layout. The PDF was not imported.")
    assert str(caught.value) == LAYOUT_UNRESOLVED_MESSAGE


def test_scanned_pdf_with_a_bank_selected_raises_no_text_layer(corpus):
    source = AutoRowSource()
    for bank, statement_type in ((None, "bank"), ("cibc", "bank"),
                                 ("tangerine", "credit_card")):
        with pytest.raises(UnsupportedStatementError) as caught:
            source.parse(_pdf(corpus, "scanned_empty"), _NoRules(),
                         bank=bank, statement_type=statement_type)
        assert caught.value.code == "NO_TEXT_LAYER"
        assert str(caught.value) == NO_TEXT_LAYER_MESSAGE


def test_template_and_positional_zero_rows_on_a_text_pdf_raise_layout_unresolved(
        tmp_path):
    # A text PDF that matches a template (title/header/date condition) but has
    # no parseable row: the date-shaped line has no amount, so both the
    # template extraction and the positional engine yield zero rows.
    path = _write_pdf(tmp_path / "no_rows.pdf", [
        [(52, "Credit Card Statement")],
        [(54, "Date"), (238, "Description"), (400, "Amount")],
        [(54, "2025-11-05"), (238, "COFFEE SHOP")],  # no amount
        [(530, "Page 1 of 1")],
    ])
    sample = read_text_sample(path)
    template = match_template(sample)
    assert template is not None
    assert template.id == "generic_credit_card_columns"

    # The template extraction itself returns zero rows with a skipped line...
    rows, diagnostics = pe.extract_statement(
        path, _NoRules(), template=template, statement_type="credit_card")
    assert rows == []
    assert diagnostics["rows_on_document"] == 1
    assert [entry["code"] for entry in diagnostics["skipped_lines"]] == [
        "AMOUNT_UNPARSEABLE"]
    # ...and the positional engine (no template) yields zero rows too.
    rows, diagnostics = pe.extract_statement(
        path, _NoRules(), template=None, statement_type="credit_card")
    assert rows == []
    assert diagnostics["rows_on_document"] == 1

    # Auto abstains with the canonical message, posting nothing.
    with pytest.raises(UnsupportedStatementError) as caught:
        AutoRowSource().parse(path, _NoRules(), bank=None,
                              statement_type="credit_card")
    assert caught.value.code == "LAYOUT_UNRESOLVED"
    assert str(caught.value) == LAYOUT_UNRESOLVED_MESSAGE


def test_matched_template_raising_layout_unresolved_falls_through_to_positional(
        corpus, monkeypatch):
    position = _fake_row("POSITIONAL ROW")
    calls = []

    def fake_extract(path, ledger, template=None, statement_type="auto",
                     bank=None):
        calls.append(template)
        if template is not None:
            raise UnsupportedStatementError(
                "Layout could not be resolved", code="LAYOUT_UNRESOLVED")
        return [dict(position)], {
            "producer": "positional", "rows_on_document": 1,
            "oracle": "none", "skipped_lines": [], "balance_mismatches": [],
        }

    monkeypatch.setattr(pe, "extract_statement", fake_extract)
    rows, diagnostics = AutoRowSource(parser=_zero_row_parser([])).parse(
        _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
        statement_type="credit_card")
    # Step 2 got the matched CIBC template, raised LAYOUT_UNRESOLVED, and the
    # chain fell through to step 3 (template None).
    assert len(calls) == 2
    assert calls[0] is not None and calls[0].id == "cibc_credit_card"
    assert calls[1] is None
    assert diagnostics["producer"] == "positional"
    assert [row["description"] for row in rows] == ["POSITIONAL ROW"]


# ===========================================================================
# template matching on the wrapped fixtures, bank filter and Auto Detect
# ===========================================================================

@pytest.mark.parametrize(
    "doc_id, expected_id, bank, statement_type",
    [
        ("cibc_credit_wrapped", "cibc_credit_card", None, "auto"),
        ("cibc_credit_wrapped", "cibc_credit_card", None, "credit_card"),
        ("cibc_credit_wrapped", "cibc_credit_card", "cibc", "auto"),
        ("cibc_credit_wrapped", "cibc_credit_card", "cibc", "credit_card"),
        ("tangerine_bank_wrapped", "tangerine_bank", None, "auto"),
        ("tangerine_bank_wrapped", "tangerine_bank", None, "bank"),
        ("tangerine_bank_wrapped", "tangerine_bank", "tangerine", "auto"),
        ("tangerine_credit_total", "tangerine_credit_card", None, "auto"),
        ("tangerine_credit_total", "tangerine_credit_card", "tangerine", "auto"),
    ],
)
def test_match_template_finds_wrapped_fixtures_for_bank_none_and_selected_bank(
        corpus, doc_id, expected_id, bank, statement_type):
    sample = read_text_sample(_pdf(corpus, doc_id))
    template = match_template(sample, bank=bank, statement_type=statement_type)
    assert template is not None
    assert template.id == expected_id


# ===========================================================================
# UnsupportedStatementError contract and the four parser_integration sites
# ===========================================================================

class _FakePage:
    def __init__(self, text):
        self._text = text

    def extract_text(self):
        return self._text


class _FakePdf:
    def __init__(self, text):
        self.pages = [_FakePage(text)]

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _LedgerDouble:
    def apply_category_rules(self, description):
        return None


def test_unsupported_statement_error_is_a_value_error_and_four_sites_unchanged(
        monkeypatch):
    assert issubclass(UnsupportedStatementError, ValueError)

    def fake_open(text):
        monkeypatch.setattr(
            parser_integration.pdfplumber, "open",
            lambda *args, **kwargs: _FakePdf(text))

    cases = [
        # (text, kwargs, expected message)
        ("Hello world, nothing relevant here.", {},
         "Unable to detect bank. Please choose the bank manually."),
        ("CIBC", {},
         "Unable to detect statement type. "
         "Please choose Bank Account or Credit Card manually."),
        ("CIBC", {"bank": "cibc", "statement_type": "bank"},
         "CIBC bank statement parser not implemented yet."),
        ("Some statement text", {"bank": "rbc", "statement_type": "bank"},
         "Unsupported bank: rbc"),
    ]
    for text, kwargs, expected in cases:
        fake_open(text)
        with pytest.raises(UnsupportedStatementError) as caught:
            parser_integration.parse_statement_to_transactions(
                "x.pdf", _LedgerDouble(), **kwargs)
        assert str(caught.value) == expected
        assert caught.value.code == "UNSUPPORTED_FORMAT"
        assert isinstance(caught.value, ValueError)


# ===========================================================================
# producer identity and the deterministic source's identity contract
# ===========================================================================

def test_deterministic_row_source_producer_name_and_identity():
    row = _fake_row("IDENTITY ROW")
    rows_object = [row]
    diagnostics_object = {"skipped_lines": [], "balance_mismatches": [],
                          "oracle": "none", "rows_on_document": None}

    def parser(path, ledger, bank=None, statement_type="auto"):
        return rows_object, diagnostics_object

    source = DeterministicRowSource(parser=parser)
    assert source.producer_name == "deterministic"
    rows, diagnostics = source.parse("x.pdf", _NoRules(), bank="cibc",
                                     statement_type="credit_card")
    # The parser's objects are returned unchanged (identity, no copy).
    assert rows is rows_object
    assert diagnostics is diagnostics_object
    assert "producer" not in diagnostics_object


def test_auto_row_source_copies_the_deterministic_diagnostics_before_stamping(
        corpus):
    row = _fake_row("COPY ROW")
    rows_object = [row]
    diagnostics_object = {"skipped_lines": [], "balance_mismatches": [],
                          "oracle": "none", "rows_on_document": None}

    def parser(path, ledger, bank=None, statement_type="auto"):
        return rows_object, diagnostics_object

    rows, diagnostics = AutoRowSource(parser=parser).parse(
        _pdf(corpus, "cibc_credit_clean"), _NoRules(), bank="cibc",
        statement_type="credit_card")
    assert rows is rows_object
    assert diagnostics is not diagnostics_object
    # The parser's dict was not mutated; the copy carries the producer.
    assert "producer" not in diagnostics_object
    assert diagnostics["producer"] == "deterministic"
    assert diagnostics["oracle"] == "none"


def test_worksheet_records_the_producer_for_deterministic_and_auto(corpus, tmp_path):
    row = _fake_row("FAKE ROW")
    for source, expected in (
        (DeterministicRowSource(parser=lambda *a, **k: ([dict(row)], {
            "skipped_lines": [], "balance_mismatches": [], "oracle": "none"})),
         "deterministic"),
        (AutoRowSource(parser=lambda *a, **k: ([dict(row)], {
            "skipped_lines": [], "balance_mismatches": [], "oracle": "none"})),
         "deterministic"),
    ):
        gl = _ledger(tmp_path, "producer", "CAD")
        try:
            data = prepare_worksheet(
                [_pdf(corpus, "cibc_credit_clean")], gl, row_source=source,
                bank="cibc", statement_type="credit_card")
        finally:
            gl.close()
        assert data.files[0].producer == expected
        assert data.files[0].failure_code is None
        assert [staged.state for staged in data.rows] == [UNVERIFIED]


# ===========================================================================
# scope: 2b-2 switches the app default to the automatic chain
# ===========================================================================

def test_pdf_worksheet_thread_default_row_source_is_auto():
    thread = pdf_import.PdfWorksheetThread([], None)
    assert isinstance(thread.row_source, AutoRowSource)
    assert thread.row_source.producer_name == "auto"
    assert not isinstance(thread.row_source, DeterministicRowSource)
    assert not isinstance(thread.row_source, TemplateRowSource)
    assert not isinstance(thread.row_source, PositionalRowSource)
    # The compatibility thread and the default factory stay deterministic.
    compatibility = pdf_import.PDFImportThread([], None)
    assert isinstance(compatibility.row_source, DeterministicRowSource)
    default = pdf_import._default_row_source()
    assert isinstance(default, DeterministicRowSource)
    assert default.producer_name == "deterministic"


def test_auto_default_keeps_the_late_bound_parser_seam(monkeypatch):
    thread = pdf_import.PdfWorksheetThread([], None)
    calls = []

    def patched(path, ledger, bank=None, statement_type="auto"):
        calls.append((path, bank, statement_type))
        return ([{"description": "PATCHED"}], {"oracle": "none",
                                               "rows_on_document": None,
                                               "skipped_lines": [],
                                               "balance_mismatches": []})

    monkeypatch.setattr(pdf_import, "parse_statement_to_transactions", patched)
    rows, diagnostics = thread.row_source.parse(
        "x.pdf", None, bank="cibc", statement_type="credit_card")
    assert calls == [("x.pdf", "cibc", "credit_card")]
    assert rows == [{"description": "PATCHED"}]
    # AutoRowSource copies the parser's diagnostics and stamps the producer.
    assert diagnostics["producer"] == "deterministic"


# ===========================================================================
# 2b-2 app-default path: PdfWorksheetThread default -> prepare_worksheet
# ===========================================================================

def _run_default_thread(files, gl, *, bank=None, statement_type="auto"):
    """Run ``PdfWorksheetThread`` with its default (AutoRowSource) row source."""
    thread = pdf_import.PdfWorksheetThread(
        [str(path) for path in files], gl, bank=bank,
        statement_type=statement_type)
    out = {"finished": [], "errors": [], "progress": []}
    thread.progress_signal.connect(
        lambda percent, message: out["progress"].append((percent, message)))
    thread.finished_signal.connect(
        lambda data: out["finished"].append(data))
    thread.error_signal.connect(lambda message: out["errors"].append(message))
    thread.run()
    return out


def _run_default_doc(corpus, doc_id, gl, *, bank=None, statement_type="auto"):
    """One synthetic PDF through the default thread; returns its WorksheetData."""
    out = _run_default_thread(
        [_pdf(corpus, doc_id)], gl, bank=bank, statement_type=statement_type)
    assert out["errors"] == [], out["errors"]
    assert len(out["finished"]) == 1
    return out["finished"][0]


def _default_data(corpus, doc_id, tmp_path, *, bank=None,
                  statement_type="auto", currency=None):
    doc = _doc(corpus, doc_id)
    gl = _ledger(tmp_path, f"default_{doc_id}", currency or doc.currency)
    try:
        return _run_default_doc(
            corpus, doc_id, gl, bank=bank, statement_type=statement_type)
    finally:
        gl.close()


def _posted_lines(tx):
    return [(line.account_name, line.dr, line.cr) for line in tx.lines]


def test_app_default_generic_bank_is_template_ready_and_posts_cuj3(
        corpus, tmp_path):
    """CUJ 3: generic bank through the default -> Ready, coverage, census,
    checked by default, one transaction per row; re-import is Already imported."""
    gl = _ledger(tmp_path, "app_generic_bank", "CAD")
    try:
        data = _run_default_doc(corpus, "generic_bank_columns", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.error is None
        assert record.producer == "template:generic_bank_columns"
        assert record.oracle == "balance_chain"
        assert record.declared_total is None
        assert record.rows_total is None
        assert record.statement_total_ok is None
        assert record.rows_parsed == 4
        assert record.rows_on_document == 4
        assert record.shortfall == 0
        assert [row.state for row in data.rows] == [READY] * 4
        assert all(row.tx["balance_check"] == "ok" for row in data.rows)
        assert [row.tx["description"] for row in data.rows] == [
            "COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT", "TRANSIT PASS"]
        assert coverage_text(data) == "Balance check passed for all 4 rows."
        assert census_text(data) == "4 of 4 rows on the document were read."
        assert default_selected_keys(data) == ["0:0", "0:1", "0:2", "0:3"]
        assert postable_keys(data) == ["0:0", "0:1", "0:2", "0:3"]
        assert gl.transactions == [], "prepare wrote to the ledger"

        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (4, 4, [])
        assert [tx.description for tx in gl.transactions] == [
            "COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT", "TRANSIT PASS"]
        assert [_posted_lines(tx) for tx in gl.transactions] == [
            [("Uncategorized Expense", D("20.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("20.00"))],
            [("Uncategorized Expense", D("45.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("45.00"))],
            [("Checking Account", D("30.00"), D("0.00")),
             ("Uncategorized Income", D("0.00"), D("30.00"))],
            [("Uncategorized Expense", D("15.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("15.00"))],
        ]

        # Re-importing the same PDF: the posted rows are matched by the
        # statement id (once reconciled, so the duplicate matcher steps aside,
        # as in the Slice 1 re-import test) and nothing posts again.
        for tx in gl.transactions:
            gl.mark_reconciled(tx.id, True)
        again = _run_default_doc(corpus, "generic_bank_columns", gl)
        assert [row.state for row in again.rows] == [ALREADY_IMPORTED] * 4
        assert [row.imported_id for row in again.rows] == [
            row.imported_id for row in data.rows]
        assert default_selected_keys(again) == []
        assert postable_keys(again) == []
        repost = post_worksheet_rows(again, default_selected_keys(again), gl)
        assert (repost.accepted, repost.imported, repost.refused) == (0, 0, [])
        assert len(gl.transactions) == 4
    finally:
        gl.close()


def test_app_default_clean_cibc_and_tangerine_stay_deterministic_cuj9(
        corpus, tmp_path):
    """CUJ 9: clean CIBC/Tangerine keep the deterministic producer and states."""
    cibc = _default_data(corpus, "cibc_credit_clean", tmp_path)
    record = cibc.files[0]
    assert record.failure_code is None
    assert record.error is None
    assert record.producer == "deterministic"
    assert record.oracle == "none"
    assert record.rows_on_document is None
    assert [row.state for row in cibc.rows] == [UNVERIFIED] * 3
    assert [row.tx["description"] for row in cibc.rows] == [
        "COFFEE", "GROCERY", "TRANSIT"]
    assert [row.tx["contra_account"] for row in cibc.rows] == ["Credit Card"] * 3
    assert coverage_text(cibc) == NO_INDEPENDENT_CHECK
    assert census_text(cibc) == "Completeness cannot be checked for this format."
    assert default_selected_keys(cibc) == ["0:0", "0:1", "0:2"]

    bank = _default_data(corpus, "tangerine_bank_clean", tmp_path)
    record = bank.files[0]
    assert record.failure_code is None
    assert record.error is None
    assert record.producer == "deterministic"
    assert record.oracle == "balance_chain"
    assert record.rows_on_document == 3
    assert record.shortfall == 0
    assert [row.state for row in bank.rows] == [READY] * 3
    assert [row.tx["description"] for row in bank.rows] == [
        "COFFEE SHOP", "BILL PAYMENT", "PAYROLL DEPOSIT"]
    assert [row.tx["amount"] for row in bank.rows] == [
        D("-20.00"), D("-45.00"), D("30.00")]
    assert coverage_text(bank) == "Balance check passed for all 3 rows."
    assert census_text(bank) == "3 of 3 rows on the document were read."
    assert default_selected_keys(bank) == ["0:0", "0:1", "0:2"]


@pytest.mark.parametrize(
    "bank, statement_type",
    [(None, "auto"), ("cibc", "auto")],
    ids=["auto_detect", "cibc_preselected"],
)
def test_app_default_wrapped_cibc_joins_the_continuation_cuj8(
        corpus, tmp_path, bank, statement_type):
    """CUJ 8: the skipped continuation escalates to the CIBC template; the
    joined description is staged, under Auto Detect and with CIBC selected."""
    data = _default_data(
        corpus, "cibc_credit_wrapped", tmp_path, bank=bank,
        statement_type=statement_type)
    record = data.files[0]
    assert record.failure_code is None
    assert record.error is None
    assert record.producer == "template:cibc_credit_card"
    assert record.oracle == "none"
    assert data.skipped_lines == []
    assert record.lines_skipped == 0
    assert record.rows_on_document == 3
    assert record.shortfall == 0
    assert [row.tx["description"] for row in data.rows] == [
        "COFFEE", "AMAZON ORDER 5678", "TRANSIT"]
    assert "AMAZON ORDER 5678" in [row.tx["description"] for row in data.rows]
    assert [row.state for row in data.rows] == [UNVERIFIED] * 3
    assert all(row.reasons == () for row in data.rows)
    assert coverage_text(data) == NO_INDEPENDENT_CHECK
    assert census_text(data) == "3 of 3 rows on the document were read."
    assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]


def test_app_default_tangerine_credit_total_matches_and_posts_cuj4(
        corpus, tmp_path):
    """CUJ 4: template rows with a matching statement total stay Unverified,
    the matched coverage sentence shows, and each charge posts as an outflow."""
    gl = _ledger(tmp_path, "app_tangerine_credit", "CAD")
    try:
        data = _run_default_doc(corpus, "tangerine_credit_total", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.error is None
        assert record.producer == "template:tangerine_credit_card"
        assert record.oracle == "statement_total"
        assert record.declared_total == D("120.00")
        assert record.rows_total == D("120.00")
        assert record.statement_total_ok is True
        assert record.rows_on_document == 3
        assert record.shortfall == 0
        assert [row.state for row in data.rows] == [UNVERIFIED] * 3
        assert all(row.state != READY for row in data.rows)
        assert [row.tx["description"] for row in data.rows] == [
            "COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"]
        assert [row.tx["amount"] for row in data.rows] == [
            D("20.00"), D("30.00"), D("70.00")]
        assert [row.tx["direction"] for row in data.rows] == ["outflow"] * 3
        assert [row.tx["contra_account"] for row in data.rows] == [
            "Credit Card"] * 3
        assert coverage_text(data) == TOTAL_MATCHED_COVERAGE
        assert census_text(data) == "3 of 3 rows on the document were read."
        assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]
        assert postable_keys(data) == ["0:0", "0:1", "0:2"]
        assert gl.transactions == []

        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (3, 3, [])
        assert [tx.description for tx in gl.transactions] == [
            "COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"]
        assert [_posted_lines(tx) for tx in gl.transactions] == [
            [("Uncategorized Expense", D("20.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("20.00"))],
            [("Uncategorized Expense", D("30.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("30.00"))],
            [("Uncategorized Expense", D("70.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("70.00"))],
        ]
    finally:
        gl.close()


def test_app_default_credit_card_total_mismatch_blocks_the_file_cuj5(
        corpus, tmp_path):
    """CUJ 5: a mismatched printed total makes every postable row Cannot post,
    nothing is checked, the primary action is Done and nothing posts; fixing
    the mis-read row restores Unverified and the matched coverage sentence."""
    gl = _ledger(tmp_path, "app_total_mismatch", "CAD")
    try:
        data = _run_default_doc(corpus, "generic_credit_card_mismatch", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.error is None
        assert record.producer == "template:generic_credit_card_columns"
        assert record.oracle == "statement_total"
        assert record.declared_total == D("121.00")
        assert record.rows_total == D("120.00")
        assert record.statement_total_ok is False
        assert [row.state for row in data.rows] == [REJECTED] * 3
        assert all(row.reasons == (TOTAL_121,) for row in data.rows)
        assert all(row.total_rejected is True for row in data.rows)
        assert coverage_text(data) == TOTAL_MISMATCH_COVERAGE
        assert census_text(data) == "3 of 3 rows on the document were read."
        assert default_selected_keys(data) == []
        assert postable_keys(data) == []
        assert primary_action(data, default_selected_keys(data)) == ("done", [])

        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (0, 0, [])
        assert gl.transactions == []

        # Edit the mis-read TRANSIT PASS row from 70.00 to 71.00 so the rows
        # sum to the printed 121.00: the same amount-edit helper and recompute
        # the dialog runs make the rows Unverified and checked by default.
        transit = data.rows[2]
        edited = apply_amount_edit(transit.tx, "71.00")
        assert edited["amount"] == D("71.00")
        state, reasons = validate_after_edit(edited, gl, record)
        assert (state, reasons) == (UNVERIFIED, ())
        transit.tx = edited
        transit.state = state
        transit.reasons = reasons
        transit.edited = True
        assert recompute_statement_total(data, 0) is True
        assert record.rows_total == D("121.00")
        assert record.statement_total_ok is True
        assert [row.state for row in data.rows] == [UNVERIFIED] * 3
        assert all(row.total_rejected is False for row in data.rows)
        assert coverage_text(data) == TOTAL_MATCHED_COVERAGE
        assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]

        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (3, 3, [])
        assert [tx.description for tx in gl.transactions] == [
            "COFFEE SHOP", "GROCERY STORE", "TRANSIT PASS"]
        assert _posted_lines(gl.transactions[2]) == [
            ("Uncategorized Expense", D("71.00"), D("0.00")),
            ("Credit Card", D("0.00"), D("71.00"))]
    finally:
        gl.close()


def test_app_default_headerless_abstains_with_one_file_error_cuj6(
        corpus, tmp_path):
    """CUJ 6: an unresolved layout is one file error with the canonical copy
    and zero staged rows."""
    data = _default_data(corpus, "headerless_ambiguous", tmp_path)
    assert data.files and len(data.files) == 1
    record = data.files[0]
    assert record.failure_code == "LAYOUT_UNRESOLVED"
    assert record.error == (
        "Unrecognised statement layout. The PDF was not imported.")
    assert record.error == LAYOUT_UNRESOLVED_MESSAGE
    assert record.rows_parsed == 0
    assert record.producer is None
    assert data.rows == []
    assert data.skipped_lines == []
    assert coverage_text(data) == ""
    assert census_text(data) == ""
    assert default_selected_keys(data) == []
    assert postable_keys(data) == []
    assert primary_action(data, []) == (None, [])


def test_app_default_headerless_does_not_block_the_other_files_cuj6(
        corpus, tmp_path):
    """CUJ 6: in a multi-file run only the unresolved file errors; the other
    file is staged, checked and posted normally."""
    gl = _ledger(tmp_path, "app_headerless_mixed", "CAD")
    try:
        out = _run_default_thread(
            [_pdf(corpus, "headerless_ambiguous"),
             _pdf(corpus, "generic_bank_columns")], gl)
        assert out["errors"] == []
        assert len(out["finished"]) == 1
        data = out["finished"][0]
        assert len(data.files) == 2
        bad, good = data.files
        assert bad.file_name == "headerless_ambiguous.pdf"
        assert bad.failure_code == "LAYOUT_UNRESOLVED"
        assert bad.error == LAYOUT_UNRESOLVED_MESSAGE
        assert bad.rows_parsed == 0
        assert [row for row in data.rows if row.file_index == 0] == []

        assert good.file_name == "generic_bank_columns.pdf"
        assert good.failure_code is None
        assert good.error is None
        assert good.producer == "template:generic_bank_columns"
        assert [row.state for row in data.rows] == [READY] * 4
        assert all(row.file_index == 1 for row in data.rows)
        assert [row.tx["description"] for row in data.rows] == [
            "COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT", "TRANSIT PASS"]
        # Mixed oracles: no aggregate line; per-file coverage/census clauses.
        assert coverage_text(data) == (
            "headerless_ambiguous.pdf: no independent balance check\n"
            "generic_bank_columns.pdf: balance check passed for all 4 rows")
        assert census_text(data) == (
            "headerless_ambiguous.pdf: completeness cannot be checked "
            "\u2014 Unrecognised statement layout. The PDF was not imported.\n"
            "generic_bank_columns.pdf: 4 of 4 rows read")
        assert default_selected_keys(data) == ["1:0", "1:1", "1:2", "1:3"]

        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (4, 4, [])
        assert [tx.description for tx in gl.transactions] == [
            "COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT", "TRANSIT PASS"]
    finally:
        gl.close()


def test_app_default_scanned_pdf_reports_no_text_layer_cuj7(corpus, tmp_path):
    """CUJ 7: image-only PDF -> canonical NO_TEXT_LAYER message, no rows."""
    data = _default_data(corpus, "scanned_empty", tmp_path)
    assert len(data.files) == 1
    record = data.files[0]
    assert record.failure_code == "NO_TEXT_LAYER"
    assert record.error == (
        "This PDF has no readable text; it may be a scanned image. "
        "Nothing was imported.")
    assert record.error == NO_TEXT_LAYER_MESSAGE
    assert record.rows_parsed == 0
    assert data.rows == []
    assert data.skipped_lines == []
    assert coverage_text(data) == ""
    assert census_text(data) == ""
    assert default_selected_keys(data) == []
    assert postable_keys(data) == []


def test_app_default_cad_ledger_eur_statement_refused_by_currency_guard_cuj11(
        corpus, tmp_path):
    """CUJ 11: the EUR statement resolves through the chain, but against a
    CAD-base ledger every row is Cannot post with the currency-guard reason;
    coverage/census show the rows were read and nothing can be posted."""
    gl = _ledger(tmp_path, "app_eur_on_cad", "CAD")
    try:
        data = _run_default_doc(corpus, "european_comma_bank", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.error is None
        assert record.producer == "template:european_comma_bank"
        assert record.oracle == "balance_chain"
        assert record.rows_parsed == 4
        assert record.rows_on_document == 4
        assert record.shortfall == 0
        assert [row.state for row in data.rows] == [REJECTED] * 4
        assert all(row.reasons == (GUARD_EUR_CAD,) for row in data.rows)
        assert all(row.total_rejected is False for row in data.rows)
        assert all(row.tx["statement_currency"] == "EUR" for row in data.rows)
        assert all(row.tx["balance_check"] == "ok" for row in data.rows)
        assert coverage_text(data) == "Balance check passed for 0 of 4 rows."
        assert census_text(data) == "4 of 4 rows on the document were read."
        assert default_selected_keys(data) == []
        assert postable_keys(data) == []
        assert primary_action(data, default_selected_keys(data)) == ("done", [])

        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (0, 0, [])
        assert gl.transactions == []
    finally:
        gl.close()

    # The same default path against a EUR-base ledger keeps the rows Ready.
    gl_eur = _ledger(tmp_path, "app_eur_on_eur", "EUR")
    try:
        eur = _run_default_doc(corpus, "european_comma_bank", gl_eur)
        record = eur.files[0]
        assert record.failure_code is None
        assert record.producer == "template:european_comma_bank"
        assert [row.state for row in eur.rows] == [READY] * 4
        assert all(row.tx["statement_currency"] == "EUR" for row in eur.rows)
        assert coverage_text(eur) == "Balance check passed for all 4 rows."
        assert census_text(eur) == "4 of 4 rows on the document were read."
        assert default_selected_keys(eur) == ["0:0", "0:1", "0:2", "0:3"]
    finally:
        gl_eur.close()


def test_app_default_parser_runtime_error_fails_the_file_without_fallback(
        corpus, tmp_path, monkeypatch):
    """A non-unsupported parser exception propagates through AutoRowSource and
    fails the file (PARSE_ERROR); the template/positional fallback must not
    run, so no rows reach the worksheet."""
    def exploding(path, ledger, bank=None, statement_type="auto"):
        raise RuntimeError("statement parser exploded")

    monkeypatch.setattr(pdf_import, "parse_statement_to_transactions", exploding)
    gl = _ledger(tmp_path, "app_parser_exploded", "CAD")
    try:
        out = _run_default_thread(
            [_pdf(corpus, "generic_bank_columns")], gl)
        assert out["errors"] == []
        assert len(out["finished"]) == 1
        data = out["finished"][0]
        assert len(data.files) == 1
        record = data.files[0]
        assert record.failure_code == "PARSE_ERROR"
        assert record.error == "statement parser exploded"
        assert record.rows_parsed == 0
        assert record.producer is None
        assert data.rows == []
        # The generic bank template would have produced 4 rows if the chain
        # had fallen back after the parser exception.
        assert coverage_text(data) == ""
        assert census_text(data) == ""
        assert default_selected_keys(data) == []
        assert postable_keys(data) == []
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (0, 0, [])
    finally:
        gl.close()


# ===========================================================================
# Local AI Slice 3b: PdfWorksheetThread wiring, stage messages and the
# app path with the local model enabled (CUJ 4-11 + 16-document regression)
# ===========================================================================

FAKE_RUNTIME = Path(__file__).resolve().parent / "fake_model_runtime.py"


def _fake_model_env(tmp_path, monkeypatch, *, name="fake", mode="normal",
                    runtime=None, command_extra=(), command=None,
                    log_name="fake.log"):
    """A fake local-model environment for the app path.

    Mirrors ``test_statement_challenge._fake_env``: the fake config, weights
    and manifest live under ``tmp_path`` while ``config.PROJECT_ROOT`` is
    monkeypatched to ``tmp_path/<name>_fake_project``, so they resolve outside
    the project root the in-repo guard checks (the pytest TMP/TEMP is
    ``_gate_tmp/s1tmp``, inside the checkout).  ``config.LOCAL_AI_CONFIG_PATH``
    is pointed at the fake config so the default ``PdfWorksheetThread`` builds
    the model source; tests that want no model config simply do not call this
    helper (the autouse conftest fixture keeps the default path non-existent).
    """
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    fake_root = base / "fake_project"
    fake_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "PROJECT_ROOT", fake_root)
    weights = base / "weights.gguf"
    weights.write_bytes(b"fake model weights " * 64)
    sha = hashlib.sha256(weights.read_bytes()).hexdigest()
    manifest = {
        "id": "fake-model",
        "family": "fake",
        "revision": "fake/model@0000000",
        "quantisation": "Q4_K_M",
        "sha256": sha,
        "size_bytes": weights.stat().st_size,
        "license_spdx": "Apache-2.0",
        "commercial_ok": True,
        "context_tokens": 24096,
    }
    manifest_path = base / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    log = base / log_name
    if callable(command):
        command = command(log)
    if command is None:
        command = [
            sys.executable, str(FAKE_RUNTIME), "--host", "{host}",
            "--port", "{port}", "--weights", "{weights}", "--mode", mode,
            "--log", str(log),
        ] + list(command_extra)
    runtime_data = {"command": command}
    if runtime:
        runtime_data.update(runtime)
    data = {
        "enabled": True,
        "runtime": runtime_data,
        "weights": {"path": str(weights), "manifest": str(manifest_path)},
    }
    cfg_path = base / "local_ai.json"
    cfg_path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", cfg_path)
    return SimpleNamespace(
        cfg_path=cfg_path, weights=weights, manifest=manifest_path,
        sha=sha, log=log, fake_root=fake_root, base=base)


def _log_events(path):
    path = Path(path)
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except ValueError:
            continue  # a child may be mid-write when the test reads the log
    return events


def _serve_events(env):
    return [event for event in _log_events(env.log)
            if event.get("event") == "serve"]


def _chat_events(env):
    return [event for event in _log_events(env.log)
            if event.get("event") == "chat"]


def _pid_alive(pid):
    if not pid:
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    handle = kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle(handle)


def _wait_until(predicate, timeout=15.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def _run_thread(thread):
    """Run a worker synchronously in this thread and collect its signals."""
    out = {"finished": [], "errors": [], "progress": []}
    thread.progress_signal.connect(
        lambda percent, message: out["progress"].append((percent, message)))
    thread.finished_signal.connect(lambda data: out["finished"].append(data))
    thread.error_signal.connect(lambda message: out["errors"].append(message))
    thread.run()
    return out


def _run_model_thread(files, gl, *, bank=None, statement_type="auto"):
    """The default ``PdfWorksheetThread`` (model source built from config)."""
    thread = pdf_import.PdfWorksheetThread(
        [str(path) for path in files], gl, bank=bank,
        statement_type=statement_type)
    return _run_thread(thread)


def _run_model_doc(corpus, doc_id, gl, *, bank=None, statement_type="auto"):
    out = _run_model_thread(
        [_pdf(corpus, doc_id)], gl, bank=bank,
        statement_type=statement_type)
    assert out["errors"] == [], out["errors"]
    assert len(out["finished"]) == 1
    return out["finished"][0]


def _model_data(corpus, doc_id, tmp_path, *, bank=None, statement_type="auto",
                currency=None, name=None):
    doc = _doc(corpus, doc_id)
    gl = _ledger(tmp_path, name or f"model_{doc_id}", currency or doc.currency)
    try:
        return _run_model_doc(
            corpus, doc_id, gl, bank=bank, statement_type=statement_type)
    finally:
        gl.close()


@pytest.fixture(scope="session")
def challenge_corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("challenge_app_corpus")
    generate_challenge_corpus(root)
    return load_corpus(root)


# ---------------------------------------------------------------------------
# thread wiring: the default row source, config isolation and close/cancel
# ---------------------------------------------------------------------------

def test_thread_default_row_source_has_no_model_source_without_a_config():
    """No config (the conftest isolation fixture points the default path at a
    non-existent temp file): the thread is exactly the 2b-2 automatic chain."""
    thread = pdf_import.PdfWorksheetThread([], None)
    assert isinstance(thread.row_source, AutoRowSource)
    assert thread.row_source._model_source is None
    assert thread.row_source.producer_name == "auto"
    assert thread._last_fraction == 0.0
    assert build_model_row_source() is None


def test_thread_default_row_source_builds_the_model_source_when_a_config_is_present(
        tmp_path, monkeypatch):
    env = _fake_model_env(tmp_path, monkeypatch)
    assert env.cfg_path.is_file()
    thread = pdf_import.PdfWorksheetThread([], None)
    assert isinstance(thread.row_source, AutoRowSource)
    model_source = thread.row_source._model_source
    assert isinstance(model_source, ModelRowSource)
    assert model_source._config is not None
    assert model_source._config.weights_path == env.weights
    assert callable(model_source._cancel)
    assert callable(model_source._notify)
    # The cancel callable reads the thread's flag (request_cancel unchanged).
    assert model_source._cancel() is False
    thread.request_cancel()
    assert model_source._cancel() is True


# ---------------------------------------------------------------------------
# stage messages on the existing progress signal (D17)
# ---------------------------------------------------------------------------

def test_thread_stage_messages_arrive_on_the_existing_signal_at_the_pinned_points(
        tmp_path, monkeypatch, corpus, challenge_corpus):
    """``Checking…`` (parse), ``Reading <file>…`` (extract_with_model before the
    request) and ``Loading…`` (start, only when the lazy child runs) arrive on
    the existing progress signal at the thread's current per-file fraction.

    The model-needing file is the second of two files, so its stage messages
    must be frozen at 50 % (the per-file fraction, not 0 % or the end 100 %).
    """
    env = _fake_model_env(tmp_path, monkeypatch, name="stage")
    gl = _ledger(tmp_path, "stage_messages", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(corpus, "cibc_credit_clean"),
             _pdf(challenge_corpus, "challenge_headerless_bank")], gl)
        assert isinstance(thread.row_source._model_source, ModelRowSource)
        out = _run_thread(thread)
    finally:
        gl.close()
    assert out["errors"] == []
    assert len(out["finished"]) == 1
    reading = "Reading challenge_headerless_bank.pdf with the local model…"
    assert out["progress"] == [
        (0, "Parsing cibc_credit_clean.pdf..."),
        (50, "Parsing challenge_headerless_bank.pdf..."),
        (50, "Checking local model…"),
        (50, reading),
        (50, "Loading local model…"),
        (100, "Import complete."),
    ]
    messages = [message for _percent, message in out["progress"]]
    # The pinned emission points: Checking in ModelRowSource.parse before the
    # start; Reading in extract_with_model before the request; Loading in
    # ModelRuntime.start when the lazy child actually runs (chat calls start on
    # the first request, so Reading precedes Loading on the first model file).
    assert messages.index("Checking local model…") < messages.index(
        "Loading local model…")
    assert messages.index(reading) < messages.index("Loading local model…")
    assert thread._last_fraction == 1.0
    data = out["finished"][0]
    assert [record.producer for record in data.files] == [
        "deterministic", "model"]
    assert [row.state for row in data.rows] == [UNVERIFIED] * 3 + [READY] * 6
    assert [event["event"] for event in _log_events(env.log)] == [
        "serve", "models", "chat"]
    assert _chat_events(env)[0]["lines"] == 11
    serve = _serve_events(env)
    assert len(serve) == 1
    assert not _pid_alive(serve[0]["pid"]), "child survived the run"


def test_thread_stage_messages_reuse_the_child_for_a_second_model_file(
        tmp_path, monkeypatch, challenge_corpus):
    """One child for both files: the first model file emits Checking, Reading
    and Loading; the second only Reading (the runtime is already ready)."""
    env = _fake_model_env(tmp_path, monkeypatch, name="stage_two")
    gl = _ledger(tmp_path, "stage_two", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank"),
             _pdf(challenge_corpus, "challenge_odd_headers")], gl)
        out = _run_thread(thread)
    finally:
        gl.close()
    assert out["errors"] == []
    assert [message for _percent, message in out["progress"]] == [
        "Parsing challenge_headerless_bank.pdf...",
        "Checking local model…",
        "Reading challenge_headerless_bank.pdf with the local model…",
        "Loading local model…",
        "Parsing challenge_odd_headers.pdf...",
        "Reading challenge_odd_headers.pdf with the local model…",
        "Import complete.",
    ]
    assert [percent for percent, _message in out["progress"]] == [
        0, 0, 0, 0, 50, 50, 100]
    messages = [message for _percent, message in out["progress"]]
    assert messages.count("Checking local model…") == 1
    assert messages.count("Loading local model…") == 1
    assert messages.count(
        "Reading challenge_odd_headers.pdf with the local model…") == 1
    data = out["finished"][0]
    assert [record.producer for record in data.files] == ["model", "model"]
    assert [record.oracle for record in data.files] == [
        "balance_chain", "balance_chain"]
    assert [row.state for row in data.rows] == [READY] * 12
    # One child reused for both files.
    assert len(_serve_events(env)) == 1
    assert len(_chat_events(env)) == 2
    assert all(not _pid_alive(event["pid"]) for event in _serve_events(env))


# ---------------------------------------------------------------------------
# cancel and close (D9/D17)
# ---------------------------------------------------------------------------

def test_thread_cancel_during_a_model_read_kills_the_child_within_the_poll_and_stops_the_run(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 7: cancel while ``Reading <file> with the local model…``: the child
    is killed within the ~0.3 s budget (measured ~0.25 s: the 0.2 s cancel poll
    plus the kill), the in-flight file gets one ``MODEL_CANCELLED`` message and
    zero rows, the run stops before the next file, and nothing is posted."""
    env = _fake_model_env(
        tmp_path, monkeypatch, name="cancel", mode="slow",
        command_extra=["--delay", "10"], runtime={"request_timeout_s": 30})
    gl = _ledger(tmp_path, "cancel", "CAD")
    timing = {}

    def watcher():
        seen = _wait_until(lambda: _chat_events(env), timeout=30)
        serve = _serve_events(env)
        if not seen or not serve:
            timing["error"] = "the model request never reached the fake child"
            return
        pid = serve[-1]["pid"]
        timing["pid"] = pid
        timing["alive_before_cancel"] = _pid_alive(pid)
        timing["cancelled_at"] = time.monotonic()
        thread.request_cancel()
        _wait_until(lambda: not _pid_alive(pid), timeout=10, interval=0.02)
        timing["dead_at"] = time.monotonic()

    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank"),
             _pdf(challenge_corpus, "challenge_odd_headers")], gl)
        watcher_thread = threading.Thread(target=watcher, daemon=True)
        watcher_thread.start()
        out = _run_thread(thread)
        watcher_thread.join(timeout=30)
    finally:
        gl.close()
    assert "error" not in timing, timing.get("error")
    assert timing["alive_before_cancel"] is True
    elapsed = timing["dead_at"] - timing["cancelled_at"]
    assert elapsed < 0.6, f"cancel took {elapsed:.3f}s to kill the child"
    assert out["errors"] == []
    assert len(out["finished"]) == 1
    data = out["finished"][0]
    assert data.cancelled is True
    # The run stopped: only the in-flight file is recorded; the second file was
    # never parsed (and never started a child).
    assert [record.file_name for record in data.files] == [
        "challenge_headerless_bank.pdf"]
    record = data.files[0]
    assert record.failure_code == "MODEL_CANCELLED"
    assert record.error == MODEL_MESSAGES["MODEL_CANCELLED"]
    assert record.rows_parsed == 0
    assert record.producer is None
    assert data.rows == []
    assert data.skipped_lines == []
    assert coverage_text(data) == ""
    assert census_text(data) == ""
    assert default_selected_keys(data) == []
    assert postable_keys(data) == []
    assert out["progress"][-1] == (100, "Import cancelled.")
    assert "Reading challenge_odd_headers.pdf with the local model…" not in [
        message for _percent, message in out["progress"]]
    assert len(_serve_events(env)) == 1
    assert not _pid_alive(timing["pid"]), "child survived the cancel"
    assert gl.transactions == []
    post = post_worksheet_rows(data, default_selected_keys(data), gl)
    assert (post.accepted, post.imported, post.refused) == (0, 0, [])


def test_thread_run_end_closes_the_model_source_and_kills_the_live_child(
        tmp_path, monkeypatch, challenge_corpus):
    env = _fake_model_env(tmp_path, monkeypatch, name="run_close")
    gl = _ledger(tmp_path, "run_close", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank")], gl)
        out = _run_thread(thread)
    finally:
        gl.close()
    assert out["errors"] == []
    data = out["finished"][0]
    assert data.files[0].producer == "model"
    serve = _serve_events(env)
    assert len(serve) == 1
    # The run's finally closed the row source: the child is dead and the model
    # source's runtime was reset.
    assert not _pid_alive(serve[0]["pid"]), "child survived the run"
    model_source = thread.row_source._model_source
    assert model_source._runtime is None
    assert model_source.last_diagnostics is not None


class _CloseTrackingSource:
    """A scripted row source that only records its ``close()`` calls."""

    def __init__(self):
        self.closed = 0

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        return [], {"skipped_lines": [], "balance_mismatches": [],
                    "oracle": "none", "rows_on_document": 0}

    def close(self):
        self.closed += 1


def test_thread_run_finally_closes_an_injected_row_source(
        tmp_path, monkeypatch):
    """``run()`` closes any row source that has a ``close()``, after a normal
    run and when ``prepare_worksheet`` raises."""
    gl = _ledger(tmp_path, "injected_close", "CAD")
    path = tmp_path / "statement.pdf"
    path.write_bytes(b"%PDF-1.4 close tracking")
    try:
        source = _CloseTrackingSource()
        out = _run_thread(pdf_import.PdfWorksheetThread(
            [str(path)], gl, row_source=source))
        assert out["errors"] == []
        assert len(out["finished"]) == 1
        assert source.closed == 1

        source = _CloseTrackingSource()
        thread = pdf_import.PdfWorksheetThread(
            [str(path)], gl, row_source=source)

        def explode(*args, **kwargs):
            raise RuntimeError("prepare exploded")

        monkeypatch.setattr(pdf_import, "prepare_worksheet", explode)
        out = _run_thread(thread)
        assert out["finished"] == []
        assert out["errors"] == ["prepare exploded"]
        assert source.closed == 1
    finally:
        gl.close()


def test_build_model_row_source_close_kills_a_live_child(
        tmp_path, monkeypatch, challenge_corpus):
    env = _fake_model_env(tmp_path, monkeypatch, name="direct_close")
    gl = _ledger(tmp_path, "direct_close", "CAD")
    source = build_model_row_source()
    assert isinstance(source, ModelRowSource)
    try:
        rows, diagnostics = source.parse(
            _pdf(challenge_corpus, "challenge_headerless_bank"), gl)
        assert len(rows) == 6
        assert diagnostics["producer"] == "model"
        serve = _serve_events(env)
        assert len(serve) == 1
        assert _pid_alive(serve[0]["pid"]), "the child should be live before close"
        source.close()
        assert not _pid_alive(serve[0]["pid"]), "close() left the child running"
        assert source._runtime is None
        assert source.last_diagnostics is not None
        # close() is idempotent.
        source.close()
    finally:
        source.close()
        gl.close()


# ---------------------------------------------------------------------------
# clean/scanned files never spawn the child (CUJ 5 / CUJ 9)
# ---------------------------------------------------------------------------

def test_thread_clean_and_scanned_files_never_spawn_a_child(
        tmp_path, monkeypatch, corpus):
    """A clean CIBC statement (deterministic), a scanned PDF (NO_TEXT_LAYER)
    and a template-covered generic bank never start the model child even though
    the thread carries a configured model source."""
    env = _fake_model_env(tmp_path, monkeypatch, name="no_spawn")
    assert env.cfg_path.is_file()
    gl = _ledger(tmp_path, "no_spawn", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(corpus, "cibc_credit_clean"),
             _pdf(corpus, "scanned_empty"),
             _pdf(corpus, "generic_bank_columns")], gl)
        assert isinstance(thread.row_source._model_source, ModelRowSource)
        out = _run_thread(thread)
    finally:
        gl.close()
    assert out["errors"] == []
    data = out["finished"][0]
    records = data.files
    assert [record.file_name for record in records] == [
        "cibc_credit_clean.pdf", "scanned_empty.pdf",
        "generic_bank_columns.pdf"]
    assert [record.producer for record in records] == [
        "deterministic", None, "template:generic_bank_columns"]
    assert [record.failure_code for record in records] == [
        None, "NO_TEXT_LAYER", None]
    assert records[1].error == NO_TEXT_LAYER_MESSAGE
    assert records[1].rows_parsed == 0
    assert [(row.file_index, row.state) for row in data.rows] == (
        [(0, UNVERIFIED)] * 3 + [(2, READY)] * 4)
    assert coverage_text(data) == (
        "cibc_credit_clean.pdf: no independent balance check\n"
        "scanned_empty.pdf: no independent balance check\n"
        "generic_bank_columns.pdf: balance check passed for all 4 rows")
    assert census_text(data) == (
        "cibc_credit_clean.pdf: completeness cannot be checked\n"
        "scanned_empty.pdf: completeness cannot be checked \u2014 "
        + NO_TEXT_LAYER_MESSAGE + "\n"
        "generic_bank_columns.pdf: 4 of 4 rows read")
    assert default_selected_keys(data) == [
        "0:0", "0:1", "0:2", "2:0", "2:1", "2:2", "2:3"]
    # No child was started and no request was sent: the fake log has no events
    # (the child writes it on spawn).
    assert _log_events(env.log) == []
    assert _serve_events(env) == []
    assert _chat_events(env) == []


# ---------------------------------------------------------------------------
# CUJ 4-8 app path with the fake runtime configured
# ---------------------------------------------------------------------------

#: Truth rows (description, signed amount, direction) for the challenge
#: documents the model reads in the app path (D2: the app parses the digits).
HEADERLESS_BANK_TRUTH = [
    ("COFFEE SHOP", "-20.00", "outflow"),
    ("GROCERY STORE", "-45.00", "outflow"),
    ("PAYROLL DEPOSIT", "30.00", "inflow"),
    ("TRANSIT PASS", "-15.00", "outflow"),
    ("BOOK STORE", "-25.00", "outflow"),
    ("REFUND", "40.00", "inflow"),
]
ODD_HEADERS_TRUTH = [
    ("COFFEE SHOP REF1042", "-20.00", "outflow"),
    ("GROCERY STORE REF1043", "-45.00", "outflow"),
    ("PAYROLL DEPOSIT REF1044", "30.00", "inflow"),
    ("TRANSIT PASS REF1045", "-15.00", "outflow"),
    ("BOOK STORE REF1046", "-25.00", "outflow"),
    ("REFUND REF1047", "40.00", "inflow"),
]
WRAPPED_CARD_TRUTH = [
    ("AMAZON ORDER 5678", "20.00", "outflow"),
    ("COFFEE SHOP 1234", "15.00", "outflow"),
    ("TRANSIT PASS 4321", "30.00", "outflow"),
    ("BOOKS STORE 8765", "25.00", "outflow"),
]
CR_DR_BANK_TRUTH = [
    ("COFFEE SHOP", "-20.00", "outflow"),
    ("REFUND", "45.00", "inflow"),
    ("TRANSIT PASS", "-15.00", "outflow"),
    ("BOOK STORE", "-30.00", "outflow"),
    ("INTEREST", "10.00", "inflow"),
]


def _assert_rows(data, truth):
    assert [row.tx["description"] for row in data.rows] == [
        entry[0] for entry in truth]
    assert [row.tx["amount"] for row in data.rows] == [
        D(entry[1]) for entry in truth]
    assert [row.tx["direction"] for row in data.rows] == [
        entry[2] for entry in truth]


def _overcap_corpus(tmp_path):
    """The separate one-document over-cap fixture (155 rows + a title): a
    headerless layout the geometry chain abstains on, over the 150-line cap."""
    rows = []
    body = []
    row_texts = []
    start = date(2025, 1, 1)
    for index in range(155):
        day = (start + timedelta(days=index)).isoformat()
        description = f"ROW {index:03d}"
        body.append({"date": day, "description": description, "amount": "1.00"})
        row_texts.append(f"{day} {description} 1.00")
        rows.append(bank_truth(day, description, "-1.00", None, "outflow"))
    spec = make_spec(
        id="overcap_rows", layout="headerless", bank=None,
        statement_type="bank", title=("Overcap Bank",), header=(),
        body=(tuple(body),), row_texts=tuple(row_texts), rows=tuple(rows),
        oracle="none",
    )
    root = tmp_path / "overcap_corpus"
    generate_corpus(root, [spec], "overcap_fixture_v1")
    return load_corpus(root)


def test_app_model_headerless_bank_reads_ready_rows_with_a_balance_chain_cuj4(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 4: Auto Detect on a headerless bank statement with the model
    configured -> model rows, Ready only because the balance chain verifies,
    coverage/census as today, one transaction per row."""
    env = _fake_model_env(tmp_path, monkeypatch, name="cuj4_bank")
    gl = _ledger(tmp_path, "cuj4_bank", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank")], gl)
        out = _run_thread(thread)
        assert out["errors"] == []
        assert len(out["finished"]) == 1
        data = out["finished"][0]
        record = data.files[0]
        assert record.failure_code is None
        assert record.error is None
        assert record.producer == "model"
        assert record.oracle == "balance_chain"
        assert record.declared_total is None
        assert record.rows_parsed == 6
        assert record.rows_on_document == 6
        assert record.shortfall == 0
        assert record.lines_skipped == 0
        assert data.skipped_lines == []
        assert data.balance_mismatches == []
        assert [row.state for row in data.rows] == [READY] * 6
        assert all(row.tx["balance_check"] == "ok" for row in data.rows)
        assert all(row.reasons == () for row in data.rows)
        _assert_rows(data, HEADERLESS_BANK_TRUTH)
        assert [row.tx["contra_account"] for row in data.rows] == [
            "Checking Account"] * 6
        assert coverage_text(data) == "Balance check passed for all 6 rows."
        assert census_text(data) == "6 of 6 rows on the document were read."
        assert default_selected_keys(data) == [f"0:{i}" for i in range(6)]
        assert postable_keys(data) == [f"0:{i}" for i in range(6)]
        assert gl.transactions == [], "prepare wrote to the ledger"

        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (6, 6, [])
        assert [tx.description for tx in gl.transactions] == [
            entry[0] for entry in HEADERLESS_BANK_TRUTH]
        assert [_posted_lines(tx) for tx in gl.transactions] == [
            [("Uncategorized Expense", D("20.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("20.00"))],
            [("Uncategorized Expense", D("45.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("45.00"))],
            [("Checking Account", D("30.00"), D("0.00")),
             ("Uncategorized Income", D("0.00"), D("30.00"))],
            [("Uncategorized Expense", D("15.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("15.00"))],
            [("Uncategorized Expense", D("25.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("25.00"))],
            [("Checking Account", D("40.00"), D("0.00")),
             ("Uncategorized Income", D("0.00"), D("40.00"))],
        ]
    finally:
        gl.close()
    # The child is killed when the run ends; no orphan is left behind.
    serve = _serve_events(env)
    assert len(serve) == 1
    assert not _pid_alive(serve[0]["pid"])


def test_app_model_odd_header_layout_resolves_model_rows_cuj4(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 4: the odd-headers layout (When/Narrative/Ref/Money/Running) no
    shipped template covers resolves through the model; the ref column is
    part of the app-derived description."""
    _fake_model_env(tmp_path, monkeypatch, name="cuj4_odd")
    gl = _ledger(tmp_path, "cuj4_odd", "CAD")
    try:
        data = _run_model_doc(challenge_corpus, "challenge_odd_headers", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.producer == "model"
        assert record.oracle == "balance_chain"
        assert record.rows_parsed == 6
        assert record.rows_on_document == 6
        assert record.shortfall == 0
        assert [row.state for row in data.rows] == [READY] * 6
        _assert_rows(data, ODD_HEADERS_TRUTH)
        assert coverage_text(data) == "Balance check passed for all 6 rows."
        assert census_text(data) == "6 of 6 rows on the document were read."
        assert default_selected_keys(data) == [f"0:{i}" for i in range(6)]
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (6, 6, [])
        assert [tx.description for tx in gl.transactions] == [
            entry[0] for entry in ODD_HEADERS_TRUTH]
    finally:
        gl.close()


def test_app_model_wrapped_card_joins_descriptions_and_stays_unverified(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 4: a wrapped card layout resolves through the model; the
    continuation lines are joined into the app-derived description and, with
    no independent check, every row stays Unverified."""
    _fake_model_env(tmp_path, monkeypatch, name="cuj4_wrapped")
    gl = _ledger(tmp_path, "cuj4_wrapped", "CAD")
    try:
        data = _run_model_doc(challenge_corpus, "challenge_wrapped_card", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.producer == "model"
        assert record.oracle == "none"
        assert record.rows_parsed == 4
        assert record.rows_on_document == 4
        assert record.shortfall == 0
        assert [row.state for row in data.rows] == [UNVERIFIED] * 4
        _assert_rows(data, WRAPPED_CARD_TRUTH)
        assert [row.tx["contra_account"] for row in data.rows] == [
            "Credit Card"] * 4
        assert coverage_text(data) == NO_INDEPENDENT_CHECK
        assert census_text(data) == "4 of 4 rows on the document were read."
        assert default_selected_keys(data) == [f"0:{i}" for i in range(4)]
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (4, 4, [])
        assert [tx.description for tx in gl.transactions] == [
            entry[0] for entry in WRAPPED_CARD_TRUTH]
        assert [_posted_lines(tx) for tx in gl.transactions] == [
            [("Uncategorized Expense", D("20.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("20.00"))],
            [("Uncategorized Expense", D("15.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("15.00"))],
            [("Uncategorized Expense", D("30.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("30.00"))],
            [("Uncategorized Expense", D("25.00"), D("0.00")),
             ("Credit Card", D("0.00"), D("25.00"))],
        ]
    finally:
        gl.close()


def test_app_model_cr_dr_bank_keeps_signed_amounts_and_unverified_states(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 4: a bank layout whose amounts carry CR/DR markers resolves through
    the model with the printed sign kept; no balance chain -> Unverified."""
    _fake_model_env(tmp_path, monkeypatch, name="cuj4_cr_dr")
    gl = _ledger(tmp_path, "cuj4_cr_dr", "CAD")
    try:
        data = _run_model_doc(challenge_corpus, "challenge_cr_dr_bank", gl)
        record = data.files[0]
        assert record.failure_code is None
        assert record.producer == "model"
        assert record.oracle == "none"
        assert record.rows_parsed == 5
        assert record.rows_on_document == 5
        assert record.shortfall == 0
        assert [row.state for row in data.rows] == [UNVERIFIED] * 5
        _assert_rows(data, CR_DR_BANK_TRUTH)
        assert [row.tx["contra_account"] for row in data.rows] == [
            "Checking Account"] * 5
        assert coverage_text(data) == NO_INDEPENDENT_CHECK
        assert census_text(data) == "5 of 5 rows on the document were read."
        assert default_selected_keys(data) == [f"0:{i}" for i in range(5)]
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (5, 5, [])
        assert [_posted_lines(tx) for tx in gl.transactions] == [
            [("Uncategorized Expense", D("20.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("20.00"))],
            [("Checking Account", D("45.00"), D("0.00")),
             ("Uncategorized Income", D("0.00"), D("45.00"))],
            [("Uncategorized Expense", D("15.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("15.00"))],
            [("Uncategorized Expense", D("30.00"), D("0.00")),
             ("Checking Account", D("0.00"), D("30.00"))],
            [("Checking Account", D("10.00"), D("0.00")),
             ("Uncategorized Income", D("0.00"), D("10.00"))],
        ]
    finally:
        gl.close()


def test_app_model_expected_abstain_letter_is_model_unresolved_with_zero_rows(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 4: the expected-abstain letter -> one MODEL_UNRESOLVED file error,
    zero rows, nothing postable; the child was asked and is closed at run end."""
    env = _fake_model_env(tmp_path, monkeypatch, name="abstain")
    gl = _ledger(tmp_path, "abstain", "CAD")
    try:
        data = _run_model_doc(
            challenge_corpus, "challenge_expected_abstain", gl)
        record = data.files[0]
        assert record.failure_code == "MODEL_UNRESOLVED"
        assert record.error == MODEL_MESSAGES["MODEL_UNRESOLVED"]
        assert record.rows_parsed == 0
        assert record.rows_on_document is None
        assert record.producer is None
        assert data.rows == []
        assert data.skipped_lines == []
        assert coverage_text(data) == ""
        assert census_text(data) == ""
        assert default_selected_keys(data) == []
        assert postable_keys(data) == []
        assert primary_action(data, []) == (None, [])
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (0, 0, [])
    finally:
        gl.close()
    assert len(_serve_events(env)) == 1
    assert len(_chat_events(env)) == 1
    assert all(not _pid_alive(event["pid"]) for event in _serve_events(env))


def test_app_model_overcap_document_is_model_unresolved_before_any_request(
        tmp_path, monkeypatch):
    """CUJ 4: a document over the 150-line cap raises MODEL_UNRESOLVED before
    the Reading stage, the prompt or any request; no child is spawned."""
    overcap = _overcap_corpus(tmp_path)
    env = _fake_model_env(tmp_path, monkeypatch, name="overcap")
    gl = _ledger(tmp_path, "overcap", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(overcap, "overcap_rows")], gl)
        out = _run_thread(thread)
    finally:
        gl.close()
    assert out["errors"] == []
    data = out["finished"][0]
    record = data.files[0]
    assert record.failure_code == "MODEL_UNRESOLVED"
    assert record.error == MODEL_MESSAGES["MODEL_UNRESOLVED"]
    assert record.rows_parsed == 0
    assert record.producer is None
    assert data.rows == []
    assert coverage_text(data) == ""
    assert census_text(data) == ""
    assert default_selected_keys(data) == []
    assert postable_keys(data) == []
    assert gl.transactions == []
    post = post_worksheet_rows(data, default_selected_keys(data), gl)
    assert (post.accepted, post.imported, post.refused) == (0, 0, [])
    # The cap is enforced before the Reading stage, the prompt or any request:
    # the only stage message is Checking, and no child or chat event exists.
    messages = [message for _percent, message in out["progress"]]
    assert [m for m in messages if m.endswith("…")] == [
        "Checking local model…"]
    assert _serve_events(env) == []
    assert _chat_events(env) == []


# ---------------------------------------------------------------------------
# CUJ 6 / CUJ 8: unavailable, timeout, memory, cancel and the next file
# ---------------------------------------------------------------------------

def test_app_model_missing_runtime_gives_one_unavailable_message_zero_rows_nothing_posted(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 6: a runtime command that does not exist -> one MODEL_UNAVAILABLE
    file error for the model-reaching file, zero rows, nothing posted, no
    child spawned (the Loading stage is emitted by start before the spawn
    attempts and fails)."""
    missing = tmp_path / "no_such_model_runtime.exe"
    env = _fake_model_env(
        tmp_path, monkeypatch, name="missing_runtime",
        command=[str(missing), "--host", "{host}", "--port", "{port}",
                 "--weights", "{weights}"])
    gl = _ledger(tmp_path, "missing_runtime", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank")], gl)
        out = _run_thread(thread)
    finally:
        gl.close()
    assert out["errors"] == []
    data = out["finished"][0]
    record = data.files[0]
    assert record.failure_code == "MODEL_UNAVAILABLE"
    assert record.error == MODEL_MESSAGES["MODEL_UNAVAILABLE"]
    assert record.rows_parsed == 0
    assert record.producer is None
    assert data.rows == []
    assert coverage_text(data) == ""
    assert census_text(data) == ""
    assert default_selected_keys(data) == []
    assert postable_keys(data) == []
    assert primary_action(data, []) == (None, [])
    assert gl.transactions == []
    post = post_worksheet_rows(data, default_selected_keys(data), gl)
    assert (post.accepted, post.imported, post.refused) == (0, 0, [])
    messages = [message for _percent, message in out["progress"]]
    assert [m for m in messages if m.endswith("…")] == [
        "Checking local model…",
        "Reading challenge_headerless_bank.pdf with the local model…",
        "Loading local model…",
    ]
    assert _log_events(env.log) == []


def test_app_model_timeout_gives_one_message_zero_rows_nothing_posted(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 8: a runtime that hangs past request_timeout_s is killed ->
    MODEL_TIMEOUT, one message, zero rows, nothing posted, no orphan."""
    env = _fake_model_env(
        tmp_path, monkeypatch, name="timeout", mode="slow",
        command_extra=["--delay", "5"], runtime={"request_timeout_s": 1})
    gl = _ledger(tmp_path, "timeout", "CAD")
    try:
        data = _run_model_doc(
            challenge_corpus, "challenge_headerless_bank", gl)
        record = data.files[0]
        assert record.failure_code == "MODEL_TIMEOUT"
        assert record.error == MODEL_MESSAGES["MODEL_TIMEOUT"]
        assert record.rows_parsed == 0
        assert record.producer is None
        assert data.rows == []
        assert coverage_text(data) == ""
        assert census_text(data) == ""
        assert default_selected_keys(data) == []
        assert postable_keys(data) == []
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (0, 0, [])
    finally:
        gl.close()
    serve = _serve_events(env)
    assert len(serve) == 1
    assert len(_chat_events(env)) == 1
    assert not _pid_alive(serve[0]["pid"]), "timed-out child survived the run"


def test_app_model_memory_ceiling_gives_one_message_zero_rows_nothing_posted(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 8: a runtime whose tree crosses memory_ceiling_mb is stopped ->
    MODEL_MEMORY, one message, zero rows, nothing posted, no orphan."""
    env = _fake_model_env(
        tmp_path, monkeypatch, name="memory", mode="hog",
        command_extra=["--hog-mb", "900", "--hog-chunk-mb", "20"],
        runtime={"memory_ceiling_mb": 500})
    gl = _ledger(tmp_path, "memory", "CAD")
    try:
        data = _run_model_doc(
            challenge_corpus, "challenge_headerless_bank", gl)
        record = data.files[0]
        assert record.failure_code == "MODEL_MEMORY"
        assert record.error == MODEL_MESSAGES["MODEL_MEMORY"]
        assert record.rows_parsed == 0
        assert record.producer is None
        assert data.rows == []
        assert coverage_text(data) == ""
        assert census_text(data) == ""
        assert default_selected_keys(data) == []
        assert postable_keys(data) == []
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (0, 0, [])
    finally:
        gl.close()
    serve = _serve_events(env)
    assert len(serve) == 1
    assert not _pid_alive(serve[0]["pid"]), "over-ceiling child survived the run"


def test_app_model_two_consecutive_start_failures_disable_the_model_for_later_files(
        tmp_path, monkeypatch, corpus, challenge_corpus):
    """CUJ 6 / D4: two consecutive start failures disable the model for the
    rest of the run.  A third model-needing file gets MODEL_UNAVAILABLE with
    no spawn attempt, while pre-model-resolvable files import (and post)
    normally."""
    fail_script = tmp_path / "start_failure_runtime.py"
    fail_script.write_text(
        "import sys\nfrom pathlib import Path\n"
        "Path(sys.argv[1]).open('a', encoding='utf-8').write('spawn\\n')\n"
        "raise SystemExit(3)\n",
        encoding="utf-8")
    spawn_log = tmp_path / "spawns.log"
    env = _fake_model_env(
        tmp_path, monkeypatch, name="start_failures",
        command=lambda log: [
            sys.executable, str(fail_script), str(spawn_log),
            "--host", "{host}", "--port", "{port}", "--weights", "{weights}",
        ])
    gl = _ledger(tmp_path, "start_failures", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank"),
             _pdf(corpus, "cibc_credit_clean"),
             _pdf(challenge_corpus, "challenge_odd_headers"),
             _pdf(challenge_corpus, "challenge_wrapped_card"),
             _pdf(corpus, "generic_bank_columns")], gl)
        out = _run_thread(thread)
        assert out["errors"] == []
        data = out["finished"][0]
        records = data.files
        assert [record.file_name for record in records] == [
            "challenge_headerless_bank.pdf", "cibc_credit_clean.pdf",
            "challenge_odd_headers.pdf", "challenge_wrapped_card.pdf",
            "generic_bank_columns.pdf"]
        assert [record.failure_code for record in records] == [
            "MODEL_UNAVAILABLE", None, "MODEL_UNAVAILABLE",
            "MODEL_UNAVAILABLE", None]
        for index in (0, 2, 3):
            assert records[index].error == MODEL_MESSAGES["MODEL_UNAVAILABLE"]
            assert records[index].rows_parsed == 0
            assert records[index].producer is None
        # Pre-model-resolvable files import normally between/after the
        # failures: deterministic for the clean CIBC, template for the generic
        # bank.
        assert records[1].producer == "deterministic"
        assert records[1].oracle == "none"
        assert records[4].producer == "template:generic_bank_columns"
        assert records[4].oracle == "balance_chain"
        assert [(row.file_index, row.state, row.tx["description"])
                for row in data.rows] == [
            (1, UNVERIFIED, "COFFEE"), (1, UNVERIFIED, "GROCERY"),
            (1, UNVERIFIED, "TRANSIT"),
            (4, READY, "COFFEE SHOP"), (4, READY, "GROCERY STORE"),
            (4, READY, "PAYROLL DEPOSIT"), (4, READY, "TRANSIT PASS"),
        ]
        assert default_selected_keys(data) == [
            "1:0", "1:1", "1:2", "4:0", "4:1", "4:2", "4:3"]
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (7, 7, [])
        assert [tx.description for tx in gl.transactions] == [
            "COFFEE", "GROCERY", "TRANSIT", "COFFEE SHOP", "GROCERY STORE",
            "PAYROLL DEPOSIT", "TRANSIT PASS"]
    finally:
        gl.close()
    # Exactly the first two model-needing files attempted a spawn; the third
    # (after two consecutive start failures) got MODEL_UNAVAILABLE without a
    # spawn attempt.
    assert spawn_log.read_text(encoding="utf-8").splitlines() == [
        "spawn", "spawn"]
    assert thread.row_source._model_source.disabled is True
    assert _log_events(env.log) == []


def test_app_model_next_file_after_a_timeout_gets_a_fresh_child(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 8: after the first file times out, the next file starts a fresh
    child on a fresh port and succeeds (the wrapper runs the fake runtime slow
    on the first spawn and normal on the second)."""
    counter = tmp_path / "flaky_counter.txt"
    wrapper = tmp_path / "flaky_runtime.py"
    wrapper.write_text(
        "import subprocess\nimport sys\nfrom pathlib import Path\n"
        "counter = Path(sys.argv[1])\n"
        "fake = sys.argv[2]\n"
        "rest = sys.argv[3:]\n"
        "first = not counter.exists()\n"
        "counter.write_text('1' if first else str(int(counter.read_text()) + 1), encoding='utf-8')\n"
        "mode = 'slow' if first else 'normal'\n"
        "raise SystemExit(subprocess.call([sys.executable, fake, *rest, '--mode', mode]))\n",
        encoding="utf-8")
    env = _fake_model_env(
        tmp_path, monkeypatch, name="flaky", runtime={"request_timeout_s": 1},
        command=lambda log: [
            sys.executable, str(wrapper), str(counter),
            str(FAKE_RUNTIME), "--host", "{host}", "--port", "{port}",
            "--weights", "{weights}", "--delay", "5", "--log", str(log),
        ])
    gl = _ledger(tmp_path, "flaky", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank"),
             _pdf(challenge_corpus, "challenge_odd_headers")], gl)
        out = _run_thread(thread)
        assert out["errors"] == []
        data = out["finished"][0]
        records = data.files
        assert records[0].failure_code == "MODEL_TIMEOUT"
        assert records[0].error == MODEL_MESSAGES["MODEL_TIMEOUT"]
        assert records[0].rows_parsed == 0
        assert records[0].producer is None
        assert records[1].failure_code is None
        assert records[1].producer == "model"
        assert records[1].oracle == "balance_chain"
        assert records[1].rows_parsed == 6
        assert records[1].rows_on_document == 6
        assert [row.state for row in data.rows] == [READY] * 6
        assert all(row.file_index == 1 for row in data.rows)
        _assert_rows(data, ODD_HEADERS_TRUTH)
        assert default_selected_keys(data) == [f"1:{i}" for i in range(6)]
        assert gl.transactions == []
        post = post_worksheet_rows(data, default_selected_keys(data), gl)
        assert (post.accepted, post.imported, post.refused) == (6, 6, [])
        assert [tx.description for tx in gl.transactions] == [
            entry[0] for entry in ODD_HEADERS_TRUTH]
    finally:
        gl.close()
    # Two children: the timed-out slow child and a fresh normal child on a new
    # port for the next file; both are dead after the run.
    serve = _serve_events(env)
    assert len(serve) == 2
    assert serve[0]["pid"] != serve[1]["pid"]
    assert serve[0]["port"] != serve[1]["port"]
    assert [event["mode"] for event in _chat_events(env)] == ["slow", "normal"]
    assert not _pid_alive(serve[0]["pid"]), "the timed-out child survived"
    assert not _pid_alive(serve[1]["pid"]), "the fresh child survived the run"
    assert counter.read_text(encoding="utf-8").strip() == "2"


# ---------------------------------------------------------------------------
# CUJ 10: mixed run, CUJ 11: re-import and profile-stable ids
# ---------------------------------------------------------------------------

def test_app_model_mixed_run_uses_per_file_producers_and_posts_only_resolved_rows_cuj10(
        tmp_path, monkeypatch, corpus, challenge_corpus):
    """CUJ 10: headerless bank (model), clean CIBC (deterministic), scanned
    (NO_TEXT_LAYER), headerless card (model), template generic bank
    (template) in one worksheet: per-file producers/states/messages, one
    child for both model files, one posting path."""
    env = _fake_model_env(tmp_path, monkeypatch, name="mixed")
    gl = _ledger(tmp_path, "mixed", "CAD")
    try:
        thread = pdf_import.PdfWorksheetThread(
            [_pdf(challenge_corpus, "challenge_headerless_bank"),
             _pdf(corpus, "cibc_credit_clean"),
             _pdf(corpus, "scanned_empty"),
             _pdf(challenge_corpus, "challenge_headerless_card"),
             _pdf(corpus, "generic_bank_columns")], gl)
        out = _run_thread(thread)
        assert out["errors"] == []
        data = out["finished"][0]
        records = data.files
        assert [record.file_name for record in records] == [
            "challenge_headerless_bank.pdf", "cibc_credit_clean.pdf",
            "scanned_empty.pdf", "challenge_headerless_card.pdf",
            "generic_bank_columns.pdf"]
        assert [record.producer for record in records] == [
            "model", "deterministic", None, "model",
            "template:generic_bank_columns"]
        assert [record.failure_code for record in records] == [
            None, None, "NO_TEXT_LAYER", None, None]
        assert [record.oracle for record in records] == [
            "balance_chain", "none", "none", "none", "balance_chain"]
        assert records[2].error == NO_TEXT_LAYER_MESSAGE
        assert records[2].rows_parsed == 0
        assert records[2].rows_on_document is None
        assert [(row.file_index, row.state) for row in data.rows] == (
            [(0, READY)] * 6 + [(1, UNVERIFIED)] * 3
            + [(3, UNVERIFIED)] * 5 + [(4, READY)] * 4)
        expected_descriptions = (
            [entry[0] for entry in HEADERLESS_BANK_TRUTH]
            + ["COFFEE", "GROCERY", "TRANSIT"]
            + ["COFFEE SHOP", "GROCERY STORE", "FARM MARKET",
               "TRANSIT PASS", "BOOK STORE"]
            + ["COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT",
               "TRANSIT PASS"])
        assert [row.tx["description"] for row in data.rows] == \
            expected_descriptions
        assert [row.tx["amount"] for row in data.rows] == (
            [D(entry[1]) for entry in HEADERLESS_BANK_TRUTH]
            + [D("20.00"), D("45.00"), D("30.00")]
            + [D("20.00"), D("45.00"), D("10.00"), D("30.00"), D("15.00")]
            + [D("-20.00"), D("-45.00"), D("30.00"), D("-15.00")])
        assert data.skipped_lines == []
        assert coverage_text(data) == (
            "challenge_headerless_bank.pdf: balance check passed for all "
            "6 rows\n"
            "cibc_credit_clean.pdf: no independent balance check\n"
            "scanned_empty.pdf: no independent balance check\n"
            "challenge_headerless_card.pdf: no independent balance check\n"
            "generic_bank_columns.pdf: balance check passed for all 4 rows")
        assert census_text(data) == (
            "challenge_headerless_bank.pdf: 6 of 6 rows read\n"
            "cibc_credit_clean.pdf: completeness cannot be checked\n"
            "scanned_empty.pdf: completeness cannot be checked \u2014 "
            + NO_TEXT_LAYER_MESSAGE + "\n"
            "challenge_headerless_card.pdf: 5 of 5 rows read\n"
            "generic_bank_columns.pdf: 4 of 4 rows read")
        selected = default_selected_keys(data)
        assert selected == (
            [f"0:{i}" for i in range(6)] + [f"1:{i}" for i in range(3)]
            + [f"3:{i}" for i in range(5)] + [f"4:{i}" for i in range(4)])
        assert postable_keys(data) == selected
        assert gl.transactions == []
        post = post_worksheet_rows(data, selected, gl)
        assert (post.accepted, post.imported, post.refused) == (18, 18, [])
        assert [tx.description for tx in gl.transactions] == \
            expected_descriptions
    finally:
        gl.close()
    # One child served both model files (bank, then card); the clean, scanned
    # and template files never started it.
    assert len(_serve_events(env)) == 1
    assert len(_chat_events(env)) == 2
    messages = [message for _percent, message in out["progress"]]
    assert messages.count("Checking local model…") == 1
    assert messages.count("Loading local model…") == 1
    assert messages.count(
        "Reading challenge_headerless_bank.pdf with the local model…") == 1
    assert messages.count(
        "Reading challenge_headerless_card.pdf with the local model…") == 1
    assert not _pid_alive(_serve_events(env)[0]["pid"])


def test_app_model_reimport_is_already_imported_cuj11(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 11: the same PDF again -> same ids -> Already imported, nothing
    re-posted; the model runs again for the second import."""
    env = _fake_model_env(tmp_path, monkeypatch, name="reimport")
    gl = _ledger(tmp_path, "reimport", "CAD")
    try:
        first = _run_model_doc(
            challenge_corpus, "challenge_headerless_bank", gl)
        assert first.files[0].producer == "model"
        original_ids = [row.imported_id for row in first.rows]
        assert len(set(original_ids)) == 6
        post = post_worksheet_rows(first, default_selected_keys(first), gl)
        assert (post.accepted, post.imported, post.refused) == (6, 6, [])
        for tx in gl.transactions:
            gl.mark_reconciled(tx.id, True)

        again = _run_model_doc(
            challenge_corpus, "challenge_headerless_bank", gl)
        record = again.files[0]
        assert record.failure_code is None
        assert record.producer == "model"
        assert record.rows_parsed == 6
        assert record.rows_on_document == 6
        assert [row.state for row in again.rows] == [ALREADY_IMPORTED] * 6
        assert [row.imported_id for row in again.rows] == original_ids
        assert [row.tx["description"] for row in again.rows] == [
            entry[0] for entry in HEADERLESS_BANK_TRUTH]
        assert default_selected_keys(again) == []
        assert postable_keys(again) == []
        assert primary_action(again, default_selected_keys(again)) == (
            "done", [])
        repost = post_worksheet_rows(again, default_selected_keys(again), gl)
        assert (repost.accepted, repost.imported, repost.refused) == (0, 0, [])
        assert len(gl.transactions) == 6
    finally:
        gl.close()
    # One child per run (two runs), each closed at run end.
    serve = _serve_events(env)
    assert len(serve) == 2
    assert all(not _pid_alive(event["pid"]) for event in serve)


def test_app_model_two_profiles_with_the_same_date_and_amount_words_share_ids(
        tmp_path, monkeypatch, challenge_corpus):
    """CUJ 11 / D7: the same PDF under a second model profile that selects the
    same row lines and the same D/A words (only the role letters inside the
    description span differ: S -> I) gives the same descriptions and the same
    id set under the unchanged fingerprint formula."""
    alt_runtime = tmp_path / "alt_profile_runtime.py"
    alt_runtime.write_text(
        "import json, sys\n"
        f"sys.path.insert(0, {str(FAKE_RUNTIME.parent)!r})\n"
        "import fake_model_runtime as fake\n"
        "_original = fake.build_reply\n"
        "def build_reply(user_text, mode='normal'):\n"
        "    payload = json.loads(_original(user_text, 'normal'))\n"
        "    for entry in payload.get('rows', []):\n"
        "        if entry.get('kind') == 'row':\n"
        "            entry['roles'] = entry['roles'].replace('S', 'I')\n"
        "    return json.dumps(payload, separators=(',', ':'))\n"
        "fake.build_reply = build_reply\n"
        "raise SystemExit(fake.main(sys.argv[1:]))\n",
        encoding="utf-8")
    pdf = _pdf(challenge_corpus, "challenge_headerless_bank")
    file_key = hashlib.sha256(Path(pdf).read_bytes()).hexdigest()[:16]

    normal = _fake_model_env(tmp_path, monkeypatch, name="profile_normal")
    gl = _ledger(tmp_path, "profile_normal", "CAD")
    try:
        data_s = _run_model_doc(
            challenge_corpus, "challenge_headerless_bank", gl)
    finally:
        gl.close()
    assert data_s.files[0].producer == "model"

    alt = _fake_model_env(
        tmp_path, monkeypatch, name="profile_alt",
        command=lambda log: [
            sys.executable, str(alt_runtime), "--host", "{host}",
            "--port", "{port}", "--weights", "{weights}", "--mode", "normal",
            "--log", str(log)])
    gl = _ledger(tmp_path, "profile_alt", "CAD")
    try:
        data_i = _run_model_doc(
            challenge_corpus, "challenge_headerless_bank", gl)
    finally:
        gl.close()
    assert data_i.files[0].producer == "model"

    ids_s = {row.imported_id for row in data_s.rows}
    ids_i = {row.imported_id for row in data_i.rows}
    assert len(ids_s) == 6
    assert ids_s == ids_i
    for data in (data_s, data_i):
        assert [row.tx["description"] for row in data.rows] == [
            entry[0] for entry in HEADERLESS_BANK_TRUTH]
        assert [row.tx["amount"] for row in data.rows] == [
            D(entry[1]) for entry in HEADERLESS_BANK_TRUTH]
        assert all(row.tx["file_key"] == file_key for row in data.rows)
    expected = {
        f"{file_key}::{day}::{description}::{amount}::0"
        for day, (description, amount, _direction) in zip(
            ("2025-11-03", "2025-11-05", "2025-11-07", "2025-11-10",
             "2025-11-12", "2025-11-14"), HEADERLESS_BANK_TRUTH)}
    assert ids_s == expected
    # Both profiles ran a real child; each child is dead after its run.
    for env in (normal, alt):
        serve = _serve_events(env)
        assert len(serve) == 1
        assert not _pid_alive(serve[0]["pid"])
    assert len(_chat_events(alt)) == 1


# ---------------------------------------------------------------------------
# 16-document app-path regression with the model enabled (item 15 / CUJ 12)
# ---------------------------------------------------------------------------

def test_app_path_16_document_regression_with_the_model_enabled(
        tmp_path, monkeypatch, corpus):
    """All 16 synthetic PDFs through the default ``PdfWorksheetThread`` with
    the fake runtime configured.

    The 14 documents the ``auto`` producer resolves keep the same producer,
    oracle, rows and states (14 attempted / 397 rows / Ready 376 / Unverified
    18 / Cannot post 3); ``scanned_empty`` stays ``NO_TEXT_LAYER``; the
    ``headerless_ambiguous`` document is reported as model rows (Unverified,
    not gated) instead of the no-model ``LAYOUT_UNRESOLVED``.  Only that one
    document starts a child.
    """
    env = _fake_model_env(tmp_path, monkeypatch, name="sixteen")
    assert env.cfg_path.is_file()
    auto_resolved = 0
    total_rows = 0
    states = {READY: 0, UNVERIFIED: 0, REJECTED: 0}
    observed = {}
    for doc in corpus.documents:
        gl = _ledger(tmp_path, f"app16_{doc.id}", doc.currency)
        try:
            data = _run_model_doc(corpus, doc.id, gl)
        finally:
            gl.close()
        record = data.files[0]
        observed[doc.id] = (record.producer, record.failure_code,
                            record.oracle, len(data.rows))
        row_states = [row.state for row in data.rows]
        if doc.id == "headerless_ambiguous":
            # Reported as model rows: the fake policy reads its three
            # balance-column rows; the harness reports two silent-wrong rows
            # for the ``model`` producer (not gated on the 16-doc corpus).
            assert record.failure_code is None
            assert record.producer == "model"
            assert record.oracle == "none"
            assert record.rows_parsed == 3
            assert record.rows_on_document == 3
            assert record.shortfall == 0
            assert row_states == [UNVERIFIED] * 3
            assert [row.tx["description"] for row in data.rows] == [
                "COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT"]
            assert [row.tx["amount"] for row in data.rows] == [
                D("20.00"), D("45.00"), D("30.00")]
            assert coverage_text(data) == NO_INDEPENDENT_CHECK
            assert census_text(data) == (
                "3 of 3 rows on the document were read.")
            assert default_selected_keys(data) == ["0:0", "0:1", "0:2"]
            continue
        if doc.id == "scanned_empty":
            assert record.failure_code == "NO_TEXT_LAYER"
            assert record.error == NO_TEXT_LAYER_MESSAGE
            assert record.producer is None
            assert record.rows_parsed == 0
            assert data.rows == []
            assert coverage_text(data) == ""
            assert census_text(data) == ""
            continue
        # The 14 documents the ``auto`` producer resolves: same producer,
        # oracle, rows and states as the harness auto expectations.
        auto_resolved += 1
        expected_rows = len(doc.labels.rows)
        expected_producer = (
            "deterministic" if doc.id in DETERMINISTIC_DOCS
            else f"template:{AUTO_TEMPLATE_IDS[doc.id]}")
        assert record.failure_code is None, (doc.id, record.failure_code)
        assert record.error is None
        assert record.producer == expected_producer, doc.id
        assert record.oracle == doc.labels.oracle, doc.id
        assert record.rows_parsed == expected_rows, doc.id
        assert len(data.rows) == expected_rows, doc.id
        assert data.skipped_lines == []
        if doc.id == "generic_credit_card_mismatch":
            expected_states = [REJECTED] * expected_rows
        elif doc.id in BALANCE_CHAIN_DOCS:
            expected_states = [READY] * expected_rows
        else:
            expected_states = [UNVERIFIED] * expected_rows
        assert row_states == expected_states, doc.id
        if doc.id in BALANCE_CHAIN_DOCS:
            assert record.oracle == "balance_chain"
            assert all(row.tx["balance_check"] == "ok"
                       for row in data.rows)
        if doc.id == "cibc_credit_clean":
            assert record.rows_on_document is None
            assert record.shortfall is None
        else:
            assert record.rows_on_document == expected_rows
            assert record.shortfall == 0
        total_rows += len(data.rows)
        for state in row_states:
            states[state] += 1
    assert auto_resolved == 14
    assert total_rows == 397
    assert states == {READY: 376, UNVERIFIED: 18, REJECTED: 3}
    assert observed["headerless_ambiguous"] == ("model", None, "none", 3)
    assert observed["scanned_empty"] == (None, "NO_TEXT_LAYER", "none", 0)
    # One child for the whole 16-document run: only headerless_ambiguous
    # reached the model; the clean/scanned/template documents never spawned.
    serve = _serve_events(env)
    assert len(serve) == 1
    assert len(_chat_events(env)) == 1
    assert _chat_events(env)[0]["lines"] == 4
    assert not _pid_alive(serve[0]["pid"]), "child survived the 16-doc run"


# ---------------------------------------------------------------------------
# config isolation (card 3c writes a real STATE_DIR/local_ai.json)
# ---------------------------------------------------------------------------

def test_conftest_isolates_the_default_local_ai_config_path_from_state_dir():
    """The autouse conftest fixture points the default config path at a
    non-existent temp file, so a real ``STATE_DIR/local_ai.json`` (Slice 3c)
    cannot change the default thread or any existing suite."""
    default = config.STATE_DIR / "local_ai.json"
    isolated = Path(config.LOCAL_AI_CONFIG_PATH)
    assert isolated != default
    assert isolated.parent != config.STATE_DIR
    assert isolated.name == "local_ai.json"
    assert not isolated.exists()
    assert build_model_row_source() is None
    thread = pdf_import.PdfWorksheetThread([], None)
    assert isinstance(thread.row_source, AutoRowSource)
    assert thread.row_source._model_source is None
