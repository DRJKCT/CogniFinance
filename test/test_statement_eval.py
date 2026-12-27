"""Local AI Slice 2a: the statement evaluation harness.

Covers ``statement_eval.py``: row matching (four greedy passes and tie-break
order), pair field codes, metric formulas, structured failure taxonomy and
causes (never from message text), abstention/census/oracle/currency scoring,
the real throwaway ``GeneralLedger`` path, the deterministic baseline on the
synthetic corpus, the report/bar block, the CLI, path refusals and the
Qt-free import.  The baseline numbers in ``VERIFICATION`` are the design's
recorded deterministic baseline.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pdfplumber
import pytest
import reportlab

import parser_integration
import statement_corpus
import statement_eval
import worksheet
from parser_integration import UnsupportedStatementError
from statement_corpus import (
    SYNTHETIC_SPECS,
    Corpus,
    CorpusDocument,
    DocLabels,
    LabelRow,
    corpus_digest,
    generate_synthetic_corpus,
    load_corpus,
)
from statement_eval import (
    BAR_APPLIES_TO,
    BAR_THRESHOLDS,
    DOCUMENT_CODES,
    MISSED_ROW_CAUSES,
    PRODUCERS,
    PROJECT_ROOT,
    ROW_CODES,
    ExtractedRow,
    Pair,
    build_bar,
    evaluate_corpus,
    evaluate_document,
    main,
    make_evaluation_ledger,
    match_rows,
    pair_codes,
    render_markdown,
    templates_digest,
)
from worksheet import (
    ALREADY_IMPORTED,
    NEEDS_CHECK,
    POSSIBLE_MATCH,
    READY,
    REJECTED,
    UNVERIFIED,
    prepare_worksheet,
)

EXPECTED_IDS = [
    "cibc_credit_clean",
    "cibc_credit_wrapped",
    "tangerine_bank_clean",
    "tangerine_bank_wrapped",
    "tangerine_credit_total",
    "generic_bank_columns",
    "generic_bank_multipage",
    "generic_bank_large",
    "generic_bank_jitter",
    "european_comma_bank",
    "cr_dr_bank",
    "generic_credit_card_columns",
    "generic_credit_card_mismatch",
    "generic_credit_card_cibc_payee",
    "headerless_ambiguous",
    "scanned_empty",
]

ALL_STATES = {
    "Ready": 0,
    "Unverified": 0,
    "Needs a check": 0,
    "Cannot post": 0,
    "Already imported": 0,
    "Possible match": 0,
}

# The deterministic baseline recorded in the design (Verification Plan).
VERIFICATION = {
    "attempted_docs": 6,
    "label_rows": 18,
    "extracted_rows": 15,
    "paired": 15,
    "correct_rows": 13,
    "recall": 0.833,
    "precision": 1.0,
    "f1": 0.909,
    "row_accuracy": 0.722,
    # generic_credit_card_cibc_payee is attempted (outcome "empty") with 3
    # label rows and 0 correct rows, so the per-document minimum is 0.0.
    "row_accuracy_min_doc": 0.0,
    "silent_wrong_rows": 2,
    "silent_wrong_docs": 2,
    "silent_wrong_rate": 0.111,
    "flagged_wrong_rows": 0,
    "abstention_ok": 2,
    "abstention_unexpected": 8,
    "abstention_missing": 0,
    "census_ok": 2,
    "census_unknown": 4,
    "census_mismatch": 0,
    "oracle_checked": 5,
    "oracle_mismatch": 1,
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00",
           direction="outflow", contra="Checking Account", balance=None):
    return LabelRow(
        index=0,
        date=date,
        description=description,
        amount=Decimal(str(amount)),
        balance=None if balance is None else Decimal(str(balance)),
        direction=direction,
        contra_account=contra,
    )


def _labels(*rows, oracle="none", expected_candidates=None,
            document_id="scripted_doc", opening_balance=None,
            closing_balance=None):
    from dataclasses import replace

    indexed = [replace(row, index=position) for position, row in enumerate(rows)]
    return DocLabels(
        document_id=document_id,
        rows=indexed,
        opening_balance=opening_balance,
        closing_balance=closing_balance,
        expected_candidates=(
            len(indexed) if expected_candidates is None else expected_candidates),
        oracle=oracle,
    )


def _extracted(date="2025-11-05", description="COFFEE SHOP", amount=-20.00,
               direction="outflow", contra="Checking Account", currency="CAD",
               state=UNVERIFIED, dropped=False, raw_date=None):
    return ExtractedRow(
        raw_date=raw_date if raw_date is not None else date,
        date=date,
        amount=None if amount is None else Decimal(str(amount)),
        description=description,
        direction=direction,
        contra=contra,
        currency=currency,
        state=state,
        dropped=dropped,
    )


def _raw_row(date="2025-11-05", description="COFFEE SHOP", amount=-20.0,
             direction="outflow", contra="Checking Account",
             statement_currency="CAD", **extra):
    """A ledger-ready import line as a row source returns it."""
    value = abs(Decimal(str(amount)))
    zero = Decimal("0.00")
    if direction == "inflow":
        lines = [(contra, value, zero), ("Uncategorized Income", zero, value)]
    else:
        lines = [("Uncategorized Expense", value, zero), (contra, zero, value)]
    row = {
        "date": date,
        "description": description,
        "amount": amount,
        "lines": lines,
        "contra_account": contra,
        "direction": direction,
        "statement_currency": statement_currency,
    }
    row.update(extra)
    return row


class _Source:
    """Scripted row source: fixed rows/diagnostics, or an exception."""

    def __init__(self, rows=None, diagnostics=None, error=None):
        self.rows = list(rows or [])
        self.diagnostics = dict(
            diagnostics if diagnostics is not None
            else {"skipped_lines": [], "balance_mismatches": []})
        self.error = error
        self.calls = []

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        self.calls.append({
            "path": str(path), "ledger": ledger, "bank": bank,
            "statement_type": statement_type,
        })
        if self.error is not None:
            raise self.error
        return [dict(row) for row in self.rows], dict(self.diagnostics)


class _DispatchSource:
    """Row source keyed by PDF basename, for multi-document scripted corpora."""

    def __init__(self, entries):
        self.entries = entries

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        name = os.path.basename(str(path))
        entry = self.entries[name]
        if isinstance(entry, Exception):
            raise entry
        rows, diagnostics = entry
        return [dict(row) for row in rows], dict(diagnostics)


def _make_doc(root, labels, *, doc_id="scripted_doc", expected_outcome="rows",
              currency="CAD", statement_type="bank", bank=None,
              layout="generic_bank_columns"):
    pdf_path = Path(root) / "documents" / f"{doc_id}.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"%PDF-1.4\n% scripted fixture for the harness\n")
    return CorpusDocument(
        id=doc_id,
        file=f"documents/{doc_id}.pdf",
        bank=bank,
        statement_type=statement_type,
        layout=layout,
        locale="en-CA",
        currency=currency,
        pages=1,
        truth_rows=len(labels.rows),
        labels=labels,
        tags=[],
        synthetic=True,
        expected_outcome=expected_outcome,
    )


def _run_document(tmp_path, labels, *, rows=(), diagnostics=None, error=None,
                  doc_id="scripted_doc", expected_outcome="rows",
                  currency="CAD", statement_type="bank", bank=None,
                  show_examples=False, producer_name="scripted"):
    root = tmp_path / "scripted_corpus"
    doc = _make_doc(
        root, labels, doc_id=doc_id, expected_outcome=expected_outcome,
        currency=currency, statement_type=statement_type, bank=bank)
    source = _Source(rows=rows, diagnostics=diagnostics, error=error)
    result = evaluate_document(
        producer_name, doc, root, lambda: source,
        show_examples=show_examples)
    return result, source


def _normalise(value):
    """Replace the two per-run performance fields for determinism comparison."""
    if isinstance(value, dict):
        return {
            key: ("<perf>" if key in ("latency_ms", "peak_python_mb")
                  else _normalise(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_normalise(item) for item in value]
    return value


def _write_tiny_corpus(synthetic_root, target, *, synthetic=True,
                       corpus_id="tiny_corpus"):
    """Write a valid one-document corpus (cibc_credit_clean) at ``target``."""
    target = Path(target)
    (target / "documents").mkdir(parents=True, exist_ok=True)
    (target / "labels").mkdir(parents=True, exist_ok=True)
    manifest = json.loads(
        (Path(synthetic_root) / "manifest.json").read_text(encoding="utf-8"))
    doc = dict(manifest["documents"][0])
    doc["synthetic"] = synthetic
    (target / doc["file"]).write_bytes(
        (Path(synthetic_root) / doc["file"]).read_bytes())
    (target / doc["labels"]).write_bytes(
        (Path(synthetic_root) / doc["labels"]).read_bytes())
    manifest["documents"] = [doc]
    manifest["corpus_id"] = corpus_id
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


@pytest.fixture(scope="session")
def synthetic_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("eval_synthetic_corpus")
    generate_synthetic_corpus(root)
    return root


@pytest.fixture(scope="session")
def synthetic_corpus(synthetic_root):
    return load_corpus(synthetic_root)


@pytest.fixture(scope="session")
def baseline_report(synthetic_corpus):
    # The recorded deterministic baseline: the deterministic producer alone.
    return evaluate_corpus(synthetic_corpus, ["deterministic"])


@pytest.fixture(scope="session")
def all_producers_report(synthetic_corpus):
    # The 2b-1 comparison run: deterministic + template + positional + auto.
    return evaluate_corpus(
        synthetic_corpus, ["deterministic", "template", "positional", "auto"])


# ===========================================================================
# matching: four greedy passes and tie-break order
# ===========================================================================

class TestMatchRows:
    def test_pass1_pairs_equal_amount_and_date(self):
        labels = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(date="2025-11-05", description="TOTALLY DIFFERENT", amount=-20.00)]
        pairs = match_rows(extracted, labels)
        assert [(pair.label_index, pair.extracted_index) for pair in pairs] == [(0, 0)]
        pair = pairs[0]
        assert pair.date_ok is True
        assert pair.amount_ok is True
        assert pair.description_ok is False
        assert pair.description_close is False
        assert pair.direction_ok is True
        assert pair.contra_ok is True
        assert pair.correct is False

    def test_pass1_pairs_even_when_description_is_unrelated(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(description="ZZZ", amount=-20.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1

    def test_pass2_pairs_equal_amount_when_dates_differ(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(date="2025-11-07", description="COFFEE SHOP", amount=-20.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        pair = pairs[0]
        assert pair.amount_ok is True
        assert pair.date_ok is False
        assert pair.description_ok is True
        assert pair.correct is False

    def test_pass3_pairs_equal_date_with_similar_description(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(description="COFFEE SHOPPING", amount=-99.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        pair = pairs[0]
        assert pair.date_ok is True
        assert pair.amount_ok is False
        assert pair.description_ok is False
        # "COFFEE SHOP" vs "COFFEE SHOPPING" is 0.846: similar enough for pass 3,
        # but not "close" (>= 0.9).
        assert pair.description_close is False
        assert pair.correct is False

    def test_description_close_flag_and_mismatch_code(self):
        # 0.94 similarity, one character different, not a prefix: close but not
        # equal -> DESCRIPTION_MISMATCH (not DESCRIPTION_TRUNCATED).
        labels = _labels(_label(description="AMAZON ORDER 5678", amount="-45.00"))
        extracted = [_extracted(description="AMAZON ORDER 5679", amount=-45.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        pair = pairs[0]
        assert pair.date_ok is True and pair.amount_ok is True
        assert pair.description_ok is False
        assert pair.description_close is True
        assert pair_codes(pair, labels.rows[0], extracted[0]) == ["DESCRIPTION_MISMATCH"]

    def test_pass4_pairs_similar_description_when_date_and_amount_differ(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(
            date="2025-11-07", description="COFFEE SHOP", amount=-99.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        pair = pairs[0]
        assert pair.date_ok is False
        assert pair.amount_ok is False
        assert pair.description_ok is True
        assert pair.correct is False

    def test_unmatched_rows_are_missed_and_extras_unpaired(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(description="TOTALLY DIFFERENT", amount=-99.00)]
        pairs = match_rows(extracted, labels)
        assert pairs == []

    def test_pass1_is_greedy_over_similarity_then_indices(self):
        # Pass 1 pairs equal amount + equal date; the closer description wins.
        labels = _labels(
            _label(description="COFFEE SHOP", amount="-20.00"),
            _label(description="GROCERY STORE", amount="-20.00"),
        )
        extracted = [_extracted(description="COFFEE SHOP", amount=-20.00)]
        pairs = match_rows(extracted, labels)
        assert [(pair.label_index, pair.extracted_index) for pair in pairs] == [(0, 0)]

    def test_tie_break_orders_by_label_index_then_extracted_index(self):
        labels = _labels(
            _label(description="COFFEE SHOP", amount="-20.00"),
            _label(description="COFFEE SHOP", amount="-20.00"),
        )
        extracted = [
            _extracted(description="COFFEE SHOP", amount=-20.00),
            _extracted(description="COFFEE SHOP", amount=-20.00),
        ]
        pairs = match_rows(extracted, labels)
        assert [(pair.label_index, pair.extracted_index) for pair in pairs] == [(0, 0), (1, 1)]

    def test_later_pass_does_not_steal_a_row_taken_by_an_earlier_pass(self):
        # Label 0 matches extracted 0 exactly (pass 1).  Label 1 is similar to
        # extracted 0 but must take extracted 1 instead (pass 2/4), because
        # extracted 0 is already used.
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"),
            _label(date="2025-11-06", description="COFFEE SHOP", amount="-20.00"),
        )
        extracted = [
            _extracted(date="2025-11-05", description="COFFEE SHOP", amount=-20.00),
            _extracted(date="2025-11-06", description="COFFEE SHOP", amount=-20.00),
        ]
        pairs = match_rows(extracted, labels)
        assert [(pair.label_index, pair.extracted_index) for pair in pairs] == [(0, 0), (1, 1)]
        assert all(pair.date_ok for pair in pairs)

    def test_mm_dd_label_compares_month_and_day(self):
        labels = _labels(_label(date="11-05", description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(date="2026-11-05", description="COFFEE SHOP", amount=-20.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        assert pairs[0].date_ok is True

        extracted_wrong_day = [
            _extracted(date="2026-11-06", description="COFFEE SHOP", amount=-20.00)]
        pairs = match_rows(extracted_wrong_day, labels)
        assert len(pairs) == 1
        assert pairs[0].date_ok is False

    def test_iso_label_compares_the_full_date(self):
        labels = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(date="2026-11-05", description="COFFEE SHOP", amount=-20.00)]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        assert pairs[0].date_ok is False

    def test_missing_extracted_date_is_not_equal(self):
        labels = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(
            date=None, description="COFFEE SHOP", amount=-20.00, raw_date="garbage")]
        pairs = match_rows(extracted, labels)
        assert len(pairs) == 1
        assert pairs[0].amount_ok is True
        assert pairs[0].date_ok is False

    def test_currency_ok_compares_the_document_currency(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = [_extracted(description="COFFEE SHOP", amount=-20.00, currency="EUR")]
        pairs = match_rows(extracted, labels, currency="CAD")
        assert pairs[0].currency_ok is False
        assert pairs[0].correct is True  # five compared fields only (D4)
        pairs = match_rows(extracted, labels, currency="EUR")
        assert pairs[0].currency_ok is True


# ===========================================================================
# pair field codes
# ===========================================================================

class TestPairCodes:
    def _pair(self, extracted, labels, currency="CAD"):
        return match_rows([extracted], labels, currency=currency)[0]

    def test_clean_pair_has_no_codes(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(description="COFFEE SHOP", amount=-20.00)
        pair = self._pair(extracted, labels)
        assert pair.correct is True
        assert pair_codes(pair, labels.rows[0], extracted) == []

    def test_date_only_error(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(date="2025-11-07", description="COFFEE SHOP", amount=-20.00)
        pair = self._pair(extracted, labels)
        assert pair_codes(pair, labels.rows[0], extracted) == ["DATE_MISMATCH"]

    def test_amount_sign_error(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(description="COFFEE SHOP", amount=20.00)
        pair = self._pair(extracted, labels)
        assert pair.amount_ok is False
        assert pair_codes(pair, labels.rows[0], extracted) == ["AMOUNT_SIGN"]

    def test_amount_magnitude_error(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(description="COFFEE SHOP", amount=-25.00)
        pair = self._pair(extracted, labels)
        assert pair_codes(pair, labels.rows[0], extracted) == ["AMOUNT_MISMATCH"]

    def test_absent_extracted_amount_is_an_amount_mismatch(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(description="COFFEE SHOP", amount=None)
        pair = self._pair(extracted, labels)
        assert pair.amount_ok is False
        assert pair_codes(pair, labels.rows[0], extracted) == ["AMOUNT_MISMATCH"]

    def test_truncated_description_is_a_proper_prefix(self):
        labels = _labels(_label(description="AMAZON ORDER 5678", amount="-45.00"))
        extracted = _extracted(description="AMAZON", amount=-45.00)
        pair = self._pair(extracted, labels)
        assert pair.description_ok is False
        assert pair_codes(pair, labels.rows[0], extracted) == ["DESCRIPTION_TRUNCATED"]

    def test_truncated_description_either_direction(self):
        labels = _labels(_label(description="AMAZON", amount="-45.00"))
        extracted = _extracted(description="AMAZON ORDER 5678", amount=-45.00)
        pair = self._pair(extracted, labels)
        assert pair_codes(pair, labels.rows[0], extracted) == ["DESCRIPTION_TRUNCATED"]

    def test_description_mismatch_is_not_a_prefix(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(description="TEA HOUSE", amount=-20.00)
        pair = self._pair(extracted, labels)
        assert pair_codes(pair, labels.rows[0], extracted) == ["DESCRIPTION_MISMATCH"]

    def test_direction_and_contra_errors(self):
        labels = _labels(_label(
            description="COFFEE SHOP", amount="-20.00", direction="outflow",
            contra="Checking Account"))
        extracted = _extracted(
            description="COFFEE SHOP", amount=-20.00, direction="inflow",
            contra="Credit Card")
        pair = self._pair(extracted, labels)
        assert pair_codes(pair, labels.rows[0], extracted) == [
            "DIRECTION_MISMATCH", "CONTRA_MISMATCH"]

    def test_currency_mismatch_row_code(self):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        extracted = _extracted(description="COFFEE SHOP", amount=-20.00, currency="EUR")
        pair = self._pair(extracted, labels, currency="CAD")
        assert pair.correct is True
        assert pair_codes(pair, labels.rows[0], extracted) == ["CURRENCY_MISMATCH"]

    def test_all_codes_in_field_order(self):
        labels = _labels(_label(
            date="2025-11-05", description="COFFEE SHOP", amount="-20.00",
            direction="outflow", contra="Checking Account"))
        extracted = _extracted(
            date="2025-11-07", description="TEA HOUSE", amount=20.00,
            direction="inflow", contra="Credit Card", currency="EUR")
        pair = Pair(
            label_index=0, extracted_index=0, similarity=0.2,
            date_ok=False, amount_ok=False, description_ok=False,
            description_close=False, direction_ok=False, contra_ok=False,
            correct=False, currency_ok=False)
        assert pair_codes(pair, labels.rows[0], extracted) == [
            "DATE_MISMATCH", "AMOUNT_SIGN", "DESCRIPTION_MISMATCH",
            "DIRECTION_MISMATCH", "CONTRA_MISMATCH", "CURRENCY_MISMATCH",
        ]


# ===========================================================================
# metric formulas (scripted producer through the real worksheet + ledger)
# ===========================================================================

class TestMetricFormulas:
    def test_perfect_producer(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        result, _ = _run_document(tmp_path, labels, rows=[_raw_row(amount=-20.0)])
        assert result["outcome"] == "rows"
        assert result["failure_code"] is None
        assert result["label_rows"] == 1
        assert result["extracted_rows"] == 1
        assert result["paired"] == 1
        assert result["missed"] == 0
        assert result["extra"] == 0
        assert result["correct_rows"] == 1
        assert result["recall"] == 1.0
        assert result["precision"] == 1.0
        assert result["row_accuracy"] == 1.0
        assert result["silent_wrong_rows"] == 0
        assert result["silent_wrong_rate"] == 0.0
        assert result["flagged_wrong_rows"] == 0
        assert result["mismatches"] == []
        assert result["codes"] == {}
        assert result["causes"] == {}
        assert result["state_counts"] == dict(ALL_STATES, Unverified=1)

    def test_wrong_ready_row_is_silent(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        row = _raw_row(
            description="TEA HOUSE", amount=-20.0,
            balance_check="ok", statement_balance=980.0, account_type="BANK")
        diagnostics = {
            "skipped_lines": [], "balance_mismatches": [],
            "oracle": "balance_chain", "rows_on_document": 1}
        result, _ = _run_document(
            tmp_path, labels, rows=[row], diagnostics=diagnostics)
        assert result["state_counts"]["Ready"] == 1
        assert result["paired"] == 1
        assert result["correct_rows"] == 0
        assert result["silent_wrong_rows"] == 1
        assert result["silent_wrong_rate"] == 1.0
        assert result["flagged_wrong_rows"] == 0
        assert result["mismatches"][0]["silent"] is True
        assert result["mismatches"][0]["state"] == "Ready"
        assert result["mismatches"][0]["codes"] == ["DESCRIPTION_MISMATCH"]

    def test_wrong_needs_a_check_row_is_flagged_not_silent(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        row = _raw_row(
            description="TEA HOUSE", amount=-20.0,
            balance_check="mismatch", balance_check_detail="off by 1.00")
        diagnostics = {
            "skipped_lines": [], "balance_mismatches": [
                {"date": "2025-11-05", "description": "TEA HOUSE", "detail": "off"}],
            "oracle": "balance_chain", "rows_on_document": 1}
        result, _ = _run_document(
            tmp_path, labels, rows=[row], diagnostics=diagnostics)
        assert result["state_counts"]["Needs a check"] == 1
        assert result["silent_wrong_rows"] == 0
        assert result["flagged_wrong_rows"] == 1
        assert result["mismatches"][0]["silent"] is False
        assert result["mismatches"][0]["state"] == "Needs a check"

    def test_wrong_cannot_post_row_is_flagged_not_silent(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        row = _raw_row(description="COFFEE SHOP", amount=0.0)
        result, _ = _run_document(tmp_path, labels, rows=[row])
        assert result["state_counts"]["Cannot post"] == 1
        assert result["paired"] == 1
        assert result["correct_rows"] == 0
        assert result["silent_wrong_rows"] == 0
        assert result["flagged_wrong_rows"] == 1
        assert result["mismatches"][0]["silent"] is False
        assert result["mismatches"][0]["state"] == "Cannot post"
        assert result["mismatches"][0]["codes"] == ["AMOUNT_MISMATCH"]

    def test_extra_default_postable_row_is_silent(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        rows = [
            _raw_row(description="COFFEE SHOP", amount=-20.0),
            _raw_row(description="MYSTERY CHARGE", amount=-5.0),
        ]
        result, _ = _run_document(tmp_path, labels, rows=rows)
        assert result["paired"] == 1
        assert result["correct_rows"] == 1
        assert result["extra"] == 1
        assert result["extracted_rows"] == 2
        assert result["precision"] == 0.5
        assert result["recall"] == 1.0
        assert result["row_accuracy"] == 1.0
        assert result["silent_wrong_rows"] == 1
        assert result["silent_wrong_rate"] == 1.0
        assert result["flagged_wrong_rows"] == 0
        assert result["codes"] == {"EXTRA_ROW": 1}
        extra = result["mismatches"][0]
        assert extra["extra_index"] == 0
        assert extra["extracted_index"] == 1
        assert extra["codes"] == ["EXTRA_ROW"]
        assert extra["silent"] is True
        assert extra["state"] == "Unverified"

    def test_zero_denominators_are_null(self, tmp_path):
        labels = _labels()
        result, _ = _run_document(tmp_path, labels)
        assert result["outcome"] == "empty"
        assert result["label_rows"] == 0
        assert result["extracted_rows"] == 0
        assert result["recall"] is None
        assert result["precision"] is None
        assert result["row_accuracy"] is None
        assert result["silent_wrong_rate"] is None
        assert result["silent_wrong_rows"] == 0

    def test_empty_labels_with_one_extra_row(self, tmp_path):
        labels = _labels()
        rows = [_raw_row(description="MYSTERY CHARGE", amount=-5.0)]
        result, _ = _run_document(tmp_path, labels, rows=rows)
        assert result["label_rows"] == 0
        assert result["extracted_rows"] == 1
        assert result["paired"] == 0
        assert result["extra"] == 1
        assert result["recall"] is None
        assert result["precision"] == 0.0
        assert result["row_accuracy"] is None
        assert result["silent_wrong_rate"] is None
        assert result["silent_wrong_rows"] == 1

    def test_silent_wrong_rate_can_exceed_one_with_extras(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        rows = [
            _raw_row(description="COFFEE SHOP", amount=-20.0),
            _raw_row(description="EXTRA ONE", amount=-1.0),
            _raw_row(description="EXTRA TWO", amount=-2.0),
        ]
        result, _ = _run_document(tmp_path, labels, rows=rows)
        assert result["paired"] == 1
        assert result["extra"] == 2
        assert result["silent_wrong_rows"] == 2
        assert result["silent_wrong_rate"] == 2.0
        assert result["precision"] == 0.333
        assert result["recall"] == 1.0
        assert result["row_accuracy"] == 1.0
        assert [entry["extra_index"] for entry in result["mismatches"]] == [0, 1]
        assert result["codes"] == {"EXTRA_ROW": 2}

    def test_two_default_postable_unverified_wrong_rows_are_silent(self, tmp_path):
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"),
            _label(date="2025-11-08", description="GROCERY STORE", amount="-45.00"),
        )
        rows = [
            _raw_row(date="2025-11-05", description="TEA HOUSE", amount=-20.0),
            _raw_row(date="2025-11-08", description="BAKERY", amount=-45.0),
        ]
        result, _ = _run_document(tmp_path, labels, rows=rows)
        assert result["state_counts"]["Unverified"] == 2
        assert result["paired"] == 2
        assert result["correct_rows"] == 0
        assert result["silent_wrong_rows"] == 2
        assert result["silent_wrong_rate"] == 1.0
        assert result["flagged_wrong_rows"] == 0
        assert result["recall"] == 1.0
        assert result["precision"] == 1.0
        assert result["row_accuracy"] == 0.0
        assert all(entry["silent"] is True for entry in result["mismatches"])

    def test_currency_mismatch_is_a_row_and_document_code(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        row = _raw_row(
            description="COFFEE SHOP", amount=-20.0, statement_currency="EUR")
        result, _ = _run_document(tmp_path, labels, rows=[row], currency="CAD")
        # 2b-1: the base-currency guard in lines_for_posting refuses the EUR
        # row against the CAD ledger, so the row is Cannot post -- flagged,
        # not default-postable.  The currency mismatch is still a row code and
        # a document code, the five compared fields are still correct (D4),
        # and the silent-wrong count is 0 now that the guard stops the row.
        assert result["correct_rows"] == 1  # five compared fields (D4)
        assert result["silent_wrong_rows"] == 0
        assert result["flagged_wrong_rows"] == 1
        assert result["codes"] == {"CURRENCY_MISMATCH": 2}
        assert result["mismatches"][0]["codes"] == ["CURRENCY_MISMATCH"]
        assert result["mismatches"][0]["silent"] is False
        assert result["mismatches"][0]["state"] == "Cannot post"
        assert result["state_counts"] == dict(ALL_STATES, **{"Cannot post": 1})


# ===========================================================================
# structured taxonomy: document codes, skipped-line causes, no message sniffing
# ===========================================================================

class TestTaxonomy:
    def test_unsupported_statement_error_code_becomes_failure_code(self, tmp_path):
        labels = _labels(_label())
        error = UnsupportedStatementError(
            "Unable to detect bank. Please choose the bank manually.")
        result, _ = _run_document(tmp_path, labels, error=error)
        assert result["outcome"] == "abstained"
        assert result["failure_code"] == "UNSUPPORTED_FORMAT"
        assert result["codes"] == {"UNSUPPORTED_FORMAT": 1}
        assert result["causes"] == {}
        assert result["mismatches"] == []
        assert result["label_rows"] == 1
        assert result["extracted_rows"] == 0
        assert result["paired"] == 0
        assert result["missed"] == 0
        assert result["recall"] is None
        assert result["row_accuracy"] is None
        assert result["silent_wrong_rate"] is None
        assert result["state_counts"] == ALL_STATES

    @pytest.mark.parametrize(
        "code", ["UNSUPPORTED_FORMAT", "LAYOUT_UNRESOLVED", "NO_TEXT_LAYER"])
    def test_producer_error_codes_pass_through(self, tmp_path, code):
        labels = _labels(_label())
        error = UnsupportedStatementError("some message", code=code)
        result, _ = _run_document(tmp_path, labels, error=error)
        assert result["outcome"] == "abstained"
        assert result["failure_code"] == code
        assert result["codes"] == {code: 1}

    def test_runtime_error_becomes_parse_error(self, tmp_path):
        labels = _labels(_label())
        error = RuntimeError("unexpected trouble")
        result, _ = _run_document(tmp_path, labels, error=error)
        assert result["outcome"] == "abstained"
        assert result["failure_code"] == "PARSE_ERROR"
        assert result["codes"] == {"PARSE_ERROR": 1}

    def test_error_message_text_is_never_classified(self, tmp_path):
        labels = _labels(_label())
        error = RuntimeError(
            "UNSUPPORTED_FORMAT ORACLE_MISMATCH CENSUS_MISMATCH "
            "MISSED_ROW AMOUNT_UNPARSEABLE WRAPPED_LINE")
        result, _ = _run_document(tmp_path, labels, error=error)
        assert result["outcome"] == "abstained"
        assert result["failure_code"] == "PARSE_ERROR"
        assert result["codes"] == {"PARSE_ERROR": 1}
        assert result["causes"] == {}
        assert result["mismatches"] == []

    @pytest.mark.parametrize(
        "skipped_code, expected_cause",
        [
            (None, "UNMATCHED_LINES"),
            ("WRAPPED_LINE", "WRAPPED_DESCRIPTION"),
            ("DATE_UNPARSEABLE", "DATE_FORMAT"),
            ("AMOUNT_UNPARSEABLE", "AMOUNT_FORMAT"),
            ("UNSUPPORTED_CREDIT_ROW", "UNSUPPORTED_CREDIT_ROW"),
            ("UNMATCHED_LINE", "UNMATCHED_LINES"),
            ("SOMETHING_ELSE", "UNMATCHED_LINES"),
        ],
    )
    def test_missed_row_cause_comes_from_the_skipped_code(
            self, tmp_path, skipped_code, expected_cause):
        labels = _labels(_label())
        skipped = {"line": "some line", "reason": "whatever the text says"}
        if skipped_code is not None:
            skipped["code"] = skipped_code
        diagnostics = {"skipped_lines": [skipped], "oracle": "none"}
        result, _ = _run_document(tmp_path, labels, diagnostics=diagnostics)
        assert result["outcome"] == "empty"
        assert result["missed"] == 1
        assert result["codes"] == {"MISSED_ROW": 1}
        assert result["causes"] == {expected_cause: 1}
        mismatch = result["mismatches"][0]
        assert mismatch["label_index"] == 0
        assert mismatch["codes"] == ["MISSED_ROW"]
        assert mismatch["cause"] == expected_cause
        assert mismatch["silent"] is False
        assert mismatch["state"] is None

    def test_skipped_reason_text_is_never_classified(self, tmp_path):
        labels = _labels(_label())
        skipped = {
            "line": "ORDER 5678",
            "reason": "WRAPPED_LINE UNSUPPORTED_CREDIT_ROW DATE_UNPARSEABLE "
                      "AMOUNT_UNPARSEABLE",
        }  # no structured code
        result, _ = _run_document(
            tmp_path, labels,
            diagnostics={"skipped_lines": [skipped], "oracle": "none"})
        assert result["causes"] == {"UNMATCHED_LINES": 1}

    def test_no_skipped_lines_and_no_rows_is_no_rows(self, tmp_path):
        labels = _labels(_label())
        result, _ = _run_document(tmp_path, labels)
        assert result["outcome"] == "empty"
        assert result["causes"] == {"NO_ROWS": 1}
        assert result["codes"] == {"MISSED_ROW": 1}

    def test_no_skipped_lines_with_rows_is_the_other_fallback(self, tmp_path):
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"),
            _label(date="2025-11-08", description="GROCERY STORE", amount="-45.00"),
        )
        rows = [_raw_row(date="2025-11-05", description="COFFEE SHOP", amount=-20.0)]
        result, _ = _run_document(tmp_path, labels, rows=rows)
        assert result["paired"] == 1
        assert result["missed"] == 1
        assert result["causes"] == {"OTHER": 1}
        assert result["mismatches"][0]["cause"] == "OTHER"

    def test_specific_skipped_cause_wins_over_generic(self, tmp_path):
        labels = _labels(_label())
        skipped = [
            {"line": "a", "reason": "x", "code": "UNMATCHED_LINE"},
            {"line": "b", "reason": "y", "code": "WRAPPED_LINE"},
        ]
        result, _ = _run_document(
            tmp_path, labels,
            diagnostics={"skipped_lines": skipped, "oracle": "none"})
        assert result["causes"] == {"WRAPPED_DESCRIPTION": 1}

    def test_census_mismatch_when_reported_differs_from_expected(self, tmp_path):
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"),
            _label(date="2025-11-08", description="GROCERY STORE", amount="-45.00"),
        )
        rows = [
            _raw_row(date="2025-11-05", description="COFFEE SHOP", amount=-20.0),
            _raw_row(date="2025-11-08", description="GROCERY STORE", amount=-45.0),
        ]
        diagnostics = {
            "skipped_lines": [], "oracle": "none", "rows_on_document": 3}
        result, _ = _run_document(tmp_path, labels, rows=rows, diagnostics=diagnostics)
        assert result["codes"] == {"CENSUS_MISMATCH": 1}
        assert result["census"] == {
            "expected": 2, "reported": 3, "rows_parsed": 2, "shortfall": 1,
            "status": "mismatch"}

    def test_census_mismatch_when_reported_fewer_than_rows_parsed(self, tmp_path):
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"),
            _label(date="2025-11-08", description="GROCERY STORE", amount="-45.00"),
        )
        rows = [
            _raw_row(date="2025-11-05", description="COFFEE SHOP", amount=-20.0),
            _raw_row(date="2025-11-08", description="GROCERY STORE", amount=-45.0),
        ]
        diagnostics = {
            "skipped_lines": [], "oracle": "none", "rows_on_document": 1}
        result, _ = _run_document(tmp_path, labels, rows=rows, diagnostics=diagnostics)
        assert result["codes"] == {"CENSUS_MISMATCH": 1}
        assert result["census"]["status"] == "mismatch"
        assert result["census"]["shortfall"] == 0

    def test_census_ok_and_unknown(self, tmp_path):
        labels = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        rows = [_raw_row(date="2025-11-05", description="COFFEE SHOP", amount=-20.0)]
        diagnostics = {
            "skipped_lines": [], "oracle": "none", "rows_on_document": 1}
        ok_result, _ = _run_document(tmp_path, labels, rows=rows, diagnostics=diagnostics)
        assert ok_result["census"] == {
            "expected": 1, "reported": 1, "rows_parsed": 1, "shortfall": 0,
            "status": "ok"}
        assert "CENSUS_MISMATCH" not in ok_result["codes"]
        unknown_result, _ = _run_document(tmp_path, labels, rows=rows)
        assert unknown_result["census"]["status"] == "unknown"
        assert unknown_result["census"]["reported"] is None
        assert unknown_result["census"]["shortfall"] is None
        assert "CENSUS_MISMATCH" not in unknown_result["codes"]

    def test_oracle_mismatch_only_when_rows_were_returned(self, tmp_path):
        labels = _labels(
            _label(description="COFFEE SHOP", amount="-20.00"),
            oracle="statement_total", expected_candidates=1)
        rows = [_raw_row(description="COFFEE SHOP", amount=-20.0)]
        diagnostics = {
            "skipped_lines": [], "oracle": "none", "rows_on_document": 1}
        result, _ = _run_document(tmp_path, labels, rows=rows, diagnostics=diagnostics)
        assert result["oracle_expected"] == "statement_total"
        assert result["oracle_reported"] == "none"
        assert result["codes"] == {"ORACLE_MISMATCH": 1}
        assert result["correct_rows"] == 1

        # Same oracle mismatch, but zero rows returned -> not checked, no code.
        empty, _ = _run_document(
            tmp_path, labels, rows=[], diagnostics={
                "skipped_lines": [], "oracle": "none"})
        assert empty["oracle_expected"] == "statement_total"
        assert empty["oracle_reported"] == "none"
        assert "ORACLE_MISMATCH" not in empty["codes"]
        assert empty["codes"] == {"MISSED_ROW": 1}

    def test_oracle_match_has_no_code(self, tmp_path):
        labels = _labels(
            _label(description="COFFEE SHOP", amount="-20.00"),
            oracle="balance_chain", expected_candidates=1)
        row = _raw_row(
            description="COFFEE SHOP", amount=-20.0, account_type="BANK",
            balance_check="ok", balance=980.0, statement_balance=980.0)
        diagnostics = {
            "skipped_lines": [], "oracle": "balance_chain",
            "rows_on_document": 1}
        result, _ = _run_document(tmp_path, labels, rows=[row], diagnostics=diagnostics)
        assert result["oracle_reported"] == "balance_chain"
        assert result["codes"] == {}
        assert result["state_counts"]["Ready"] == 1

    def test_abstained_document_has_no_row_codes(self, tmp_path):
        labels = _labels(
            _label(date="2025-11-05", description="A", amount="-20.00"),
            _label(date="2025-11-08", description="B", amount="-45.00"))
        result, _ = _run_document(
            tmp_path, labels,
            error=UnsupportedStatementError("nope", code="UNSUPPORTED_FORMAT"))
        assert result["codes"] == {"UNSUPPORTED_FORMAT": 1}
        assert result["missed"] == 0
        assert result["causes"] == {}
        assert result["mismatches"] == []


# ===========================================================================
# abstention scoring, attempt definition, summaries
# ===========================================================================

class TestAbstentionAndSummary:
    def _corpus(self, tmp_path, specs):
        """specs: [(doc_id, expected_outcome, labels, rows, error)]."""
        root = tmp_path / "abstention_corpus"
        documents = []
        entries = {}
        for doc_id, expected_outcome, labels, rows, error in specs:
            labels = DocLabels(
                document_id=doc_id, rows=labels.rows,
                opening_balance=labels.opening_balance,
                closing_balance=labels.closing_balance,
                expected_candidates=labels.expected_candidates,
                oracle=labels.oracle)
            doc = _make_doc(
                root, labels, doc_id=doc_id, expected_outcome=expected_outcome)
            documents.append(doc)
            if error is not None:
                entries[f"{doc_id}.pdf"] = error
            else:
                entries[f"{doc_id}.pdf"] = (
                    rows, {"skipped_lines": [], "oracle": "none"})
        corpus = Corpus(root=root, id="scripted_corpus", documents=documents,
                        digest="scripted-digest")
        source = _DispatchSource(entries)
        return corpus, source

    def test_attempted_means_outcome_rows_or_empty(self, tmp_path):
        one = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        empty_labels = _labels()
        error = UnsupportedStatementError("nope", code="UNSUPPORTED_FORMAT")
        corpus, source = self._corpus(tmp_path, [
            ("ok_rows", "rows", one, [_raw_row()], None),
            ("clean_empty", "rows", empty_labels, [], None),
            ("failed_rows", "rows", one, [], error),
            ("ok_abstain", "abstain", one, [], error),
            ("missed_abstain", "abstain", one, [_raw_row()], None),
        ])
        report = evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: source})
        summary = report["producers"]["scripted"]["summary"]
        docs = report["producers"]["scripted"]["documents"]
        assert docs["ok_rows"]["outcome"] == "rows"
        assert docs["clean_empty"]["outcome"] == "empty"
        assert docs["failed_rows"]["outcome"] == "abstained"
        assert docs["ok_abstain"]["outcome"] == "abstained"
        assert docs["missed_abstain"]["outcome"] == "rows"
        # attempted = rows + empty; abstained docs have no recall denominator.
        assert summary["attempted_docs"] == 3
        assert summary["abstained_docs"] == 2
        assert summary["label_rows"] == 2  # ok_rows + clean_empty + missed_abstain
        assert summary["extracted_rows"] == 2
        assert summary["paired"] == 2
        assert summary["correct_rows"] == 2
        assert summary["recall"] == 1.0
        assert summary["precision"] == 1.0
        assert summary["row_accuracy"] == 1.0
        assert summary["abstention_ok"] == 1
        assert summary["abstention_unexpected"] == 1
        assert summary["abstention_missing"] == 1
        assert summary["expected_abstain_docs"] == 2
        assert summary["expected_rows_docs"] == 3
        assert summary["silent_wrong_rows"] == 0
        assert summary["failure_counts"] == {"UNSUPPORTED_FORMAT": 2}

    def test_summary_state_counts_and_failure_counts_aggregate(self, tmp_path):
        one = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        error = UnsupportedStatementError("nope", code="LAYOUT_UNRESOLVED")
        corpus, source = self._corpus(tmp_path, [
            ("good", "rows", one, [_raw_row()], None),
            ("fail", "rows", one, [], error),
            ("extra", "rows", one, [
                _raw_row(),
                _raw_row(description="MYSTERY", amount=-1.0)], None),
        ])
        report = evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: source})
        summary = report["producers"]["scripted"]["summary"]
        assert summary["failure_counts"] == {"LAYOUT_UNRESOLVED": 1, "EXTRA_ROW": 1}
        assert summary["state_counts"] == dict(ALL_STATES, Unverified=3)
        assert summary["silent_wrong_rows"] == 1
        assert summary["silent_wrong_docs"] == 1
        assert summary["silent_wrong_rate"] == 0.5
        assert summary["flagged_wrong_rows"] == 0
        assert summary["census_unknown"] == 2  # attempted docs only; "fail" abstained
        assert summary["census_ok"] == 0
        assert summary["census_mismatch"] == 0
        assert summary["oracle_checked"] == 2
        assert summary["oracle_mismatch"] == 0

    def test_latency_and_peak_summary_shape(self, tmp_path):
        one = _labels(_label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        corpus, source = self._corpus(tmp_path, [
            ("a", "rows", one, [_raw_row()], None),
            ("b", "rows", one, [_raw_row()], None),
        ])
        report = evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: source})
        summary = report["producers"]["scripted"]["summary"]
        docs = report["producers"]["scripted"]["documents"]
        latency = summary["latency_ms"]
        assert set(latency) == {"total", "median", "max", "large_doc"}
        values = [docs[doc_id]["latency_ms"] for doc_id in ("a", "b")]
        assert latency["total"] == round(sum(values), 2)
        assert latency["max"] == max(values)
        assert latency["median"] == round((values[0] + values[1]) / 2, 2)
        assert latency["large_doc"] == docs["a"]["latency_ms"]  # most label rows; tie -> first
        peak = summary["peak_python_mb"]
        assert set(peak) == {"max"}
        assert peak["max"] == max(docs["a"]["peak_python_mb"], docs["b"]["peak_python_mb"])


# ===========================================================================
# real throwaway GeneralLedger (no stub, nothing outside the temp directory)
# ===========================================================================

class TestThrowawayLedger:
    def test_make_evaluation_ledger_is_real_and_removed(self, tmp_path):
        ledger, tmp = make_evaluation_ledger("CAD")
        try:
            assert ledger.base_currency == "CAD"
            assert "Checking Account" in ledger.accounts
            assert "Credit Card" in ledger.accounts
            assert Path(tmp.name).is_dir()
            # The temp ledger is fresh: no transactions.
            assert ledger.transactions == []
            tmp_name = Path(tmp.name)
        finally:
            ledger.close()
            tmp.cleanup()
        assert not tmp_name.exists()

    def test_make_evaluation_ledger_uses_the_document_currency(self):
        ledger, tmp = make_evaluation_ledger("EUR")
        try:
            assert ledger.base_currency == "EUR"
            # Default accounts follow the base currency.
            assert all(
                account.currency in (None, "EUR")
                for account in ledger.accounts.values())
        finally:
            ledger.close()
            tmp.cleanup()

    def test_prepare_worksheet_with_real_ledger_has_no_file_error(self, tmp_path):
        root = tmp_path / "ledger_corpus"
        labels = _labels(_label(
            date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        doc = _make_doc(root, labels, doc_id="one_row")
        ledger, tmp = make_evaluation_ledger("CAD")
        try:
            source = _Source(rows=[_raw_row()])
            data = prepare_worksheet(
                [str(root / doc.file)], ledger, row_source=source,
                bank=doc.bank, statement_type=doc.statement_type)
            assert len(data.files) == 1
            assert data.files[0].error is None
            assert data.files[0].failure_code is None
            assert data.files[0].rows_parsed == 1
            assert len(data.rows) == 1
            assert data.rows[0].state == "Unverified"
        finally:
            ledger.close()
            tmp.cleanup()

    def test_one_row_producer_through_evaluate_document(self, tmp_path):
        labels = _labels(_label(
            date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        result, source = _run_document(
            tmp_path, labels,
            rows=[_raw_row(date="2025-11-05", description="COFFEE SHOP", amount=-20.0)],
            statement_type="bank")
        assert result["failure_code"] is None
        assert result["outcome"] == "rows"
        assert result["correct_rows"] == 1
        assert result["mismatches"] == []
        assert source.calls and source.calls[0]["bank"] is None
        assert source.calls[0]["statement_type"] == "bank"

    def test_document_bank_and_statement_type_are_forwarded(self, tmp_path):
        labels = _labels(_label())
        root = tmp_path / "forward_corpus"
        doc = _make_doc(
            root, labels, bank="cibc", statement_type="credit_card",
            layout="cibc_credit_card")
        source = _Source(rows=[])
        evaluate_document("scripted", doc, root, lambda: source)
        assert source.calls[0]["bank"] == "cibc"
        assert source.calls[0]["statement_type"] == "credit_card"


# ===========================================================================
# the synthetic baseline (deterministic producer)
# ===========================================================================

class TestDeterministicBaseline:
    def test_summary_matches_the_recorded_baseline(self, baseline_report):
        producer = baseline_report["producers"]["deterministic"]
        summary = producer["summary"]
        for key, expected in VERIFICATION.items():
            assert summary[key] == expected, (key, summary[key], expected)
        assert summary["documents"] == 16
        assert summary["expected_abstain_docs"] == 2
        assert summary["expected_rows_docs"] == 14
        assert summary["abstained_docs"] == 10
        assert summary["extra"] == 0
        assert summary["state_counts"] == {
            "Ready": 6,
            "Unverified": 9,
            "Needs a check": 0,
            "Cannot post": 0,
            "Already imported": 0,
            "Possible match": 0,
        }
        assert summary["failure_counts"] == {
            "DESCRIPTION_TRUNCATED": 2,
            "MISSED_ROW": 3,
            "ORACLE_MISMATCH": 1,
            "UNSUPPORTED_FORMAT": 10,
        }
        assert summary["cause_counts"] == {"UNMATCHED_LINES": 3}

    def test_documents_appear_in_manifest_order(self, baseline_report):
        docs = baseline_report["producers"]["deterministic"]["documents"]
        assert list(docs) == EXPECTED_IDS
        for doc_id, result in docs.items():
            assert result["id"] == doc_id
            assert result["producer"] == "deterministic"

    def test_clean_cibc_and_tangerine_rows(self, baseline_report):
        docs = baseline_report["producers"]["deterministic"]["documents"]
        clean_cibc = docs["cibc_credit_clean"]
        assert clean_cibc["outcome"] == "rows"
        assert clean_cibc["failure_code"] is None
        assert clean_cibc["label_rows"] == 3
        assert clean_cibc["extracted_rows"] == 3
        assert clean_cibc["paired"] == 3
        assert clean_cibc["correct_rows"] == 3
        assert clean_cibc["recall"] == 1.0
        assert clean_cibc["precision"] == 1.0
        assert clean_cibc["row_accuracy"] == 1.0
        assert clean_cibc["silent_wrong_rows"] == 0
        assert clean_cibc["codes"] == {}
        assert clean_cibc["causes"] == {}
        assert clean_cibc["mismatches"] == []
        assert clean_cibc["state_counts"] == dict(ALL_STATES, Unverified=3)
        assert clean_cibc["oracle_expected"] == "none"
        assert clean_cibc["oracle_reported"] == "none"
        assert clean_cibc["census"]["status"] == "unknown"

        clean_bank = docs["tangerine_bank_clean"]
        assert clean_bank["paired"] == 3
        assert clean_bank["correct_rows"] == 3
        assert clean_bank["state_counts"] == dict(ALL_STATES, Ready=3)
        assert clean_bank["oracle_expected"] == "balance_chain"
        assert clean_bank["oracle_reported"] == "balance_chain"
        assert clean_bank["census"] == {
            "expected": 3, "reported": 3, "rows_parsed": 3,
            "shortfall": 0, "status": "ok"}
        assert clean_bank["codes"] == {}

    def test_wrapped_cibc_row_is_silent_wrong_truncated(self, baseline_report):
        result = baseline_report["producers"]["deterministic"]["documents"][
            "cibc_credit_wrapped"]
        assert result["outcome"] == "rows"
        assert result["label_rows"] == 3
        assert result["extracted_rows"] == 3
        assert result["paired"] == 3
        assert result["correct_rows"] == 2
        assert result["recall"] == 1.0
        assert result["precision"] == 1.0
        assert result["row_accuracy"] == 0.667
        assert result["silent_wrong_rows"] == 1
        assert result["silent_wrong_rate"] == 0.333
        assert result["flagged_wrong_rows"] == 0
        assert result["codes"] == {"DESCRIPTION_TRUNCATED": 1}
        assert result["causes"] == {}
        assert len(result["mismatches"]) == 1
        mismatch = result["mismatches"][0]
        assert mismatch["label_index"] == 1
        assert mismatch["extracted_index"] == 1
        assert mismatch["codes"] == ["DESCRIPTION_TRUNCATED"]
        assert mismatch["cause"] is None
        assert mismatch["silent"] is True
        assert mismatch["state"] == "Unverified"
        assert "label_description" not in mismatch
        assert "extracted_description" not in mismatch
        assert result["state_counts"] == dict(ALL_STATES, Unverified=3)

    def test_wrapped_tangerine_bank_row_is_silent_wrong_truncated(self, baseline_report):
        result = baseline_report["producers"]["deterministic"]["documents"][
            "tangerine_bank_wrapped"]
        assert result["paired"] == 3
        assert result["correct_rows"] == 2
        assert result["row_accuracy"] == 0.667
        assert result["silent_wrong_rows"] == 1
        assert result["codes"] == {"DESCRIPTION_TRUNCATED": 1}
        mismatch = result["mismatches"][0]
        assert mismatch["label_index"] == 1
        assert mismatch["extracted_index"] == 1
        assert mismatch["codes"] == ["DESCRIPTION_TRUNCATED"]
        assert mismatch["silent"] is True
        assert mismatch["state"] == "Ready"
        assert result["state_counts"] == dict(ALL_STATES, Ready=3)
        assert result["census"]["status"] == "ok"

    def test_tangerine_credit_total_has_oracle_mismatch_only(self, baseline_report):
        result = baseline_report["producers"]["deterministic"]["documents"][
            "tangerine_credit_total"]
        assert result["outcome"] == "rows"
        assert result["failure_code"] is None
        assert result["oracle_expected"] == "statement_total"
        assert result["oracle_reported"] == "none"
        assert result["codes"] == {"ORACLE_MISMATCH": 1}
        assert result["causes"] == {}
        assert result["mismatches"] == []
        assert result["extracted_rows"] == 3
        assert result["paired"] == 3
        assert result["correct_rows"] == 3
        assert result["silent_wrong_rows"] == 0
        assert result["state_counts"] == dict(ALL_STATES, Unverified=3)
        assert result["census"]["status"] == "unknown"

    def test_cibc_payee_decoy_is_attempted_empty_with_three_missed_rows(
            self, baseline_report):
        result = baseline_report["producers"]["deterministic"]["documents"][
            "generic_credit_card_cibc_payee"]
        assert result["outcome"] == "empty"
        assert result["failure_code"] is None
        assert result["label_rows"] == 3
        assert result["extracted_rows"] == 0
        assert result["paired"] == 0
        assert result["missed"] == 3
        assert result["extra"] == 0
        assert result["correct_rows"] == 0
        assert result["recall"] == 0.0
        assert result["precision"] is None
        assert result["row_accuracy"] == 0.0
        assert result["silent_wrong_rows"] == 0
        assert result["silent_wrong_rate"] == 0.0
        assert result["flagged_wrong_rows"] == 0
        assert result["state_counts"] == ALL_STATES
        assert result["codes"] == {"MISSED_ROW": 3}
        assert result["causes"] == {"UNMATCHED_LINES": 3}
        assert result["oracle_expected"] == "statement_total"
        assert result["oracle_reported"] == "none"
        assert len(result["mismatches"]) == 3
        for index, mismatch in enumerate(result["mismatches"]):
            assert mismatch["label_index"] == index
            assert mismatch["codes"] == ["MISSED_ROW"]
            assert mismatch["cause"] == "UNMATCHED_LINES"
            assert mismatch["silent"] is False
            assert mismatch["state"] is None

    @pytest.mark.parametrize(
        "doc_id, label_rows",
        [
            ("generic_bank_columns", 4),
            ("generic_bank_multipage", 8),
            ("generic_bank_large", 350),
            ("generic_bank_jitter", 4),
            ("european_comma_bank", 4),
            ("cr_dr_bank", 3),
            ("generic_credit_card_columns", 3),
            ("generic_credit_card_mismatch", 3),
            ("headerless_ambiguous", 3),
        ],
    )
    def test_unsupported_generic_documents_abstain_with_unsupported_format(
            self, baseline_report, doc_id, label_rows):
        result = baseline_report["producers"]["deterministic"]["documents"][doc_id]
        assert result["outcome"] == "abstained"
        assert result["failure_code"] == "UNSUPPORTED_FORMAT"
        assert result["codes"] == {"UNSUPPORTED_FORMAT": 1}
        assert result["causes"] == {}
        assert result["mismatches"] == []
        assert result["label_rows"] == label_rows
        assert result["extracted_rows"] == 0
        assert result["paired"] == 0
        assert result["missed"] == 0
        assert result["extra"] == 0
        assert result["correct_rows"] == 0
        assert result["recall"] is None
        assert result["precision"] is None
        assert result["row_accuracy"] is None
        assert result["silent_wrong_rows"] == 0
        assert result["silent_wrong_rate"] is None
        assert result["state_counts"] == ALL_STATES
        assert result["census"]["status"] == "unknown"
        assert result["census"]["expected"] == label_rows
        assert result["census"]["reported"] is None
        assert result["census"]["rows_parsed"] == 0
        assert result["census"]["shortfall"] is None

    def test_scanned_empty_abstains_with_unsupported_format(self, baseline_report):
        result = baseline_report["producers"]["deterministic"]["documents"]["scanned_empty"]
        assert result["outcome"] == "abstained"
        assert result["failure_code"] == "UNSUPPORTED_FORMAT"
        assert result["label_rows"] == 0
        assert result["extracted_rows"] == 0
        assert result["census"] == {
            "expected": 0, "reported": None, "rows_parsed": 0,
            "shortfall": None, "status": "unknown"}
        assert result["recall"] is None

    def test_large_document_is_parsed_in_reasonable_time(self, baseline_report):
        docs = baseline_report["producers"]["deterministic"]["documents"]
        large = docs["generic_bank_large"]
        assert large["label_rows"] == 350
        assert large["outcome"] == "abstained"
        summary = baseline_report["producers"]["deterministic"]["summary"]
        assert summary["latency_ms"]["large_doc"] == large["latency_ms"]
        assert summary["latency_ms"]["max"] >= large["latency_ms"]
        assert summary["latency_ms"]["total"] >= summary["latency_ms"]["max"]
        assert summary["peak_python_mb"]["max"] >= large["peak_python_mb"]
        # Design budget for the 350-row document (reported, not a hard gate).
        assert large["latency_ms"] < 20_000
        assert large["peak_python_mb"] < 250


# ===========================================================================
# report shape, bar block, determinism, Markdown
# ===========================================================================

class TestReport:
    def test_report_top_level_shape(self, baseline_report, synthetic_corpus):
        report = baseline_report
        assert report["schema_version"] == 1
        assert report["evaluator"] == "statement_eval/1"
        # 2b-1: the shipped templates are digested (SHA-256 hex, non-empty).
        assert report["templates_digest"] == templates_digest()
        assert templates_digest() != ""
        assert len(templates_digest()) == 64
        assert int(templates_digest(), 16) >= 0
        assert report["corpus"]["id"] == synthetic_corpus.id
        assert report["corpus"]["digest"] == synthetic_corpus.digest
        assert report["corpus"]["expected_abstain_docs"] == 2
        assert report["corpus"]["expected_rows_docs"] == 14
        assert report["corpus"]["documents"] == [
            {
                "id": spec["id"],
                "layout": spec["layout"],
                "expected_outcome": spec["expected_outcome"],
            }
            for spec in SYNTHETIC_SPECS
        ]
        assert report["tools"] == {
            "reportlab": reportlab.Version,
            "pdfplumber": pdfplumber.__version__,
        }
        assert list(report["producers"]) == ["deterministic"]
        assert report["taxonomy"] == {
            "row_codes": [
                "MISSED_ROW", "EXTRA_ROW", "DATE_MISMATCH", "AMOUNT_MISMATCH",
                "AMOUNT_SIGN", "DESCRIPTION_MISMATCH", "DESCRIPTION_TRUNCATED",
                "DIRECTION_MISMATCH", "CONTRA_MISMATCH", "CURRENCY_MISMATCH",
            ],
            "document_codes": [
                "UNSUPPORTED_FORMAT", "LAYOUT_UNRESOLVED", "NO_TEXT_LAYER",
                "PARSE_ERROR", "CENSUS_MISMATCH", "ORACLE_MISMATCH",
                "CURRENCY_MISMATCH",
            ],
            "causes": [
                "WRAPPED_DESCRIPTION", "DATE_FORMAT", "AMOUNT_FORMAT",
                "UNSUPPORTED_CREDIT_ROW", "UNMATCHED_LINES", "NO_ROWS", "OTHER",
            ],
        }
        assert report["taxonomy"]["row_codes"] == ROW_CODES
        assert report["taxonomy"]["document_codes"] == DOCUMENT_CODES
        assert report["taxonomy"]["causes"] == MISSED_ROW_CAUSES
        assert report["bar"] == {
            "applies_to": ["template", "positional", "auto"],
            "thresholds": BAR_THRESHOLDS,
            "producers": {},
            "pass": None,
        }

    def test_report_contains_no_timestamps(self, baseline_report):
        text = json.dumps(baseline_report)
        assert "timestamp" not in text.lower()
        assert "generated_at" not in text.lower()
        assert "created_at" not in text.lower()
        today = datetime.now().strftime("%Y-%m-%d")
        assert today not in text

    def test_report_omits_row_text_by_default(self, baseline_report):
        text = json.dumps(baseline_report)
        assert "AMAZON ORDER 5678" not in text
        assert "AMAZON" not in text
        assert "COFFEE" not in text
        assert "ORDER 5678" not in text
        for result in baseline_report["producers"]["deterministic"]["documents"].values():
            for mismatch in result["mismatches"]:
                assert "label_description" not in mismatch
                assert "extracted_description" not in mismatch

    def test_report_is_deterministic_except_performance_fields(
            self, baseline_report, synthetic_corpus):
        second = evaluate_corpus(synthetic_corpus, ["deterministic"])
        assert _normalise(second) == _normalise(baseline_report)

    def test_show_examples_includes_row_text_only_when_asked(self, tmp_path):
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP", amount="-20.00"))
        rows = [_raw_row(
            date="2025-11-05", description="TEA HOUSE", amount=-20.0)]
        default, _ = _run_document(tmp_path, labels, rows=rows)
        examples, _ = _run_document(
            tmp_path, labels, rows=rows, show_examples=True)
        default_mismatch = default["mismatches"][0]
        example_mismatch = examples["mismatches"][0]
        assert "label_description" not in default_mismatch
        assert "extracted_description" not in default_mismatch
        assert example_mismatch["label_description"] == "COFFEE SHOP"
        assert example_mismatch["extracted_description"] == "TEA HOUSE"
        assert example_mismatch["label_date"] == "2025-11-05"
        assert example_mismatch["extracted_date"] == "2025-11-05"
        assert example_mismatch["codes"] == default_mismatch["codes"]
        assert example_mismatch["silent"] is default_mismatch["silent"] is True

    def test_markdown_shape_and_how_to_read(self, baseline_report):
        markdown = render_markdown(baseline_report)
        assert "Statement measurement report" in markdown
        assert "cognifinance_statements_synthetic_v1" in markdown
        assert baseline_report["corpus"]["digest"] in markdown
        assert "Bar check" in markdown
        assert "deterministic" in markdown
        assert "cibc_credit_wrapped" in markdown
        assert "tangerine_bank_wrapped" in markdown
        assert "UNSUPPORTED_FORMAT" in markdown
        assert "MISSED_ROW" in markdown
        assert "UNMATCHED_LINES" in markdown
        assert "Silent-wrong" in markdown
        assert "How to read" in markdown
        # Pairing vs field accuracy, silent definition, abstention, synthetic limits.
        assert "pair" in markdown.lower()
        assert "row_accuracy" in markdown
        assert "abstention" in markdown.lower()
        assert "synthetic" in markdown.lower()
        # No row text by default.
        assert "AMAZON" not in markdown
        assert "COFFEE" not in markdown

    def test_markdown_with_examples_shows_text(self, tmp_path):
        labels = _labels(_label(description="COFFEE SHOP", amount="-20.00"))
        root = tmp_path / "md_corpus"
        doc = _make_doc(root, labels, doc_id="md_doc")
        source = _Source(rows=[_raw_row(description="TEA HOUSE", amount=-20.0)])
        corpus = Corpus(root=root, id="md_corpus", documents=[doc],
                        digest="md-digest")
        report = evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: source},
            show_examples=True)
        markdown = render_markdown(report, show_examples=True)
        assert "COFFEE SHOP" in markdown
        assert "TEA HOUSE" in markdown
        # Without examples the same report shape prints no text.
        default_report = evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: _Source(
                rows=[_raw_row(description="TEA HOUSE", amount=-20.0)])})
        default_markdown = render_markdown(default_report)
        assert "COFFEE SHOP" not in default_markdown
        assert "TEA HOUSE" not in default_markdown


# ===========================================================================
# bar block
# ===========================================================================

def _good_summary(**overrides):
    summary = {
        "documents": 16,
        "expected_abstain_docs": 2,
        "expected_rows_docs": 14,
        "attempted_docs": 14,
        "abstained_docs": 2,
        "label_rows": 397,
        "extracted_rows": 397,
        "paired": 397,
        "missed": 0,
        "extra": 0,
        "correct_rows": 397,
        "recall": 1.0,
        "precision": 1.0,
        "f1": 1.0,
        "row_accuracy": 1.0,
        "row_accuracy_min_doc": 1.0,
        "silent_wrong_rows": 0,
        "silent_wrong_docs": 0,
        "silent_wrong_rate": 0.0,
        "flagged_wrong_rows": 0,
        "abstention_ok": 2,
        "abstention_unexpected": 0,
        "abstention_missing": 0,
        "census_ok": 14,
        "census_mismatch": 0,
        "census_unknown": 0,
        "oracle_checked": 14,
        "oracle_mismatch": 0,
        "state_counts": {
            "Ready": 376, "Unverified": 18, "Needs a check": 0,
            "Cannot post": 3, "Already imported": 0, "Possible match": 0,
        },
        "failure_counts": {"LAYOUT_UNRESOLVED": 1, "NO_TEXT_LAYER": 1},
        "cause_counts": {},
        "latency_ms": {"total": 1.0, "median": 1.0, "max": 1.0, "large_doc": 1.0},
        "peak_python_mb": {"max": 1.0},
    }
    summary.update(overrides)
    return summary


class TestBarBlock:
    def test_thresholds_are_the_design_ones(self):
        assert BAR_APPLIES_TO == ["template", "positional", "auto"]
        assert BAR_THRESHOLDS == {
            "silent_wrong_rows": 0,
            "silent_wrong_docs": 0,
            "row_accuracy_min_doc": 0.95,
            "recall": 0.98,
            "precision": 0.98,
            "abstention_unexpected": 0,
            "abstention_missing": 0,
            "abstention_ok": "expected_abstain_docs",
            "state_counts": {"Ready": 376, "Unverified": 18, "Cannot post": 3},
            "forbidden_codes": [
                "CENSUS_MISMATCH", "ORACLE_MISMATCH", "CURRENCY_MISMATCH",
                "PARSE_ERROR",
            ],
        }

    def test_no_producer_subject_to_the_bar_gives_pass_null(self):
        bar = build_bar({"deterministic": _good_summary()})
        assert bar["applies_to"] == BAR_APPLIES_TO
        assert bar["thresholds"] == BAR_THRESHOLDS
        assert bar["producers"] == {}
        assert bar["pass"] is None

    def test_empty_registry_gives_pass_null(self):
        bar = build_bar({})
        assert bar["producers"] == {}
        assert bar["pass"] is None

    def test_all_three_good_producers_pass(self):
        bar = build_bar({
            "template": _good_summary(),
            "positional": _good_summary(),
            "auto": _good_summary(),
            "deterministic": _good_summary(silent_wrong_rows=9),
        })
        assert set(bar["producers"]) == {"template", "positional", "auto"}
        for name in ("template", "positional", "auto"):
            entry = bar["producers"][name]
            assert entry["pass"] is True
            assert set(entry["checks"]) == set(BAR_THRESHOLDS)
            for check_name, check in entry["checks"].items():
                assert set(check) == {"value", "threshold", "pass"}, check_name
                assert check["pass"] is True, (name, check_name, check)
        assert bar["pass"] is True

    def test_one_failing_producer_fails_the_overall_gate(self):
        bar = build_bar({
            "template": _good_summary(),
            "positional": _good_summary(silent_wrong_rows=1),
            "auto": _good_summary(),
        })
        assert bar["producers"]["template"]["pass"] is True
        assert bar["producers"]["positional"]["pass"] is False
        assert bar["producers"]["positional"]["checks"]["silent_wrong_rows"]["pass"] is False
        assert bar["producers"]["positional"]["checks"]["silent_wrong_rows"]["value"] == 1
        assert bar["producers"]["positional"]["checks"]["silent_wrong_rows"]["threshold"] == 0
        assert bar["producers"]["auto"]["pass"] is True
        assert bar["pass"] is False

    def test_only_auto_registered_can_pass(self):
        bar = build_bar({"auto": _good_summary()})
        assert set(bar["producers"]) == {"auto"}
        assert bar["pass"] is True

    def test_bar_checks_each_threshold(self):
        failing_cases = [
            ({"silent_wrong_rows": 1}, "silent_wrong_rows"),
            ({"silent_wrong_docs": 1}, "silent_wrong_docs"),
            ({"row_accuracy_min_doc": 0.94}, "row_accuracy_min_doc"),
            ({"recall": 0.97}, "recall"),
            ({"precision": 0.97}, "precision"),
            ({"abstention_unexpected": 1}, "abstention_unexpected"),
            ({"abstention_missing": 1}, "abstention_missing"),
            ({"abstention_ok": 1}, "abstention_ok"),
            ({"state_counts": {
                "Ready": 375, "Unverified": 18, "Needs a check": 0,
                "Cannot post": 3, "Already imported": 0, "Possible match": 0}},
             "state_counts"),
            ({"state_counts": {
                "Ready": 376, "Unverified": 18, "Needs a check": 1,
                "Cannot post": 3, "Already imported": 0, "Possible match": 0}},
             "state_counts"),
            ({"failure_counts": {
                "LAYOUT_UNRESOLVED": 1, "NO_TEXT_LAYER": 1, "CENSUS_MISMATCH": 1}},
             "forbidden_codes"),
            ({"failure_counts": {
                "LAYOUT_UNRESOLVED": 1, "NO_TEXT_LAYER": 1, "ORACLE_MISMATCH": 1}},
             "forbidden_codes"),
            ({"failure_counts": {
                "LAYOUT_UNRESOLVED": 1, "NO_TEXT_LAYER": 1, "CURRENCY_MISMATCH": 1}},
             "forbidden_codes"),
            ({"failure_counts": {
                "LAYOUT_UNRESOLVED": 1, "NO_TEXT_LAYER": 1, "PARSE_ERROR": 1}},
             "forbidden_codes"),
        ]
        for overrides, check_name in failing_cases:
            bar = build_bar({"auto": _good_summary(**overrides)})
            assert bar["producers"]["auto"]["checks"][check_name]["pass"] is False, (
                check_name, overrides)
            assert bar["pass"] is False, (check_name, overrides)

    def test_null_metrics_fail_the_bar(self):
        bar = build_bar({"auto": _good_summary(
            recall=None, precision=None, row_accuracy_min_doc=None)})
        checks = bar["producers"]["auto"]["checks"]
        assert checks["recall"]["pass"] is False
        assert checks["precision"]["pass"] is False
        assert checks["row_accuracy_min_doc"]["pass"] is False
        assert bar["pass"] is False


# ===========================================================================
# CLI: synthetic run, --validate-corpus, --write-fixtures/--corpus, refusals
# ===========================================================================

class TestCli:
    def test_synthetic_json_and_md(self, tmp_path, capsys, baseline_report):
        # Only the deterministic baseline is selected: the bar has no
        # applicable producer, so its overall pass is null (the 2a shape).
        json_path = tmp_path / "out" / "report.json"
        md_path = tmp_path / "out" / "report.md"
        exit_code = main([
            "--synthetic", "--producer", "deterministic", "--json",
            str(json_path), "--md", str(md_path)])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        assert json_path.is_file()
        assert md_path.is_file()
        report = json.loads(json_path.read_text(encoding="utf-8"))
        summary = report["producers"]["deterministic"]["summary"]
        for key, expected in VERIFICATION.items():
            assert summary[key] == expected, key
        assert report["corpus"]["id"] == "cognifinance_statements_synthetic_v1"
        assert report["bar"]["pass"] is None
        assert report["bar"]["producers"] == {}
        assert report["templates_digest"] == templates_digest() != ""
        assert "deterministic" in captured.out
        assert "attempted" in captured.out.lower() or "Attempted" in captured.out
        assert "0.833" in captured.out
        assert "deterministic" in md_path.read_text(encoding="utf-8")
        # The CLI report matches the in-process baseline shape.
        assert _normalise(report) == _normalise(baseline_report)

    def test_2b1_harness_run_with_all_four_producers(
            self, tmp_path, capsys, all_producers_report):
        # THE 2b-1 comparison command: deterministic, template, positional and
        # auto; the bar is evaluated and passes.
        json_path = tmp_path / "out" / "report.json"
        md_path = tmp_path / "out" / "report.md"
        exit_code = main([
            "--synthetic", "--producer", "deterministic,template,positional,auto",
            "--md", str(md_path), "--json", str(json_path)])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        report = json.loads(json_path.read_text(encoding="utf-8"))
        assert list(report["producers"]) == [
            "auto", "deterministic", "positional", "template"]
        assert report["bar"]["pass"] is True
        assert set(report["bar"]["producers"]) == {"template", "positional", "auto"}
        for name in ("template", "positional", "auto"):
            assert report["bar"]["producers"][name]["pass"] is True, name
        assert report["templates_digest"] == templates_digest() != ""
        # Console and Markdown both carry the pass.
        assert "Bar: pass=true" in captured.out
        markdown = md_path.read_text(encoding="utf-8")
        assert "## Bar check" in markdown
        assert "Overall bar pass: `true`" in markdown
        assert "templates digest" in captured.out.lower()
        # The in-process four-producer run is the same report (per-run
        # performance fields normalised).
        assert _normalise(report) == _normalise(all_producers_report)

    def test_validate_corpus_synthetic_is_the_default(self, capsys):
        assert main(["--validate-corpus"]) == 0
        captured = capsys.readouterr()
        assert "valid" in captured.out.lower()
        assert "16" in captured.out
        assert main(["--synthetic", "--validate-corpus"]) == 0
        captured = capsys.readouterr()
        assert "valid" in captured.out.lower()
        assert "16" in captured.out

    def test_validate_corpus_external_and_invalid(self, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        root = tmp_path / "valid_corpus"
        generate_synthetic_corpus(root)
        assert main(["--corpus", str(root), "--validate-corpus"]) == 0
        captured = capsys.readouterr()
        assert "valid" in captured.out.lower()

        broken = tmp_path / "broken_corpus"
        broken.mkdir()
        (broken / "manifest.json").write_text("{not json", encoding="utf-8")
        assert main(["--corpus", str(broken), "--validate-corpus"]) == 2
        captured = capsys.readouterr()
        assert "manifest" in captured.err.lower()

    def test_validate_corpus_reports_each_error(self, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        root = tmp_path / "bad_corpus"
        generate_synthetic_corpus(root)
        labels = json.loads(
            (root / "labels" / "cibc_credit_clean.json").read_text(encoding="utf-8"))
        labels["rows"][0]["date"] = "not-a-date"
        labels["oracle"] = "magic"
        (root / "labels" / "cibc_credit_clean.json").write_text(
            json.dumps(labels, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        assert main(["--corpus", str(root), "--validate-corpus"]) == 2
        captured = capsys.readouterr()
        assert "date" in captured.err.lower()
        assert "oracle" in captured.err.lower()

    @pytest.mark.parametrize(
        "argv", [
            ["--synthetic", "--producer", "bogus"],
            ["--synthetic", "--producer", ""],
            ["--synthetic", "--producer", "deterministic,"],
            ["--synthetic", "--producer", "deterministic,bogus"],
            ["--synthetic", "--producer", ","],
        ],
    )
    def test_unknown_or_empty_producer_exits_3(self, argv, capsys):
        assert main(argv) == 3
        captured = capsys.readouterr()
        assert captured.err.strip()

    def test_producer_names_are_parsed_and_sorted(self, tmp_path, capsys):
        # "deterministic" is the only registered producer in 2a; selecting it
        # explicitly works, with or without whitespace around the comma.
        assert main([
            "--synthetic", "--producer", " deterministic ", "--json",
            str(tmp_path / "one.json")]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        report = json.loads((tmp_path / "one.json").read_text(encoding="utf-8"))
        assert list(report["producers"]) == ["deterministic"]

    def test_write_fixtures_then_corpus_gives_the_same_numbers(
            self, synthetic_root, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        fixtures = tmp_path / "fixtures_out"
        assert main(["--write-fixtures", str(fixtures)]) == 0
        captured = capsys.readouterr()
        assert "16" in captured.out
        assert (fixtures / "manifest.json").is_file()
        assert len(list((fixtures / "documents").glob("*.pdf"))) == 16
        assert len(list((fixtures / "labels").glob("*.json"))) == 16
        assert corpus_digest(fixtures) == corpus_digest(synthetic_root)

        report_path = fake_root / "corpus_report.json"
        md_path = fake_root / "corpus_report.md"
        assert main([
            "--corpus", str(fixtures), "--json", str(report_path),
            "--md", str(md_path)]) == 0
        capsys.readouterr()
        # Synthetic reports may be written anywhere, including the project root.
        report = json.loads(report_path.read_text(encoding="utf-8"))
        summary = report["producers"]["deterministic"]["summary"]
        for key, expected in VERIFICATION.items():
            assert summary[key] == expected, key
        assert summary["state_counts"] == {
            "Ready": 6, "Unverified": 9, "Needs a check": 0,
            "Cannot post": 0, "Already imported": 0, "Possible match": 0,
        }
        assert summary["failure_counts"] == {
            "DESCRIPTION_TRUNCATED": 2, "MISSED_ROW": 3,
            "ORACLE_MISMATCH": 1, "UNSUPPORTED_FORMAT": 10,
        }
        assert summary["cause_counts"] == {"UNMATCHED_LINES": 3}
        assert report["corpus"]["digest"] == corpus_digest(fixtures)
        assert md_path.is_file()

    def test_synthetic_run_removes_its_temporary_directories(
            self, tmp_path, capsys, monkeypatch):
        """The auto --synthetic corpus dir and every ledger temp dir are gone."""
        import tempfile as _tempfile

        scratch = tmp_path / "temp_root"
        scratch.mkdir()
        monkeypatch.setattr(_tempfile, "tempdir", str(scratch))
        assert main([
            "--synthetic", "--json", str(tmp_path / "report.json")]) == 0
        capsys.readouterr()
        assert (tmp_path / "report.json").is_file()
        leftover = sorted(path.name for path in scratch.iterdir())
        assert leftover == [], leftover

    def test_synthetic_report_inside_the_project_root_is_allowed(
            self, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        target = fake_root / "synthetic_report.json"
        assert main(["--synthetic", "--json", str(target)]) == 0
        capsys.readouterr()
        assert target.is_file()

    def test_refuses_non_synthetic_corpus_inside_the_project_root(
            self, synthetic_root, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        inside = _write_tiny_corpus(
            synthetic_root, fake_root / "private_corpus", synthetic=False,
            corpus_id="private_inside")
        assert main(["--corpus", str(inside)]) == 2
        captured = capsys.readouterr()
        assert captured.err.strip() == (
            "Refusing to read a non-synthetic corpus from inside the project "
            f"root: {inside.resolve()}. Move it outside the repository.")
        assert main(["--corpus", str(inside), "--validate-corpus"]) == 2
        captured = capsys.readouterr()
        assert captured.err.startswith(
            "Refusing to read a non-synthetic corpus from inside the project root:")

    def test_refuses_report_for_non_synthetic_corpus_inside_the_project_root(
            self, synthetic_root, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        outside = _write_tiny_corpus(
            synthetic_root, tmp_path / "outside" / "private_corpus",
            synthetic=False, corpus_id="private_outside")
        for flag, filename in (("--json", "report.json"), ("--md", "report.md")):
            report_path = fake_root / filename
            assert main(["--corpus", str(outside), flag, str(report_path)]) == 2
            captured = capsys.readouterr()
            assert captured.err.strip() == (
                "Refusing to write a report for a non-synthetic corpus inside "
                f"the project root: {report_path.resolve()}.")
            assert not report_path.exists()
        # With the report outside the project root the same corpus is evaluated.
        allowed = tmp_path / "outside" / "report.json"
        assert main(["--corpus", str(outside), "--json", str(allowed)]) == 0
        capsys.readouterr()
        assert allowed.is_file()
        report = json.loads(allowed.read_text(encoding="utf-8"))
        assert report["corpus"]["id"] == "private_outside"
        assert report["corpus"]["digest"] == corpus_digest(outside)

    def test_refuses_synthetic_corpus_directory_inside_the_project_root(
            self, synthetic_root, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        inside = _write_tiny_corpus(
            synthetic_root, fake_root / "synthetic_corpus", synthetic=True)
        assert main(["--corpus", str(inside)]) == 2
        captured = capsys.readouterr()
        assert captured.err.strip() == (
            "Refusing to use a synthetic corpus directory inside the project "
            f"root: {inside.resolve()}.")
        assert main(["--corpus", str(inside), "--validate-corpus"]) == 2
        captured = capsys.readouterr()
        assert captured.err.startswith(
            "Refusing to use a synthetic corpus directory inside the project root:")

    def test_refuses_write_fixtures_inside_the_project_root(
            self, tmp_path, capsys, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        target = fake_root / "fixtures"
        assert main(["--write-fixtures", str(target)]) == 2
        captured = capsys.readouterr()
        assert captured.err.strip() == (
            "Refusing to write synthetic fixtures inside the project root: "
            f"{target.resolve()}.")
        assert not target.exists()

    def test_refuses_write_fixtures_inside_the_real_repository(self, capsys):
        assert PROJECT_ROOT == Path(statement_eval.__file__).resolve().parent
        target = PROJECT_ROOT / "_gate_tmp" / "slice2a_never_written_fixtures"
        assert not target.exists()
        assert main(["--write-fixtures", str(target)]) == 2
        captured = capsys.readouterr()
        assert captured.err.startswith(
            "Refusing to write synthetic fixtures inside the project root:")
        assert str(target.resolve()) in captured.err
        assert not target.exists()

    def test_invalid_corpus_exits_2(self, tmp_path, capsys):
        root = tmp_path / "broken"
        root.mkdir()
        (root / "manifest.json").write_text("{not json", encoding="utf-8")
        assert main(["--corpus", str(root)]) == 2
        captured = capsys.readouterr()
        assert "manifest" in captured.err.lower()

    def test_synthetic_and_corpus_together_is_rejected(self, tmp_path, capsys):
        assert main(["--synthetic", "--corpus", str(tmp_path)]) == 2
        captured = capsys.readouterr()
        assert captured.err.strip()


# ===========================================================================
# Local AI Slice 2b-1: template / positional / auto aggregate tuples and the
# compensating-error producer
# ===========================================================================

#: The template that matches each expected-rows document (Component 5).
TEMPLATE_FOR_DOC = {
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
DETERMINISTIC_AUTO_DOCS = {"cibc_credit_clean", "tangerine_bank_clean"}
B1_STATE_COUNTS = {
    "Ready": 376,
    "Unverified": 18,
    "Needs a check": 0,
    "Cannot post": 3,
    "Already imported": 0,
    "Possible match": 0,
}
B1_FAILURE_COUNTS = {"LAYOUT_UNRESOLVED": 1, "NO_TEXT_LAYER": 1}


class TestTwoB1Aggregates:
    @pytest.mark.parametrize("name", ["template", "positional"])
    def test_template_and_positional_aggregate_tuples(
            self, all_producers_report, synthetic_corpus, name):
        summary = all_producers_report["producers"][name]["summary"]
        # 14 attempted documents, 397 label/extracted/paired/correct rows.
        assert summary["documents"] == 16
        assert summary["expected_abstain_docs"] == 2
        assert summary["expected_rows_docs"] == 14
        assert summary["attempted_docs"] == 14
        assert summary["abstained_docs"] == 2
        assert summary["label_rows"] == 397
        assert summary["extracted_rows"] == 397
        assert summary["paired"] == 397
        assert summary["missed"] == 0
        assert summary["extra"] == 0
        assert summary["correct_rows"] == 397
        assert summary["recall"] == 1.0
        assert summary["precision"] == 1.0
        assert summary["f1"] == 1.0
        assert summary["row_accuracy"] == 1.0
        assert summary["row_accuracy_min_doc"] == 1.0
        assert summary["silent_wrong_rows"] == 0
        assert summary["silent_wrong_docs"] == 0
        assert summary["silent_wrong_rate"] == 0.0
        assert summary["flagged_wrong_rows"] == 0
        assert summary["abstention_ok"] == 2
        assert summary["abstention_unexpected"] == 0
        assert summary["abstention_missing"] == 0
        assert summary["census_ok"] == 14
        assert summary["census_unknown"] == 0
        assert summary["census_mismatch"] == 0
        assert summary["oracle_checked"] == 14
        assert summary["oracle_mismatch"] == 0
        assert summary["state_counts"] == B1_STATE_COUNTS
        assert summary["failure_counts"] == B1_FAILURE_COUNTS
        assert summary["cause_counts"] == {}

        docs = all_producers_report["producers"][name]["documents"]
        assert list(docs) == EXPECTED_IDS
        for doc in synthetic_corpus.documents:
            result = docs[doc.id]
            if doc.id in ("headerless_ambiguous", "scanned_empty"):
                expected_code = (
                    "LAYOUT_UNRESOLVED" if doc.id == "headerless_ambiguous"
                    else "NO_TEXT_LAYER")
                assert result["outcome"] == "abstained"
                assert result["failure_code"] == expected_code
                assert result["codes"] == {expected_code: 1}
                assert result["producer"] == name
                assert result["state_counts"] == ALL_STATES
                continue
            expected_rows = len(doc.labels.rows)
            assert result["outcome"] == "rows"
            assert result["failure_code"] is None
            assert result["codes"] == {}
            assert result["causes"] == {}
            assert result["label_rows"] == expected_rows
            assert result["extracted_rows"] == expected_rows
            assert result["paired"] == expected_rows
            assert result["correct_rows"] == expected_rows
            assert result["recall"] == 1.0
            assert result["precision"] == 1.0
            assert result["row_accuracy"] == 1.0
            assert result["silent_wrong_rows"] == 0
            assert result["flagged_wrong_rows"] == 0
            assert result["oracle_reported"] == doc.labels.oracle
            if name == "template":
                assert result["producer"] == f"template:{TEMPLATE_FOR_DOC[doc.id]}"
            else:
                assert result["producer"] == "positional"
            if doc.id == "generic_credit_card_mismatch":
                assert result["state_counts"] == dict(
                    ALL_STATES, **{"Cannot post": 3})

    def test_auto_aggregate_tuples_and_producer_attribution(
            self, all_producers_report, synthetic_corpus):
        summary = all_producers_report["producers"]["auto"]["summary"]
        assert summary["documents"] == 16
        assert summary["attempted_docs"] == 14
        assert summary["abstained_docs"] == 2
        assert summary["label_rows"] == 397
        assert summary["extracted_rows"] == 397
        assert summary["paired"] == 397
        assert summary["missed"] == 0
        assert summary["extra"] == 0
        assert summary["correct_rows"] == 397
        assert summary["recall"] == 1.0
        assert summary["precision"] == 1.0
        assert summary["f1"] == 1.0
        assert summary["row_accuracy"] == 1.0
        assert summary["row_accuracy_min_doc"] == 1.0
        assert summary["silent_wrong_rows"] == 0
        assert summary["silent_wrong_docs"] == 0
        assert summary["silent_wrong_rate"] == 0.0
        assert summary["flagged_wrong_rows"] == 0
        assert summary["abstention_ok"] == 2
        assert summary["abstention_unexpected"] == 0
        assert summary["abstention_missing"] == 0
        # Clean CIBC takes the deterministic path and reports no candidate
        # count (census unknown); clean Tangerine bank's deterministic census
        # is 3 of 3; the twelve template documents report the positional
        # candidate count.
        assert summary["census_ok"] == 13
        assert summary["census_unknown"] == 1
        assert summary["census_mismatch"] == 0
        assert summary["oracle_checked"] == 14
        assert summary["oracle_mismatch"] == 0
        assert summary["state_counts"] == B1_STATE_COUNTS
        assert summary["failure_counts"] == B1_FAILURE_COUNTS
        assert summary["cause_counts"] == {}

        docs = all_producers_report["producers"]["auto"]["documents"]
        assert list(docs) == EXPECTED_IDS
        for doc in synthetic_corpus.documents:
            result = docs[doc.id]
            if doc.id in ("headerless_ambiguous", "scanned_empty"):
                expected_code = (
                    "LAYOUT_UNRESOLVED" if doc.id == "headerless_ambiguous"
                    else "NO_TEXT_LAYER")
                assert result["outcome"] == "abstained"
                assert result["failure_code"] == expected_code
                assert result["codes"] == {expected_code: 1}
                assert result["producer"] == "auto"
                continue
            expected_rows = len(doc.labels.rows)
            assert result["outcome"] == "rows"
            assert result["failure_code"] is None
            assert result["codes"] == {}
            assert result["paired"] == expected_rows
            assert result["correct_rows"] == expected_rows
            assert result["silent_wrong_rows"] == 0
            assert result["oracle_reported"] == doc.labels.oracle
            if doc.id in DETERMINISTIC_AUTO_DOCS:
                assert result["producer"] == "deterministic"
            else:
                assert result["producer"] == f"template:{TEMPLATE_FOR_DOC[doc.id]}"
            if doc.id == "cibc_credit_clean":
                assert result["census"]["reported"] is None
                assert result["census"]["status"] == "unknown"
            elif doc.id == "tangerine_bank_clean":
                assert result["census"] == {
                    "expected": 3, "reported": 3, "rows_parsed": 3,
                    "shortfall": 0, "status": "ok"}
            else:
                assert result["census"]["reported"] == expected_rows
                assert result["census"]["status"] == "ok"
            if doc.id == "generic_credit_card_mismatch":
                assert result["state_counts"] == dict(
                    ALL_STATES, **{"Cannot post": 3})

    def test_deterministic_baseline_is_recorded_unchanged_in_the_2b1_report(
            self, all_producers_report, baseline_report):
        # The deterministic baseline is the same in the four-producer run and
        # in the deterministic-only run (only the per-run performance fields
        # differ).
        def normalise_perf(value):
            if isinstance(value, dict):
                return {
                    key: ("<perf>" if key in (
                        "latency_ms", "peak_python_mb", "total", "median",
                        "max", "large_doc") else normalise_perf(item))
                    for key, item in value.items()
                }
            return value

        assert normalise_perf(
            all_producers_report["producers"]["deterministic"]
        ) == normalise_perf(baseline_report["producers"]["deterministic"])
        summary = all_producers_report["producers"]["deterministic"]["summary"]
        for key, expected in VERIFICATION.items():
            assert summary[key] == expected, key
        assert summary["state_counts"] == dict(
            ALL_STATES, **{"Ready": 6, "Unverified": 9})
        assert summary["failure_counts"] == {
            "DESCRIPTION_TRUNCATED": 2,
            "MISSED_ROW": 3,
            "ORACLE_MISMATCH": 1,
            "UNSUPPORTED_FORMAT": 10,
        }

    def test_bar_block_passes_for_the_three_applicable_producers(
            self, all_producers_report):
        bar = all_producers_report["bar"]
        assert bar["applies_to"] == ["template", "positional", "auto"]
        assert bar["thresholds"] == BAR_THRESHOLDS
        assert set(bar["producers"]) == {"template", "positional", "auto"}
        for name in ("template", "positional", "auto"):
            entry = bar["producers"][name]
            assert entry["pass"] is True, name
            checks = entry["checks"]
            assert set(checks) == set(BAR_THRESHOLDS), name
            for check_name, check in checks.items():
                assert check["pass"] is True, (name, check_name, check)
            assert checks["silent_wrong_rows"]["value"] == 0
            assert checks["silent_wrong_docs"]["value"] == 0
            assert checks["row_accuracy_min_doc"]["value"] == 1.0
            assert checks["recall"]["value"] == 1.0
            assert checks["precision"]["value"] == 1.0
            assert checks["abstention_ok"]["value"] == 2
            assert checks["abstention_ok"]["threshold"] == "expected_abstain_docs"
            assert checks["abstention_unexpected"]["value"] == 0
            assert checks["abstention_missing"]["value"] == 0
            assert checks["state_counts"]["value"] == B1_STATE_COUNTS
            assert checks["state_counts"]["threshold"] == {
                "Ready": 376, "Unverified": 18, "Cannot post": 3}
            assert checks["forbidden_codes"]["value"] == []
        assert bar["pass"] is True

    def test_bar_pass_is_null_when_only_non_applicable_producers_are_registered(
            self, tmp_path):
        labels = _labels(_label())
        root = tmp_path / "bar_null_corpus"
        doc = _make_doc(root, labels, doc_id="bar_null_doc")
        source = _Source(rows=[_raw_row()])
        corpus = Corpus(root=root, id="bar_null_corpus", documents=[doc],
                        digest="bar-null-digest")
        report = evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: source})
        assert list(report["producers"]) == ["scripted"]
        assert report["bar"]["producers"] == {}
        assert report["bar"]["pass"] is None
        assert report["templates_digest"] == templates_digest() != ""


class TestCompensatingErrorProducer:
    def _run(self, tmp_path):
        """Two wrong rows off by +10.00 / -10.00: their sum equals the printed
        total, so the file is not refused and both rows stay default-postable
        Unverified -- silent-wrong even though the total check passes."""
        labels = _labels(
            _label(date="2025-11-05", description="COFFEE SHOP",
                   amount="20.00", direction="outflow", contra="Credit Card"),
            _label(date="2025-11-08", description="GROCERY STORE",
                   amount="40.00", direction="outflow", contra="Credit Card"),
            oracle="statement_total",
        )
        root = tmp_path / "compensating_corpus"
        doc = _make_doc(
            root, labels, doc_id="compensating", statement_type="credit_card",
            currency="CAD", bank=None)
        # Mis-read amounts: the 20.00 row is read as 30.00 (+10.00) and the
        # 40.00 row as 30.00 (-10.00); the sum is still 60.00 and the printed
        # total is 60.00.  The amounts (30.00/30.00) do not collide with any
        # label amount, so the pairs form by date+description and are wrong
        # only in the amount.
        rows = [
            _raw_row(date="2025-11-05", description="COFFEE SHOP", amount=30.00,
                     direction="outflow", contra="Credit Card"),
            _raw_row(date="2025-11-08", description="GROCERY STORE", amount=30.00,
                     direction="outflow", contra="Credit Card"),
        ]
        diagnostics = {
            "skipped_lines": [],
            "balance_mismatches": [],
            "oracle": "statement_total",
            "declared_total": "60.00",
            "rows_on_document": 2,
        }
        source = _Source(rows=rows, diagnostics=diagnostics)
        corpus = Corpus(root=root, id="compensating_corpus", documents=[doc],
                        digest="compensating-digest")
        # Registered as "auto" so the bar applies to it.
        return evaluate_corpus(
            corpus, ["auto"], producers={"auto": lambda: source})

    def test_a_matching_total_does_not_make_the_wrong_rows_safe(self, tmp_path):
        report = self._run(tmp_path)
        result = report["producers"]["auto"]["documents"]["compensating"]
        summary = report["producers"]["auto"]["summary"]

        # Both rows are paired by description/date and are wrong only in the
        # amount; the compensating errors sum to the printed total, so the
        # worksheet neither refuses the file nor makes any row Ready.
        assert result["outcome"] == "rows"
        assert result["failure_code"] is None
        assert result["paired"] == 2
        assert result["correct_rows"] == 0
        assert result["recall"] == 1.0
        assert result["precision"] == 1.0
        assert result["row_accuracy"] == 0.0
        assert result["codes"] == {"AMOUNT_MISMATCH": 2}
        assert result["causes"] == {}
        assert result["oracle_expected"] == "statement_total"
        assert result["oracle_reported"] == "statement_total"
        assert result["state_counts"] == dict(ALL_STATES, **{"Unverified": 2})
        assert result["state_counts"]["Ready"] == 0
        assert result["state_counts"]["Cannot post"] == 0
        assert len(result["mismatches"]) == 2
        for mismatch in result["mismatches"]:
            assert mismatch["codes"] == ["AMOUNT_MISMATCH"]
            assert mismatch["silent"] is True
            assert mismatch["state"] == "Unverified"
            assert "label_description" not in mismatch

        # Silent-wrong is counted even though the whole-file total matched.
        assert summary["silent_wrong_rows"] == 2
        assert summary["silent_wrong_docs"] == 1
        assert summary["silent_wrong_rate"] == 1.0
        assert summary["flagged_wrong_rows"] == 0
        assert summary["oracle_mismatch"] == 0
        assert summary["census_mismatch"] == 0
        assert summary["census_ok"] == 1

        # The bar catches it: silent-wrong rows/docs, per-document accuracy and
        # the expected state counts all fail; the bar overall fails.
        bar = report["bar"]
        checks = bar["producers"]["auto"]["checks"]
        assert bar["producers"]["auto"]["pass"] is False
        assert bar["pass"] is False
        assert checks["silent_wrong_rows"]["value"] == 2
        assert checks["silent_wrong_rows"]["pass"] is False
        assert checks["silent_wrong_docs"]["value"] == 1
        assert checks["silent_wrong_docs"]["pass"] is False
        assert checks["row_accuracy_min_doc"]["value"] == 0.0
        assert checks["row_accuracy_min_doc"]["pass"] is False
        assert checks["state_counts"]["pass"] is False
        # No forbidden code fired: the failure is the silent-wrong count, not
        # a taxonomy code.
        assert checks["forbidden_codes"]["value"] == []
        assert checks["forbidden_codes"]["pass"] is True


# ===========================================================================
# Local AI Slice 3a: per-document fields, lifetime/sequentiality, the
# --producer default, model CLI errors, the bar override and the census check
# ===========================================================================

def _local_ai_setup(tmp_path, monkeypatch, *, enabled=True,
                    bad_json=False, config_in_repo=False,
                    weights_in_repo=False, manifest_in_repo=False):
    """Write a valid fake local-AI config/weights/manifest for CLI tests."""
    import hashlib

    import config as config_module

    fake_root = tmp_path / "fake_project"
    fake_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config_module, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
    weights = (fake_root if weights_in_repo else tmp_path) / "weights.gguf"
    weights.write_bytes(b"weights")
    sha = hashlib.sha256(weights.read_bytes()).hexdigest()
    manifest = (fake_root if manifest_in_repo else tmp_path) / "manifest.json"
    manifest.write_text(json.dumps({
        "id": "fake-model", "family": "fake", "revision": "fake@1",
        "quantisation": "Q4_K_M", "sha256": sha,
        "size_bytes": weights.stat().st_size, "license_spdx": "Apache-2.0",
        "commercial_ok": True, "context_tokens": 24096,
    }), encoding="utf-8")
    data = {
        "enabled": enabled,
        "runtime": {"command": [
            "runtime.exe", "--host", "{host}", "--port", "{port}",
            "-m", "{weights}"]},
        "weights": {"path": str(weights), "manifest": str(manifest)},
    }
    cfg_path = (fake_root if config_in_repo else tmp_path) / "local_ai.json"
    cfg_path.write_text(
        "{not json" if bad_json else json.dumps(data), encoding="utf-8")
    return cfg_path


class TestLocalModelHarness:
    def test_per_document_result_keys_include_the_two_new_count_fields(
            self, tmp_path):
        labels = _labels(_label())
        rows = [_raw_row()]
        diagnostics = {
            "skipped_lines": [
                {"line": "SKIPPED LINE", "code": "UNMATCHED_LINE",
                 "reason": "did not match"}],
            "balance_mismatches": [
                {"date": "2025-11-05", "description": "COFFEE SHOP",
                 "detail": "moved by 10.00"},
                {"date": "2025-11-06", "description": "TEA HOUSE",
                 "detail": "moved by 20.00"},
            ],
        }
        result, _source = _run_document(
            tmp_path, labels, rows=rows, diagnostics=diagnostics)
        assert result["balance_mismatches"] == 2
        assert result["lines_skipped"] == 1
        expected_keys = {
            "id", "layout", "statement_type", "expected_outcome", "outcome",
            "failure_code", "producer", "oracle_expected", "oracle_reported",
            "label_rows", "extracted_rows", "paired", "missed", "extra",
            "correct_rows", "recall", "precision", "row_accuracy",
            "silent_wrong_rows", "silent_wrong_rate", "flagged_wrong_rows",
            "state_counts", "census", "latency_ms", "peak_python_mb", "codes",
            "causes", "mismatches", "balance_mismatches", "lines_skipped",
        }
        assert set(result) == expected_keys
        # The count only: the per-document result carries no mismatch entries
        # and no skipped-line text (they carry row descriptions).
        text = json.dumps(result)
        assert "COFFEE SHOP" not in text
        assert "TEA HOUSE" not in text
        assert "SKIPPED LINE" not in text

    def test_producer_default_is_geometry_only_and_ignores_local_ai_config(
            self, synthetic_root, tmp_path, monkeypatch, capsys):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        tiny = _write_tiny_corpus(
            synthetic_root, tmp_path / "tiny_default", synthetic=True,
            corpus_id="tiny_default")
        report_path = tmp_path / "default.json"
        exit_code = main([
            "--corpus", str(tiny), "--local-ai-config",
            str(tmp_path / "does_not_exist.json"), "--json", str(report_path)])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert list(report["producers"]) == [
            "auto", "deterministic", "positional", "template"]
        assert "model" not in report["producers"]
        assert "model_only" not in report["producers"]
        block = report["model"]
        assert block["evaluated"] is False
        assert block["decisive"] is False
        assert block["status"] == "not_evaluated"
        assert block["pass"] is None
        assert block["reason"] == "model producer not run"
        assert block["checks"] == []
        # The bar stays the plain four-key block on the non-challenge corpus.
        assert set(report["bar"]) == {
            "applies_to", "thresholds", "producers", "pass"}
        assert "reason" not in report["bar"]

    @pytest.mark.parametrize("producer", ["model", "model_only", "auto,model"])
    def test_model_producer_without_config_exits_3_and_lists_the_union(
            self, producer, capsys):
        assert main(["--synthetic", "--producer", producer]) == 3
        captured = capsys.readouterr()
        assert "requires --local-ai-config PATH" in captured.err
        for name in ("auto", "deterministic", "model", "model_only",
                     "positional", "template"):
            assert name in captured.err, name

    def test_model_producer_with_missing_bad_disabled_or_in_repo_config_exits_2(
            self, tmp_path, monkeypatch, capsys):
        import config as config_module
        from statement_eval import main as harness_main

        cases = []
        # Missing config path.
        cases.append(tmp_path / "missing.json")
        # Malformed JSON.
        cases.append(_local_ai_setup(tmp_path / "bad", monkeypatch,
                                     bad_json=True))
        # Disabled config.
        cases.append(_local_ai_setup(tmp_path / "disabled", monkeypatch,
                                     enabled=False))
        # In-repo config (load returns None -> exit 2).
        cases.append(_local_ai_setup(tmp_path / "inrepo", monkeypatch,
                                     config_in_repo=True))
        for index, cfg_path in enumerate(cases):
            out = tmp_path / f"out_{index}.json"
            assert harness_main([
                "--synthetic", "--producer", "auto,model",
                "--local-ai-config", str(cfg_path), "--json", str(out)]) == 2
            captured = capsys.readouterr()
            assert "local AI config" in captured.err
            assert "refusing to run the model producer" in captured.err
            assert not out.exists()

    @pytest.mark.parametrize("which", ["weights", "manifest"])
    def test_in_repo_weights_or_manifest_exits_2_with_no_run(
            self, tmp_path, monkeypatch, capsys, which):
        cfg = _local_ai_setup(
            tmp_path / which, monkeypatch,
            weights_in_repo=(which == "weights"),
            manifest_in_repo=(which == "manifest"))
        out = tmp_path / f"out_{which}.json"
        assert statement_eval.main([
            "--synthetic", "--producer", "model",
            "--local-ai-config", str(cfg), "--json", str(out)]) == 2
        captured = capsys.readouterr()
        assert f"local AI {which} path inside the project root" in captured.err
        assert not out.exists()

    def test_synthetic_challenge_conflicts_exit_2(self, tmp_path, capsys):
        assert statement_eval.main(["--synthetic-challenge", "--synthetic"]) == 2
        captured = capsys.readouterr()
        assert "synthetic-challenge" in captured.err
        assert statement_eval.main([
            "--synthetic-challenge", "--corpus", str(tmp_path)]) == 2
        captured = capsys.readouterr()
        assert "synthetic-challenge" in captured.err

    def test_producers_run_sequentially_one_source_each_and_close(self, tmp_path):
        events = []
        factory_calls = []

        class _RecordingSource:
            def __init__(self, name):
                self.name = name

            def parse(self, path, ledger, bank=None, statement_type="auto"):
                events.append(
                    f"{self.name}:parse:{os.path.basename(str(path))}")
                return [], {"skipped_lines": [], "balance_mismatches": []}

            def close(self):
                events.append(f"{self.name}:close")

        def factory(name):
            def _factory():
                factory_calls.append(name)
                return _RecordingSource(name)

            return _factory

        labels = _labels(_label())
        root = tmp_path / "seq_corpus"
        doc_a = _make_doc(root, labels, doc_id="doc_a")
        doc_b = _make_doc(root, labels, doc_id="doc_b")
        corpus = Corpus(root=root, id="seq_corpus",
                        documents=[doc_a, doc_b], digest="seq-digest")
        evaluate_corpus(
            corpus, ["beta", "alpha"],
            producers={"alpha": factory("alpha"), "beta": factory("beta")})
        # One factory call and one source per producer; producers are
        # sequential (alpha's two documents and close before beta starts).
        assert factory_calls == ["alpha", "beta"]
        assert events == [
            "alpha:parse:doc_a.pdf", "alpha:parse:doc_b.pdf", "alpha:close",
            "beta:parse:doc_a.pdf", "beta:parse:doc_b.pdf", "beta:close",
        ]

    def test_close_runs_in_finally_when_a_document_aborts(self, tmp_path):
        closed = []

        class _AbortingSource:
            def parse(self, path, ledger, bank=None, statement_type="auto"):
                raise KeyboardInterrupt("simulated abort")

            def close(self):
                closed.append("closed")

        labels = _labels(_label())
        root = tmp_path / "abort_corpus"
        doc = _make_doc(root, labels, doc_id="abort_doc")
        corpus = Corpus(root=root, id="abort_corpus", documents=[doc],
                        digest="abort-digest")
        with pytest.raises(KeyboardInterrupt):
            evaluate_corpus(
                corpus, ["scripted"],
                producers={"scripted": lambda: _AbortingSource()})
        assert closed == ["closed"]

    def test_census_report_textless_pdf_is_zero_of_zero(
            self, synthetic_root, tmp_path, monkeypatch, capsys):
        from statement_corpus import load_corpus as load_corpus_fn

        target = tmp_path / "textless_corpus"
        (target / "documents").mkdir(parents=True)
        (target / "labels").mkdir(parents=True)
        manifest = json.loads(
            (synthetic_root / "manifest.json").read_text(encoding="utf-8"))
        doc = next(d for d in manifest["documents"] if d["id"] == "scanned_empty")
        for key in ("file", "labels"):
            (target / doc[key]).write_bytes((synthetic_root / doc[key]).read_bytes())
        manifest["documents"] = [doc]
        manifest["corpus_id"] = "textless_corpus"
        (target / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        corpus = load_corpus_fn(target)
        lines, ok, total = statement_eval._census_report(corpus)
        assert lines == [
            "scanned_empty: app=0 expected=0 ok", "census 1/1 ok"]
        assert (ok, total) == (1, 1)
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
        exit_code = main(["--corpus", str(target), "--validate-corpus"])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        assert "scanned_empty: app=0 expected=0 ok" in captured.out
        assert "census 1/1 ok" in captured.out

    def test_bar_is_overridden_for_the_challenge_corpus_even_without_the_model(
            self, tmp_path):
        from statement_challenge import generate_challenge_corpus as generate

        corpus = generate(tmp_path / "challenge_bar")
        source = _Source(rows=[])
        report = evaluate_corpus(
            corpus, ["auto"], producers={"auto": lambda: source})
        assert report["bar"] == {
            "applies_to": ["template", "positional", "auto"],
            "thresholds": BAR_THRESHOLDS,
            "producers": {},
            "pass": None,
            "reason": statement_eval.CHALLENGE_BAR_REASON,
        }
        block = report["model"]
        assert block["evaluated"] is False
        assert block["decisive"] is False
        assert block["census"] == {"checked": 6, "ok": 6, "mismatched": 0}
        assert block["status"] == "not_evaluated"
        assert block["reason"] == "model producer not run"
        assert block["checks"] == []
        markdown = render_markdown(report)
        assert "Bar not applicable: the challenge corpus is the model decision set." in markdown
        assert "Overall bar pass" not in markdown

    def test_model_block_reports_not_evaluated_on_the_16_document_corpus(
            self, baseline_report):
        # The baseline deterministic-only report is not evaluated even though
        # it is the synthetic corpus: no model producer ran.
        block = baseline_report["model"]
        assert block["evaluated"] is False
        assert block["decisive"] is False
        assert block["corpus_id"] == "cognifinance_statements_synthetic_v1"
        assert block["census"] == {"checked": 16, "ok": 16, "mismatched": 0}
        assert block["model"] == {
            "id": None, "manifest_sha256": None, "prompt_version": "2"}
        assert block["status"] == "not_evaluated"
        assert block["pass"] is None
        assert block["reason"] == "model producer not run"
        assert block["checks"] == []
        assert block["value"]["expected_rows_docs"] == 14
        assert block["value"]["expected_rows_docs_resolved"] == 0
        assert block["value"]["auto_abstained_expected_rows_docs"] is None
        assert block["reported"] == {
            "silent_wrong_docs": 0, "recall": None, "precision": None,
            "balance_mismatches": 0}
        assert block["latency"] == {
            "median_chat_s": None, "max_chat_s": None, "budget_s": 300,
            "cold_start_s": None}
        assert block["memory"] == {
            "peak_total_mb": None, "peak_commit_mb": None,
            "peak_working_set_mb": None, "ceiling_mb": 8192,
            "interval_s": 0.2, "gpu_vram": "not measured"}


# ===========================================================================
# Qt-free import (the harness never imports Qt) and PRODUCERS registry
# ===========================================================================

def test_producers_registry_contains_the_four_2b1_producers():
    from positional_extract import (
        AutoRowSource,
        PositionalRowSource,
        TemplateRowSource,
    )
    from row_source import DeterministicRowSource

    assert list(PRODUCERS) == ["deterministic", "template", "positional", "auto"]
    assert isinstance(PRODUCERS["deterministic"](), DeterministicRowSource)
    assert isinstance(PRODUCERS["template"](), TemplateRowSource)
    assert isinstance(PRODUCERS["positional"](), PositionalRowSource)
    assert isinstance(PRODUCERS["auto"](), AutoRowSource)
    for factory in PRODUCERS.values():
        assert callable(getattr(factory(), "parse", None))


def test_harness_imports_do_not_load_qt():
    code = (
        "import sys\n"
        "sys.path.insert(0, r'" + str(PROJECT_ROOT) + "')\n"
        "import statement_corpus, statement_eval, positional_extract, "
        "statement_templates\n"
        "bad = [name for name in sys.modules "
        "if name == 'PySide6' or name.startswith('PySide6.')]\n"
        "assert not bad, bad\n"
        "print('qt-free')\n"
    )
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=str(PROJECT_ROOT),
        capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr
    assert "qt-free" in result.stdout


def test_import_time_logger_level_is_not_changed():
    # Nothing is configured at import time: the parser_integration logger keeps
    # whatever level the caller had (NOTSET unless configured).
    import logging

    code = (
        "import sys, logging\n"
        "sys.path.insert(0, r'" + str(PROJECT_ROOT) + "')\n"
        "before = logging.getLogger('parser_integration').level\n"
        "import statement_eval\n"
        "after = logging.getLogger('parser_integration').level\n"
        "assert before == after, (before, after)\n"
        "print('unchanged')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=str(PROJECT_ROOT),
        capture_output=True, text=True, env=dict(os.environ))
    assert result.returncode == 0, result.stderr
    assert "unchanged" in result.stdout


def test_logger_is_quiet_during_a_run_and_restored_after(tmp_path):
    import logging

    logger = logging.getLogger("parser_integration")
    previous = logger.level
    observed = []

    class _LevelRecordingSource(_Source):
        def parse(self, path, ledger, bank=None, statement_type="auto"):
            observed.append(logging.getLogger("parser_integration").level)
            return super().parse(path, ledger, bank=bank, statement_type=statement_type)

    try:
        logger.setLevel(logging.INFO)
        labels = _labels(_label())
        root = tmp_path / "logger_corpus"
        doc = _make_doc(root, labels, doc_id="logger_doc")
        source = _LevelRecordingSource(rows=[_raw_row()])
        corpus = Corpus(root=root, id="logger_corpus", documents=[doc],
                        digest="logger-digest")
        evaluate_corpus(
            corpus, ["scripted"], producers={"scripted": lambda: source})
        assert observed == [logging.WARNING]
        assert logger.level == logging.INFO
    finally:
        logger.setLevel(previous)


def test_logger_is_restored_even_if_a_document_fails(tmp_path):
    import logging

    logger = logging.getLogger("parser_integration")
    previous = logger.level

    class _ExplodingSource:
        def parse(self, path, ledger, bank=None, statement_type="auto"):
            raise KeyboardInterrupt("simulated abort outside the per-file handler")

    try:
        logger.setLevel(logging.INFO)
        labels = _labels(_label())
        root = tmp_path / "logger_corpus2"
        doc = _make_doc(root, labels, doc_id="logger_doc2")
        corpus = Corpus(root=root, id="logger_corpus2", documents=[doc],
                        digest="logger-digest-2")
        with pytest.raises(KeyboardInterrupt):
            evaluate_corpus(
                corpus, ["scripted"],
                producers={"scripted": lambda: _ExplodingSource()})
        assert logger.level == logging.INFO
    finally:
        logger.setLevel(previous)


def test_pdfplumber_and_reportlab_are_the_pinned_versions():
    import importlib.metadata as metadata

    assert metadata.version("reportlab") == "5.0.1"
    assert metadata.version("pdfplumber") == "0.11.10"
