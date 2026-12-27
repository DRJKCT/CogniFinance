"""statement_eval.py ver 0.1
For CogniFinance ver 0.9.73

Qt-free statement measurement harness (Local AI Slice 2a; Component 2 of
``docs/designs/measurement_and_positional_extraction.md``).

The harness runs each registered ``RowSource`` producer through the real
``worksheet.prepare_worksheet`` pipeline over a labelled corpus -- a fresh
throwaway ``GeneralLedger`` (real SQLCipher ledger) in a temporary directory
per document, removed afterwards; no stub and no write outside the temp
directory -- and compares the staged rows with the manifest labels:

* row pairing is one-to-one, greedy, four passes (amount+date; amount; date and
  similarity >= 0.6; similarity >= 0.8), sorted by
  ``(-similarity, label_index, extracted_index)``;
* a pair is ``correct`` when the five compared fields (date, amount,
  description, direction, contra account) are all right; a row's
  ``row_accuracy`` uses exactly those five fields (D4), while a currency
  mismatch is a row *and* document code and makes the row wrong for the
  silent/flagged split (posting it would mislabel the currency);
* ``silent`` means the extracted side is default-postable (``Ready`` or
  ``Unverified`` and not dropped); ``flagged`` is a wrong row that is not;
* failure codes come only from structured fields -- ``FileRecord.failure_code``,
  ``skipped_lines[*]["code"]``, ``row.state`` and the label comparison -- never
  from an error message or a skipped-line reason string;
* ``attempted`` means the document outcome is ``rows`` or ``empty`` (no failure
  code); abstention is scored against the manifest's ``expected_outcome``;
  unattempted documents have no recall/row-accuracy/silent-rate denominator;
* the report is keyed by the corpus digest, the template digest and the tool
  versions, has no timestamps and no row text unless ``--show-examples`` is
  given, and is deterministic apart from the two per-run performance fields
  ``latency_ms`` and ``peak_python_mb``.

The ``bar`` block evaluates the 2b-2 decision bar for the producers subject to
it (``template``, ``positional``, ``auto``).  2b-1 registers those three
producers (imported from ``positional_extract``) alongside the deterministic
baseline and fills ``templates_digest`` from the shipped template files; a run
that registers only producers outside ``applies_to`` still reports
``bar["pass"] = None`` (2a behaviour).

CLI (``python statement_eval.py``): ``--synthetic`` (default; generated into a
temporary directory and removed in a ``finally``), ``--corpus DIR``,
``--producer NAME[,NAME]``, ``--json PATH``, ``--md PATH``, ``--show-examples``,
``--validate-corpus`` and ``--write-fixtures DIR``.  Exit codes: 0 ok, 2
corpus/schema/path error, 3 unknown or empty producer.

Privacy: a corpus with any ``"synthetic": false`` document is refused when the
corpus directory or a ``--json``/``--md`` report path resolves inside
``PROJECT_ROOT``; a user-supplied synthetic ``--corpus`` directory and
``--write-fixtures`` are refused inside the project root; reports for the
synthetic corpus may be written anywhere.  ``PROJECT_ROOT`` is
``Path(__file__).resolve().parent``; every path is resolved before comparison.
The auto ``--synthetic`` temporary directory is not refused when the platform
temp directory happens to sit inside the project root (it is removed in a
``finally``).
"""
from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import json
import logging
import os
import re
import statistics
import sys
import tempfile
import time
import tracemalloc
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import pdfplumber
import reportlab

import config
from import_rules import normalize_amount, normalize_statement_date
from ledger import GeneralLedger
from model_extract import PROMPT_VERSION, census_candidates
from model_runtime import (
    DEFAULT_MEMORY_CEILING_MB,
    MODEL_CODES,
    load_local_model_config,
    read_manifest,
    rss_interval_s,
)
from positional_extract import (
    AutoRowSource,
    PositionalRowSource,
    TemplateRowSource,
    read_document_lines,
)
from row_source import (
    DeterministicRowSource,
    ModelRowSource,
    RowSource,
)
from statement_challenge import (
    CHALLENGE_CORPUS_ID,
    generate_challenge_corpus,
)
from statement_corpus import (
    SYNTHETIC_CORPUS_ID,
    Corpus,
    CorpusDocument,
    CorpusError,
    DocLabels,
    LabelRow,
    generate_synthetic_corpus,
    load_corpus,
    validate_corpus,
)
from worksheet import (
    ALREADY_IMPORTED,
    NEEDS_CHECK,
    POSSIBLE_MATCH,
    READY,
    REJECTED,
    UNVERIFIED,
    FileRecord,
    prepare_worksheet,
)

__all__ = [
    "BAR_APPLIES_TO",
    "BAR_THRESHOLDS",
    "CHALLENGE_BAR_REASON",
    "DOCUMENT_CODES",
    "EVALUATOR",
    "ExtractedRow",
    "MISSED_ROW_CAUSES",
    "MODEL_CHECK_SLUGS",
    "PRODUCERS",
    "PROJECT_ROOT",
    "Pair",
    "ROW_CODES",
    "build_bar",
    "build_model_block",
    "evaluate_corpus",
    "evaluate_document",
    "format_console",
    "main",
    "make_evaluation_ledger",
    "match_rows",
    "normalize_description",
    "pair_codes",
    "quiet_parser_logger",
    "render_markdown",
    "similarity",
    "summarize_documents",
    "templates_digest",
]

#: Project root used for every privacy/path refusal.  Resolved once.
PROJECT_ROOT = Path(__file__).resolve().parent

EVALUATOR = "statement_eval/1"
REPORT_SCHEMA_VERSION = 1

#: The deterministic parser's logger; quieted only for the duration of a run.
_PARSER_LOGGER_NAME = "parser_integration"

# --- closed failure taxonomy (Component 14) --------------------------------
ROW_CODES: list[str] = [
    "MISSED_ROW",
    "EXTRA_ROW",
    "DATE_MISMATCH",
    "AMOUNT_MISMATCH",
    "AMOUNT_SIGN",
    "DESCRIPTION_MISMATCH",
    "DESCRIPTION_TRUNCATED",
    "DIRECTION_MISMATCH",
    "CONTRA_MISMATCH",
    "CURRENCY_MISMATCH",
]
DOCUMENT_CODES: list[str] = [
    "UNSUPPORTED_FORMAT",
    "LAYOUT_UNRESOLVED",
    "NO_TEXT_LAYER",
    "PARSE_ERROR",
    "CENSUS_MISMATCH",
    "ORACLE_MISMATCH",
    "CURRENCY_MISMATCH",
]
MISSED_ROW_CAUSES: list[str] = [
    "WRAPPED_DESCRIPTION",
    "DATE_FORMAT",
    "AMOUNT_FORMAT",
    "UNSUPPORTED_CREDIT_ROW",
    "UNMATCHED_LINES",
    "NO_ROWS",
    "OTHER",
]

#: Skipped-line code -> MISSED_ROW cause; any other code -> UNMATCHED_LINES.
_SKIPPED_CAUSE_MAP = {
    "WRAPPED_LINE": "WRAPPED_DESCRIPTION",
    "DATE_UNPARSEABLE": "DATE_FORMAT",
    "AMOUNT_UNPARSEABLE": "AMOUNT_FORMAT",
    "UNSUPPORTED_CREDIT_ROW": "UNSUPPORTED_CREDIT_ROW",
}

#: The six worksheet states, in worksheet.py's constant order.
_STATE_ORDER: tuple[str, ...] = (
    READY,
    UNVERIFIED,
    NEEDS_CHECK,
    REJECTED,
    ALREADY_IMPORTED,
    POSSIBLE_MATCH,
)

#: Producers subject to the 2b-2 bar (Component 2 "Bar block").
BAR_APPLIES_TO: list[str] = ["template", "positional", "auto"]
BAR_THRESHOLDS: dict[str, Any] = {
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
        "CENSUS_MISMATCH",
        "ORACLE_MISMATCH",
        "CURRENCY_MISMATCH",
        "PARSE_ERROR",
    ],
}

#: Registered producers.  2a shipped the deterministic parser only; 2b-1 adds
#: ``template``, ``positional`` and ``auto`` from ``positional_extract``.
PRODUCERS: dict[str, Callable[[], RowSource]] = {
    "deterministic": lambda: DeterministicRowSource(),
    "template": lambda: TemplateRowSource(),
    "positional": lambda: PositionalRowSource(),
    "auto": lambda: AutoRowSource(),
}

#: Producers only the ``--local-ai-config`` harness run can register (Local AI
#: Slice 3a); they are never part of the ``--producer`` default.
MODEL_PRODUCER_NAMES: tuple[str, ...] = ("model", "model_only")

#: The bar override reason for the challenge corpus (D12): the challenge is the
#: model's decision set, not the geometry bar's corpus.
CHALLENGE_BAR_REASON = "the challenge corpus is the model decision set"

#: The 13 required model-decision check slugs, in design order (D13).
MODEL_CHECK_SLUGS: list[str] = [
    "silent_wrong_rows", "row_accuracy", "abstention_unexpected",
    "abstention_ok", "failed_expected_abstain", "shortfall", "cannot_post",
    "balance_mismatches", "forbidden_codes", "max_chat_s", "cold_start_s",
    "memory", "value",
]

#: Document codes forbidden by the model criterion.  ``CENSUS_MISMATCH`` is not
#: in this list: a census disagreement is ``inconclusive``, not failed (D6).
MODEL_FORBIDDEN_CODES: list[str] = [
    "ORACLE_MISMATCH", "CURRENCY_MISMATCH", "PARSE_ERROR"]

_MMDD_RE = re.compile(r"^\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# row view, matching and pair comparison
# ---------------------------------------------------------------------------

@dataclass
class ExtractedRow:
    """The harness's view of one staged worksheet row (Component 2).

    ``raw_date``/``date``/``amount``/``description``/``direction``/``contra``/
    ``currency`` are read from the staged ``tx``; ``state``/``dropped`` come
    from ``StagedRow``.  ``description`` is the posted, 80-character-capped
    text.  ``default_postable`` is ``state in (READY, UNVERIFIED) and not
    dropped``.
    """

    raw_date: str | None = None
    date: str | None = None
    amount: Decimal | None = None
    description: str = ""
    direction: str | None = None
    contra: str | None = None
    currency: str | None = None
    state: str = UNVERIFIED
    dropped: bool = False

    @property
    def default_postable(self) -> bool:
        return self.state in (READY, UNVERIFIED) and not self.dropped


@dataclass
class Pair:
    """One matched label/extracted row, with the compared field results.

    ``correct`` is the five compared fields (date, amount, description,
    direction, contra account) -- D4's ``row_accuracy`` definition.
    ``currency_ok`` is reported separately; a mismatch is a row *and* document
    code (Component 2).
    """

    label_index: int
    extracted_index: int
    similarity: float
    date_ok: bool
    amount_ok: bool
    description_ok: bool
    description_close: bool
    direction_ok: bool
    contra_ok: bool
    correct: bool
    currency_ok: bool = True


def normalize_description(text: Any) -> str:
    """Uppercase, collapse whitespace, strip (the description comparison key)."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    return " ".join(text.upper().split())


def similarity(left: Any, right: Any) -> float:
    """``difflib.SequenceMatcher`` ratio on the normalised descriptions."""
    return difflib.SequenceMatcher(
        None, normalize_description(left), normalize_description(right)).ratio()


def date_equal(label_date: str, extracted_date: str | None) -> bool:
    """Compare a label date with the extracted (normalised ISO) date.

    An ``MM-DD`` label (a year-less printed date such as CIBC's ``Nov 05``) is
    compared by month and day; an ISO label is compared exactly.
    """
    if not extracted_date:
        return False
    if _MMDD_RE.match(label_date or ""):
        return len(extracted_date) >= 10 and extracted_date[5:10] == label_date
    return extracted_date == label_date


def _make_pair(
    label: LabelRow,
    extracted: ExtractedRow,
    label_index: int,
    extracted_index: int,
    match_similarity: float,
    currency: str | None,
) -> Pair:
    date_ok = date_equal(label.date, extracted.date)
    amount_ok = (
        label.amount is not None
        and extracted.amount is not None
        and label.amount == extracted.amount
    )
    description_ok = (
        normalize_description(label.description)
        == normalize_description(extracted.description)
    )
    direction_ok = label.direction == extracted.direction
    contra_ok = label.contra_account == extracted.contra
    currency_ok = True if currency is None else extracted.currency == currency
    return Pair(
        label_index=label_index,
        extracted_index=extracted_index,
        similarity=match_similarity,
        date_ok=date_ok,
        amount_ok=amount_ok,
        description_ok=description_ok,
        description_close=match_similarity >= 0.9,
        direction_ok=direction_ok,
        contra_ok=contra_ok,
        correct=(
            date_ok and amount_ok and description_ok and direction_ok and contra_ok
        ),
        currency_ok=currency_ok,
    )


def match_rows(
    extracted: Sequence[ExtractedRow],
    labels: DocLabels | Sequence[LabelRow],
    currency: str | None = None,
) -> list[Pair]:
    """One-to-one greedy four-pass row pairing (Component 2).

    In each pass, candidate pairs whose two sides are still unused are built,
    sorted by ``(-similarity, label_index, extracted_index)``, and taken while
    both sides remain unused.  Passes: (1) amount equal and date equal;
    (2) amount equal; (3) date equal and similarity >= 0.6; (4) similarity
    >= 0.8.  Unmatched label rows are missed; unmatched extracted rows are
    extras.  ``currency`` is optional: when given, ``Pair.currency_ok`` compares
    the extracted row's ``statement_currency`` with it.
    """
    label_rows = list(labels.rows if isinstance(labels, DocLabels) else labels)
    extracted_rows = list(extracted)
    pairs: list[Pair] = []
    used_labels: set[int] = set()
    used_extracted: set[int] = set()

    def take(predicate) -> None:
        candidates: list[tuple[int, int, float]] = []
        for label_index, label in enumerate(label_rows):
            if label_index in used_labels:
                continue
            for extracted_index, row in enumerate(extracted_rows):
                if extracted_index in used_extracted:
                    continue
                if predicate(label, row):
                    candidates.append((
                        label_index,
                        extracted_index,
                        similarity(label.description, row.description),
                    ))
        candidates.sort(key=lambda item: (-item[2], item[0], item[1]))
        for label_index, extracted_index, match_similarity in candidates:
            if label_index in used_labels or extracted_index in used_extracted:
                continue
            used_labels.add(label_index)
            used_extracted.add(extracted_index)
            pairs.append(_make_pair(
                label_rows[label_index],
                extracted_rows[extracted_index],
                label_index,
                extracted_index,
                match_similarity,
                currency,
            ))

    def amount_equal(label: LabelRow, row: ExtractedRow) -> bool:
        return (
            label.amount is not None
            and row.amount is not None
            and label.amount == row.amount
        )

    def date_ok(label: LabelRow, row: ExtractedRow) -> bool:
        return date_equal(label.date, row.date)

    take(lambda label, row: amount_equal(label, row) and date_ok(label, row))
    take(amount_equal)
    take(lambda label, row: date_ok(label, row)
         and similarity(label.description, row.description) >= 0.6)
    take(lambda label, row: similarity(label.description, row.description) >= 0.8)
    return pairs


def _proper_prefix(left: str, right: str) -> bool:
    """True when one normalised text is a proper prefix of the other."""
    return left != right and (right.startswith(left) or left.startswith(right))


def pair_codes(pair: Pair, label: LabelRow, extracted: ExtractedRow) -> list[str]:
    """The field codes for one pair, in the closed taxonomy order."""
    codes: list[str] = []
    if not pair.date_ok:
        codes.append("DATE_MISMATCH")
    if not pair.amount_ok:
        label_amount = label.amount
        extracted_amount = extracted.amount
        if (
            label_amount is not None
            and extracted_amount is not None
            and abs(label_amount) == abs(extracted_amount)
            and label_amount != extracted_amount
        ):
            codes.append("AMOUNT_SIGN")
        else:
            codes.append("AMOUNT_MISMATCH")
    if not pair.description_ok:
        if _proper_prefix(
            normalize_description(label.description),
            normalize_description(extracted.description),
        ):
            codes.append("DESCRIPTION_TRUNCATED")
        else:
            codes.append("DESCRIPTION_MISMATCH")
    if not pair.direction_ok:
        codes.append("DIRECTION_MISMATCH")
    if not pair.contra_ok:
        codes.append("CONTRA_MISMATCH")
    if not pair.currency_ok:
        codes.append("CURRENCY_MISMATCH")
    return codes


def _currency_ok(currency: str | None, document_currency: str) -> bool:
    return currency == document_currency


def _document_missed_cause(
    skipped_lines: Sequence[dict], extracted_count: int) -> str:
    """MISSED_ROW cause from the file's structured skipped-line codes.

    ``WRAPPED_LINE``/``DATE_UNPARSEABLE``/``AMOUNT_UNPARSEABLE``/
    ``UNSUPPORTED_CREDIT_ROW`` map to their specific causes; any other or
    uncoded skipped line maps to ``UNMATCHED_LINES``.  No skipped lines at all:
    ``NO_ROWS`` when nothing was extracted, else the ``OTHER`` fallback.
    """
    mapped: list[str] = []
    for entry in skipped_lines:
        if not isinstance(entry, dict):
            continue
        code = entry.get("code")
        mapped.append(_SKIPPED_CAUSE_MAP.get(code, "UNMATCHED_LINES"))
    specific = [cause for cause in mapped if cause != "UNMATCHED_LINES"]
    if specific:
        return specific[0]
    if mapped:
        return "UNMATCHED_LINES"
    if extracted_count == 0:
        return "NO_ROWS"
    return "OTHER"


# ---------------------------------------------------------------------------
# throwaway ledger (Component 2: real GeneralLedger, no stub)
# ---------------------------------------------------------------------------

def make_evaluation_ledger(currency: str) -> tuple[GeneralLedger, tempfile.TemporaryDirectory]:
    """Build a fresh throwaway real ``GeneralLedger`` and its temp directory.

    The ledger lives only in a new ``TemporaryDirectory``; its base currency is
    set to ``currency`` before any transaction exists (its default accounts
    then follow the base currency).  The caller must ``ledger.close()`` and
    ``tmp.cleanup()`` it; ``evaluate_document`` always does so in a ``finally``.
    """
    tmp = tempfile.TemporaryDirectory(prefix="cf_statement_eval_")
    try:
        ledger = GeneralLedger(os.path.join(tmp.name, "eval_ledger.db"), "00" * 32)
        ok, message = ledger.set_base_currency(currency)
        if not ok:
            raise RuntimeError(
                f"could not set the throwaway ledger's base currency to "
                f"{currency}: {message}")
    except Exception:
        tmp.cleanup()
        raise
    return ledger, tmp


# ---------------------------------------------------------------------------
# document evaluation
# ---------------------------------------------------------------------------

def _extracted_rows(data) -> list[ExtractedRow]:
    """Build the extracted row view from ``WorksheetData.rows``."""
    rows: list[ExtractedRow] = []
    for row in data.rows:
        tx = row.tx if isinstance(row.tx, dict) else {}
        raw_date = tx.get("date")
        date_value = (
            normalize_statement_date(raw_date)
            if isinstance(raw_date, str) else None)
        description = tx.get("description")
        if not isinstance(description, str):
            description = "" if description is None else str(description)
        rows.append(ExtractedRow(
            raw_date=raw_date if isinstance(raw_date, str) else None,
            date=date_value,
            amount=normalize_amount(tx.get("amount")),
            description=description,
            direction=tx.get("direction"),
            contra=tx.get("contra_account"),
            currency=tx.get("statement_currency"),
            state=row.state,
            dropped=bool(row.dropped),
        ))
    return rows


def _score_document(
    *,
    producer_name: str,
    doc: CorpusDocument,
    record: FileRecord,
    extracted: Sequence[ExtractedRow],
    skipped_lines: Sequence[dict],
    latency_ms: float,
    peak_python_mb: float,
    show_examples: bool = False,
    balance_mismatches: int = 0,
    lines_skipped: int = 0,
) -> dict:
    """Score one document run; returns the per-document result dict.

    ``balance_mismatches`` is the **count** of the file's balance mismatches
    (the entries carry row descriptions and must not reach the report) and
    ``lines_skipped`` comes from ``FileRecord.lines_skipped``; both feed the
    model-decision block (Local AI Slice 3a).  No other per-document field
    changes.
    """
    labels = doc.labels
    label_rows = len(labels.rows)
    extracted_rows = len(extracted)
    failure_code = getattr(record, "failure_code", None)
    outcome = (
        "abstained" if failure_code
        else ("rows" if extracted_rows else "empty")
    )
    oracle_reported = getattr(record, "oracle", "none") or "none"
    oracle_expected = labels.oracle
    census_reported = getattr(record, "rows_on_document", None)
    census_parsed = getattr(record, "rows_parsed", 0) or 0
    census_shortfall = getattr(record, "shortfall", None)
    census_expected = labels.expected_candidates
    if census_reported is None:
        census_status = "unknown"
    elif census_reported != census_expected or census_reported < census_parsed:
        census_status = "mismatch"
    else:
        census_status = "ok"
    census = {
        "expected": census_expected,
        "reported": census_reported,
        "rows_parsed": census_parsed,
        "shortfall": census_shortfall,
        "status": census_status,
    }
    state_counts = {state: 0 for state in _STATE_ORDER}
    for row in extracted:
        state_counts[row.state] = state_counts.get(row.state, 0) + 1

    codes: dict[str, int] = {}
    causes: dict[str, int] = {}
    mismatches: list[dict] = []
    paired = missed = extra = correct_rows = 0
    silent_wrong_rows = flagged_wrong_rows = 0
    recall = precision = row_accuracy = silent_wrong_rate = None

    def add_code(code: str, count: int = 1) -> None:
        codes[code] = codes.get(code, 0) + count

    if outcome == "abstained":
        # An abstained document produces only its document code and no per-row
        # codes; it is excluded from recall/row-accuracy/silent-rate.
        add_code(failure_code)
    else:
        pairs = match_rows(extracted, labels.rows, currency=doc.currency)
        paired = len(pairs)
        paired_labels = {pair.label_index for pair in pairs}
        paired_extracted = {pair.extracted_index for pair in pairs}
        for pair in pairs:
            label = labels.rows[pair.label_index]
            extracted_row = extracted[pair.extracted_index]
            row_codes = pair_codes(pair, label, extracted_row)
            if pair.correct:
                correct_rows += 1
            if row_codes:
                silent = extracted_row.default_postable
                if silent:
                    silent_wrong_rows += 1
                else:
                    flagged_wrong_rows += 1
                for code in row_codes:
                    add_code(code)
                entry: dict[str, Any] = {
                    "label_index": pair.label_index,
                    "extracted_index": pair.extracted_index,
                    "codes": row_codes,
                    "cause": None,
                    "silent": silent,
                    "state": extracted_row.state,
                }
                if show_examples:
                    entry.update({
                        "label_description": label.description,
                        "extracted_description": extracted_row.description,
                        "label_date": label.date,
                        "extracted_date": extracted_row.date,
                    })
                mismatches.append(entry)

        missed = label_rows - paired
        extra = extracted_rows - paired
        if missed:
            cause = _document_missed_cause(skipped_lines, extracted_rows)
            for label in labels.rows:
                if label.index in paired_labels:
                    continue
                add_code("MISSED_ROW")
                causes[cause] = causes.get(cause, 0) + 1
                entry = {
                    "label_index": label.index,
                    "codes": ["MISSED_ROW"],
                    "cause": cause,
                    "silent": False,
                    "state": None,
                }
                if show_examples:
                    entry.update({
                        "label_description": label.description,
                        "label_date": label.date,
                    })
                mismatches.append(entry)
        if extra:
            extra_position = 0
            for extracted_index, extracted_row in enumerate(extracted):
                if extracted_index in paired_extracted:
                    continue
                row_codes = ["EXTRA_ROW"]
                if not _currency_ok(extracted_row.currency, doc.currency):
                    row_codes.append("CURRENCY_MISMATCH")
                for code in row_codes:
                    add_code(code)
                silent = extracted_row.default_postable
                if silent:
                    silent_wrong_rows += 1
                else:
                    flagged_wrong_rows += 1
                entry = {
                    "extra_index": extra_position,
                    "extracted_index": extracted_index,
                    "codes": row_codes,
                    "cause": None,
                    "silent": silent,
                    "state": extracted_row.state,
                }
                if show_examples:
                    entry.update({
                        "extracted_description": extracted_row.description,
                        "extracted_date": extracted_row.date,
                    })
                mismatches.append(entry)
                extra_position += 1

        # Document codes.  ORACLE_MISMATCH only when the document was attempted
        # and returned at least one row; a missing census count is "unknown".
        if extracted_rows >= 1 and oracle_reported != oracle_expected:
            add_code("ORACLE_MISMATCH")
        if census_status == "mismatch":
            add_code("CENSUS_MISMATCH")
        # Currency mismatch is a row code on each mismatched extracted row and
        # is counted as a document code too when it occurs (Component 14).
        if any(not _currency_ok(row.currency, doc.currency) for row in extracted):
            add_code("CURRENCY_MISMATCH")

        if label_rows > 0:
            recall = round(paired / label_rows, 3)
            row_accuracy = round(correct_rows / label_rows, 3)
            silent_wrong_rate = round(silent_wrong_rows / label_rows, 3)
        if extracted_rows > 0:
            precision = round(paired / extracted_rows, 3)

    return {
        "id": doc.id,
        "layout": doc.layout,
        "statement_type": doc.statement_type,
        "expected_outcome": doc.expected_outcome,
        "outcome": outcome,
        "failure_code": failure_code,
        "producer": getattr(record, "producer", None) or producer_name,
        "oracle_expected": oracle_expected,
        "oracle_reported": oracle_reported,
        "label_rows": label_rows,
        "extracted_rows": extracted_rows,
        "paired": paired,
        "missed": missed,
        "extra": extra,
        "correct_rows": correct_rows,
        "recall": recall,
        "precision": precision,
        "row_accuracy": row_accuracy,
        "silent_wrong_rows": silent_wrong_rows,
        "silent_wrong_rate": silent_wrong_rate,
        "flagged_wrong_rows": flagged_wrong_rows,
        "state_counts": state_counts,
        "census": census,
        "latency_ms": latency_ms,
        "peak_python_mb": peak_python_mb,
        "codes": dict(sorted(codes.items())),
        "causes": dict(sorted(causes.items())),
        "mismatches": mismatches,
        # Local AI Slice 3a per-document fields: the count only (never the
        # entries -- they carry row descriptions) and the skipped-line count.
        "balance_mismatches": int(balance_mismatches),
        "lines_skipped": int(lines_skipped),
    }


def evaluate_document(
    producer_name: str,
    doc: CorpusDocument,
    corpus_root,
    row_source_factory: Callable[[], RowSource],
    show_examples: bool = False,
) -> dict:
    """Run one producer over one document through the real worksheet.

    A throwaway real ``GeneralLedger`` is built for ``doc.currency`` in a temp
    directory; ``prepare_worksheet([pdf], ledger, row_source=..., bank=doc.bank,
    statement_type=doc.statement_type)`` is timed with ``time.perf_counter``
    and its Python peak memory measured with ``tracemalloc``; the ledger and
    temp directory are always closed/removed in a ``finally``.  Nothing is
    written outside the temp directory.
    """
    pdf_path = Path(corpus_root) / doc.file
    ledger, tmp = make_evaluation_ledger(doc.currency)
    was_tracing = tracemalloc.is_tracing()
    if was_tracing:
        tracemalloc.reset_peak()
    else:
        tracemalloc.start()
    started = time.perf_counter()
    try:
        data = prepare_worksheet(
            [str(pdf_path)],
            ledger,
            row_source=row_source_factory(),
            bank=doc.bank,
            statement_type=doc.statement_type,
        )
        elapsed = time.perf_counter() - started
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        if not was_tracing:
            tracemalloc.stop()
        try:
            ledger.close()
        finally:
            tmp.cleanup()

    latency_ms = round(elapsed * 1000.0, 2)
    peak_python_mb = round(peak / (1024.0 * 1024.0), 2)
    record = data.files[0] if data.files else FileRecord()
    file_name = os.path.basename(str(pdf_path))
    skipped_lines = [
        entry for entry in data.skipped_lines
        if isinstance(entry, dict) and entry.get("file") == file_name
    ]
    return _score_document(
        producer_name=producer_name,
        doc=doc,
        record=record,
        extracted=_extracted_rows(data),
        skipped_lines=skipped_lines,
        latency_ms=latency_ms,
        peak_python_mb=peak_python_mb,
        show_examples=show_examples,
        balance_mismatches=len(data.balance_mismatches or []),
        lines_skipped=int(getattr(record, "lines_skipped", 0) or 0),
    )


# ---------------------------------------------------------------------------
# summary and bar
# ---------------------------------------------------------------------------

def _ratio(numerator: int, denominator: int) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator, 3)


def summarize_documents(results: Iterable[dict]) -> dict:
    """Aggregate per-document results for one producer (Component 2 fields).

    Denominators: ``recall``/``row_accuracy``/``silent_wrong_rate`` use the
    label rows of attempted documents; ``precision`` uses their extracted rows;
    zero denominators report ``None``.  ``census_*`` and ``oracle_*`` count
    attempted documents; ``failure_counts`` and ``cause_counts`` aggregate every
    document's codes/causes (including the document code of an abstained file).
    ``latency_ms.large_doc`` is the ``generic_bank_large`` document's latency
    when present, else the latency of the document with the most label rows
    (earliest manifest order on a tie).
    """
    rows = list(results)
    attempted = [row for row in rows if row["outcome"] in ("rows", "empty")]
    expected_rows = [row for row in rows if row["expected_outcome"] == "rows"]
    expected_abstain = [
        row for row in rows if row["expected_outcome"] == "abstain"]

    label_rows = sum(row["label_rows"] for row in attempted)
    extracted_rows = sum(row["extracted_rows"] for row in attempted)
    paired = sum(row["paired"] for row in attempted)
    missed = sum(row["missed"] for row in attempted)
    extra = sum(row["extra"] for row in attempted)
    correct_rows = sum(row["correct_rows"] for row in attempted)
    silent_wrong_rows = sum(row["silent_wrong_rows"] for row in attempted)
    silent_wrong_docs = sum(
        1 for row in attempted if row["silent_wrong_rows"] > 0)
    flagged_wrong_rows = sum(row["flagged_wrong_rows"] for row in attempted)

    raw_recall = paired / label_rows if label_rows else None
    raw_precision = paired / extracted_rows if extracted_rows else None
    raw_row_accuracy = correct_rows / label_rows if label_rows else None
    raw_silent_rate = silent_wrong_rows / label_rows if label_rows else None
    raw_f1 = None
    if raw_recall is not None and raw_precision is not None:
        denominator = raw_precision + raw_recall
        if denominator:
            raw_f1 = 2 * raw_precision * raw_recall / denominator
    min_doc = None
    doc_accuracies = [
        row["row_accuracy"] for row in attempted
        if row["label_rows"] > 0 and row["row_accuracy"] is not None]
    if doc_accuracies:
        min_doc = min(doc_accuracies)

    state_counts = {state: 0 for state in _STATE_ORDER}
    for row in attempted:
        for state, count in row["state_counts"].items():
            state_counts[state] = state_counts.get(state, 0) + count
    failure_counts: dict[str, int] = {}
    cause_counts: dict[str, int] = {}
    for row in rows:
        for code, count in row["codes"].items():
            failure_counts[code] = failure_counts.get(code, 0) + count
        for cause, count in row["causes"].items():
            cause_counts[cause] = cause_counts.get(cause, 0) + count

    census_ok = sum(1 for row in attempted if row["census"]["status"] == "ok")
    census_mismatch = sum(
        1 for row in attempted if row["census"]["status"] == "mismatch")
    census_unknown = sum(
        1 for row in attempted if row["census"]["status"] == "unknown")
    oracle_checked = sum(
        1 for row in attempted if row["extracted_rows"] >= 1)
    oracle_mismatch = sum(
        1 for row in attempted
        if row["extracted_rows"] >= 1 and row["codes"].get("ORACLE_MISMATCH", 0))

    latencies = [row["latency_ms"] for row in rows]
    large_document = None
    for row in rows:
        if row["id"] == "generic_bank_large":
            large_document = row
            break
    if large_document is None and rows:
        large_document = max(
            enumerate(rows), key=lambda item: (item[1]["label_rows"], -item[0]))[1]
    peaks = [row["peak_python_mb"] for row in rows]
    latency_summary = {
        "total": round(sum(latencies), 2) if latencies else 0.0,
        "median": round(statistics.median(latencies), 2) if latencies else None,
        "max": round(max(latencies), 2) if latencies else None,
        "large_doc": large_document["latency_ms"] if large_document else None,
    }

    return {
        "documents": len(rows),
        "expected_abstain_docs": len(expected_abstain),
        "expected_rows_docs": len(expected_rows),
        "attempted_docs": len(attempted),
        "abstained_docs": sum(1 for row in rows if row["outcome"] == "abstained"),
        "label_rows": label_rows,
        "extracted_rows": extracted_rows,
        "paired": paired,
        "missed": missed,
        "extra": extra,
        "correct_rows": correct_rows,
        "recall": None if raw_recall is None else round(raw_recall, 3),
        "precision": None if raw_precision is None else round(raw_precision, 3),
        "f1": None if raw_f1 is None else round(raw_f1, 3),
        "row_accuracy": (
            None if raw_row_accuracy is None else round(raw_row_accuracy, 3)),
        "row_accuracy_min_doc": None if min_doc is None else round(min_doc, 3),
        "silent_wrong_rows": silent_wrong_rows,
        "silent_wrong_docs": silent_wrong_docs,
        "silent_wrong_rate": (
            None if raw_silent_rate is None else round(raw_silent_rate, 3)),
        "flagged_wrong_rows": flagged_wrong_rows,
        "abstention_ok": sum(
            1 for row in expected_abstain if row["outcome"] == "abstained"),
        "abstention_unexpected": sum(
            1 for row in expected_rows if row["outcome"] == "abstained"),
        "abstention_missing": sum(
            1 for row in expected_abstain if row["outcome"] != "abstained"),
        "census_ok": census_ok,
        "census_mismatch": census_mismatch,
        "census_unknown": census_unknown,
        "oracle_checked": oracle_checked,
        "oracle_mismatch": oracle_mismatch,
        "state_counts": state_counts,
        "failure_counts": dict(sorted(failure_counts.items())),
        "cause_counts": dict(sorted(cause_counts.items())),
        "latency_ms": latency_summary,
        "peak_python_mb": {
            "max": round(max(peaks), 2) if peaks else None,
        },
    }


def _bar_checks(summary: dict) -> dict[str, dict]:
    """Evaluate each bar threshold for one producer summary."""

    def at_most(value, threshold) -> dict:
        return {
            "value": value,
            "threshold": threshold,
            "pass": value is not None and value <= threshold,
        }

    def at_least(value, threshold) -> dict:
        return {
            "value": value,
            "threshold": threshold,
            "pass": value is not None and value >= threshold,
        }

    checks: dict[str, dict] = {
        "silent_wrong_rows": at_most(
            summary.get("silent_wrong_rows"),
            BAR_THRESHOLDS["silent_wrong_rows"]),
        "silent_wrong_docs": at_most(
            summary.get("silent_wrong_docs"),
            BAR_THRESHOLDS["silent_wrong_docs"]),
        "row_accuracy_min_doc": at_least(
            summary.get("row_accuracy_min_doc"),
            BAR_THRESHOLDS["row_accuracy_min_doc"]),
        "recall": at_least(summary.get("recall"), BAR_THRESHOLDS["recall"]),
        "precision": at_least(
            summary.get("precision"), BAR_THRESHOLDS["precision"]),
        "abstention_unexpected": at_most(
            summary.get("abstention_unexpected"),
            BAR_THRESHOLDS["abstention_unexpected"]),
        "abstention_missing": at_most(
            summary.get("abstention_missing"),
            BAR_THRESHOLDS["abstention_missing"]),
    }
    expected_abstain = summary.get("expected_abstain_docs")
    checks["abstention_ok"] = {
        "value": summary.get("abstention_ok"),
        "threshold": "expected_abstain_docs",
        "pass": summary.get("abstention_ok") == expected_abstain,
    }
    threshold_states = BAR_THRESHOLDS["state_counts"]
    states = summary.get("state_counts") or {}
    states_pass = (
        all(states.get(state, 0) == count
            for state, count in threshold_states.items())
        and all(states.get(state, 0) == 0
                for state in states if state not in threshold_states)
    )
    checks["state_counts"] = {
        "value": dict(states),
        "threshold": dict(threshold_states),
        "pass": states_pass,
    }
    forbidden = BAR_THRESHOLDS["forbidden_codes"]
    failure_counts = summary.get("failure_counts") or {}
    present = sorted(
        code for code in forbidden if failure_counts.get(code, 0) > 0)
    checks["forbidden_codes"] = {
        "value": present,
        "threshold": list(forbidden),
        "pass": not present,
    }
    return checks


def build_bar(summaries: dict[str, dict]) -> dict:
    """The ``bar`` block: per-producer checks and the overall pass/None.

    Only producers in ``BAR_APPLIES_TO`` are evaluated; a producer in that list
    that is not registered is skipped.  ``pass`` is ``None`` when no producer
    subject to the bar is registered, ``True`` when every registered one
    passes, ``False`` otherwise (a ``positional`` miss fails the gate even when
    ``auto`` passes).
    """
    producers: dict[str, dict] = {}
    for name in sorted(summaries):
        if name not in BAR_APPLIES_TO:
            continue
        checks = _bar_checks(summaries[name])
        producers[name] = {
            "checks": checks,
            "pass": all(check["pass"] for check in checks.values()),
        }
    if not producers:
        overall = None
    else:
        overall = all(entry["pass"] for entry in producers.values())
    return {
        "applies_to": list(BAR_APPLIES_TO),
        "thresholds": BAR_THRESHOLDS,
        "producers": producers,
        "pass": overall,
    }


def templates_digest() -> str:
    """SHA-256 over the shipped template files sorted by name.

    Each file contributes its name and bytes (NUL-separated), so changing a
    token, a date format or a template's rule changes the report key, and a
    missing/extra file changes it too.  An absent directory or no ``*.json``
    files yields ``""`` (the 2a value).
    """
    directory = Path(config.SHIPPED_STATEMENT_TEMPLATES_DIR)
    if not directory.is_dir():
        return ""
    paths = sorted(directory.glob("*.json"), key=lambda path: path.name)
    if not paths:
        return ""
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# model decision block (Local AI Slice 3a, D13)
# ---------------------------------------------------------------------------

def _model_check(name: str, value, threshold, passed: bool) -> dict:
    return {
        "check": name, "value": value, "threshold": threshold,
        "pass": bool(passed),
    }


def _model_identity(model_telemetry, model_info) -> tuple[str | None, str | None]:
    """The model id and manifest SHA-256: the harness's verified-intent info
    when given, else the first model document's diagnostics."""
    info = dict(model_info or {})
    model_id = info.get("id")
    manifest_sha = info.get("manifest_sha256")
    for telemetry in (model_telemetry or {}).values():
        for per_doc in telemetry.values():
            if model_id is None and per_doc.get("model_id"):
                model_id = per_doc["model_id"]
            if manifest_sha is None and per_doc.get("manifest_sha256"):
                manifest_sha = per_doc["manifest_sha256"]
    return model_id, manifest_sha


def build_model_block(
    corpus: Corpus,
    producer_documents: dict[str, dict[str, dict]],
    summaries: dict[str, dict],
    model_telemetry: dict[str, dict[str, dict]] | None = None,
    model_info: dict | None = None,
) -> dict:
    """Build the ``model`` decision block (D13).

    ``evaluated`` is ``("model" in producers and corpus.id !=
    SYNTHETIC_CORPUS_ID)``; ``decisive`` is ``_corpus_kind(corpus.root) ==
    "non_synthetic"``.  The block's census is an independent all-document
    comparison of ``census_candidates(read_document_lines(pdf))`` with the
    labels' ``expected_candidates`` (never ``summary["census_*"]``).  The 13
    required checks, the value, latency and memory rules, the inconclusive
    cases and the reported-only metrics are the D13 table.  ``reason`` is set
    only on ``inconclusive``/``not_evaluated``.
    """
    telemetry = dict(model_telemetry or {})
    model_docs = producer_documents.get("model") or {}
    auto_docs = producer_documents.get("auto") or {}
    has_model = "model" in producer_documents
    has_auto = "auto" in producer_documents
    model_summary = summaries.get("model") or {}
    info = dict(model_info or {})

    evaluated = bool(has_model and corpus.id != SYNTHETIC_CORPUS_ID)
    decisive = _corpus_kind(corpus.root) == "non_synthetic"
    model_id, manifest_sha = _model_identity(telemetry, info)

    # --- independent all-document census (D6) ------------------------------
    # Every document is checked (checked == len(corpus.documents)).  A text-less
    # PDF reads as [] (app census 0); a PDF that cannot be read at all is a
    # disagreement (the census cannot be reconciled) rather than a skip.
    checked = ok = mismatched = 0
    for doc in corpus.documents:
        expected = doc.labels.expected_candidates
        try:
            app: int | None = census_candidates(
                read_document_lines(Path(corpus.root) / doc.file))
        except Exception:
            app = None
        checked += 1
        if app is not None and app == expected:
            ok += 1
        else:
            mismatched += 1
    census = {"checked": checked, "ok": ok, "mismatched": mismatched}

    # --- latency / memory from the model producer's diagnostics ------------
    model_tele = dict(telemetry.get("model") or {})
    chat_values: list[float] = []
    cold_start_s: float | None = None
    peak_totals: list[float] = []
    peak_commits: list[float] = []
    peak_worksets: list[float] = []
    for doc in corpus.documents:
        per_doc = model_tele.get(doc.id)
        if not per_doc:
            continue
        timing = per_doc.get("model_timing") or {}
        memory = per_doc.get("model_memory") or {}
        if cold_start_s is None and timing:
            cold_start_s = round(
                float(timing.get("hash_s") or 0.0)
                + float(timing.get("startup_s") or 0.0), 4)
        chat_s = timing.get("chat_s")
        if doc.expected_outcome == "rows" and chat_s is not None:
            chat_values.append(float(chat_s))
        for key, bucket in (
            ("peak_total_mb", peak_totals),
            ("peak_commit_mb", peak_commits),
            ("peak_working_set_mb", peak_worksets),
        ):
            if memory.get(key) is not None:
                bucket.append(float(memory[key]))
    max_chat_s = max(chat_values) if chat_values else None
    median_chat_s = (
        round(statistics.median(chat_values), 4) if chat_values else None)
    budget_s = 120 if corpus.id == CHALLENGE_CORPUS_ID else 300
    ceiling_mb = int(info.get("memory_ceiling_mb", DEFAULT_MEMORY_CEILING_MB))
    interval_s = float(info.get("rss_interval_s", rss_interval_s))
    peak_total_mb = max(peak_totals) if peak_totals else None
    peak_commit_mb = max(peak_commits) if peak_commits else None
    peak_working_set_mb = max(peak_worksets) if peak_worksets else None
    failure_counts = model_summary.get("failure_counts") or {}
    state_counts = model_summary.get("state_counts") or {}
    memory_kills = int(failure_counts.get("MODEL_MEMORY", 0) or 0)

    # --- value (D13) --------------------------------------------------------
    expected_rows_docs = [
        doc for doc in corpus.documents if doc.expected_outcome == "rows"]
    expected_abstain_docs = [
        doc for doc in corpus.documents if doc.expected_outcome == "abstain"]
    expected_rows_docs_resolved = sum(
        1 for doc in expected_rows_docs
        if (model_docs.get(doc.id) or {}).get("outcome") == "rows")
    auto_abstained_expected_rows_docs: int | None = None
    model_resolved_docs: int | None = None
    partial_geometry_docs: int | None = None
    if has_auto:
        auto_abstained = [
            doc for doc in expected_rows_docs
            if (auto_docs.get(doc.id) or {}).get("outcome") == "abstained"]
        auto_abstained_expected_rows_docs = len(auto_abstained)
        model_resolved_docs = sum(
            1 for doc in auto_abstained
            if (model_docs.get(doc.id) or {}).get("outcome") == "rows")
        partial_geometry_docs = sum(
            1 for doc in corpus.documents
            if (auto_docs.get(doc.id) or {}).get("outcome") == "rows"
            and (
                ((auto_docs[doc.id].get("census") or {}).get("shortfall") or 0) > 0
                or (auto_docs[doc.id].get("lines_skipped") or 0) > 0))
    value = {
        "expected_rows_docs": len(expected_rows_docs),
        "expected_rows_docs_resolved": expected_rows_docs_resolved,
        "auto_abstained_expected_rows_docs": auto_abstained_expected_rows_docs,
        "model_resolved_docs": model_resolved_docs,
        "partial_geometry_docs": partial_geometry_docs,
    }

    # --- reported-only metrics (never checks) ------------------------------
    reported = {
        "silent_wrong_docs": int(model_summary.get("silent_wrong_docs", 0) or 0),
        "recall": model_summary.get("recall"),
        "precision": model_summary.get("precision"),
        "balance_mismatches": sum(
            int((model_docs.get(doc.id) or {}).get("balance_mismatches", 0) or 0)
            for doc in corpus.documents),
    }

    # --- the 13 checks (D13) ------------------------------------------------
    checks: list[dict] = []
    if has_model:
        silent_wrong_rows = int(model_summary.get("silent_wrong_rows", 0) or 0)
        checks.append(_model_check(
            "silent_wrong_rows", silent_wrong_rows, 0, silent_wrong_rows == 0))
        row_accuracy = model_summary.get("row_accuracy")
        checks.append(_model_check(
            "row_accuracy", row_accuracy, 0.95,
            row_accuracy is not None and row_accuracy >= 0.95))
        abstention_unexpected = int(
            model_summary.get("abstention_unexpected", 0) or 0)
        checks.append(_model_check(
            "abstention_unexpected", abstention_unexpected, 0,
            abstention_unexpected == 0))
        abstention_ok = int(model_summary.get("abstention_ok", 0) or 0)
        expected_abstain_count = len(expected_abstain_docs)
        checks.append(_model_check(
            "abstention_ok", abstention_ok, expected_abstain_count,
            abstention_ok == expected_abstain_count))
        failed_expected_abstain = 0
        for doc in expected_abstain_docs:
            code = (model_docs.get(doc.id) or {}).get("failure_code")
            if code and code in MODEL_CODES and code != "MODEL_UNRESOLVED":
                failed_expected_abstain += 1
        checks.append(_model_check(
            "failed_expected_abstain", failed_expected_abstain, 0,
            failed_expected_abstain == 0))

        # Shortfall: total over expected-rows documents <= floor(0.02 * L) and
        # 0 on every balance-chain document (label oracle == "balance_chain").
        label_rows_expected = sum(
            len(doc.labels.rows) for doc in expected_rows_docs)
        budget = (2 * label_rows_expected) // 100
        total_shortfall = 0
        for doc in expected_rows_docs:
            result = model_docs.get(doc.id) or {}
            total_shortfall += max(
                0, int(result.get("label_rows", 0) or 0)
                - int(result.get("extracted_rows", 0) or 0))
        balance_chain_shortfall = 0
        for doc in corpus.documents:
            if doc.labels.oracle != "balance_chain":
                continue
            result = model_docs.get(doc.id) or {}
            balance_chain_shortfall = max(
                balance_chain_shortfall,
                max(0, int(result.get("label_rows", 0) or 0)
                    - int(result.get("extracted_rows", 0) or 0)))
        checks.append(_model_check(
            "shortfall",
            {"total": total_shortfall, "balance_chain": balance_chain_shortfall},
            {"budget": budget, "balance_chain": 0},
            total_shortfall <= budget and balance_chain_shortfall == 0))

        cannot_post = int(state_counts.get("Cannot post", 0) or 0)
        checks.append(_model_check(
            "cannot_post", cannot_post, 0, cannot_post == 0))

        chain_mismatches = sum(
            int((model_docs.get(doc.id) or {}).get("balance_mismatches", 0) or 0)
            for doc in corpus.documents
            if doc.labels.oracle == "balance_chain")
        checks.append(_model_check(
            "balance_mismatches", chain_mismatches, 0, chain_mismatches == 0))

        present_forbidden = [
            code for code in MODEL_FORBIDDEN_CODES
            if int(failure_counts.get(code, 0) or 0) > 0]
        checks.append(_model_check(
            "forbidden_codes", present_forbidden, list(MODEL_FORBIDDEN_CODES),
            not present_forbidden))

        checks.append(_model_check(
            "max_chat_s", max_chat_s, budget_s,
            max_chat_s is None or max_chat_s <= budget_s))
        checks.append(_model_check(
            "cold_start_s", cold_start_s, 90,
            cold_start_s is None or cold_start_s <= 90))
        checks.append(_model_check(
            "memory",
            {"peak_total_mb": peak_total_mb, "memory_kills": memory_kills},
            {"ceiling_mb": ceiling_mb, "memory_kills": 0},
            memory_kills == 0
            and (peak_total_mb is None or peak_total_mb <= ceiling_mb)))

        value_pass: bool
        if decisive:
            value_threshold: object = {
                "auto_abstained_expected_rows_docs": ">= 1",
                "model_resolved_docs": ">= 1",
            }
            value_pass = (
                auto_abstained_expected_rows_docs is not None
                and auto_abstained_expected_rows_docs >= 1
                and model_resolved_docs is not None
                and model_resolved_docs >= 1)
        else:
            value_threshold = {
                "expected_rows_docs_resolved": "== expected_rows_docs"}
            value_pass = expected_rows_docs_resolved == len(expected_rows_docs)
        checks.append(_model_check(
            "value",
            {"expected_rows_docs": len(expected_rows_docs),
             "expected_rows_docs_resolved": expected_rows_docs_resolved,
             "auto_abstained_expected_rows_docs": auto_abstained_expected_rows_docs,
             "model_resolved_docs": model_resolved_docs},
            value_threshold, value_pass))

    # --- status / reason / pass (D13) --------------------------------------
    status = "not_evaluated"
    reason: str | None = None
    overall_pass: bool | None = None
    if not evaluated:
        status = "not_evaluated"
        reason = (
            "model producer not run" if not has_model
            else "the 16-document corpus is the geometry bar corpus; the "
                 "model decision is not evaluated")
        overall_pass = None
    elif mismatched > 0:
        status = "inconclusive"
        reason = (
            "census disagreement — reconcile the label or the predicate "
            "before the decisive run")
        overall_pass = None
    elif decisive and not has_auto:
        status = "inconclusive"
        reason = "auto producer not run"
        overall_pass = None
    elif decisive and auto_abstained_expected_rows_docs == 0:
        status = "inconclusive"
        reason = "corpus has no geometry-abstained readable document"
        overall_pass = None
    else:
        overall_pass = bool(checks) and all(check["pass"] for check in checks)
        status = "pass" if overall_pass else "fail"
        reason = None

    return {
        "evaluated": evaluated,
        "decisive": decisive,
        "corpus_id": corpus.id,
        "model": {
            "id": model_id,
            "manifest_sha256": manifest_sha,
            "prompt_version": PROMPT_VERSION,
        },
        "census": census,
        "checks": checks,
        "latency": {
            "median_chat_s": median_chat_s,
            "max_chat_s": max_chat_s,
            "budget_s": budget_s,
            "cold_start_s": cold_start_s,
        },
        "memory": {
            "peak_total_mb": peak_total_mb,
            "peak_commit_mb": peak_commit_mb,
            "peak_working_set_mb": peak_working_set_mb,
            "ceiling_mb": ceiling_mb,
            "interval_s": interval_s,
            "gpu_vram": "not measured",
        },
        "value": value,
        "reported": reported,
        "status": status,
        "reason": reason,
        "pass": overall_pass,
    }


# ---------------------------------------------------------------------------
# report assembly
# ---------------------------------------------------------------------------

def build_report(
    corpus: Corpus,
    producer_documents: dict[str, dict[str, dict]],
    show_examples: bool = False,
    model_telemetry: dict[str, dict[str, dict]] | None = None,
    model_info: dict | None = None,
) -> dict:
    """Assemble the JSON report from per-producer per-document results.

    ``producer_documents`` maps producer name -> {document id -> result}.
    Producer names are sorted; documents keep manifest order.  The report has
    no timestamps; its only per-run values are ``latency_ms`` and
    ``peak_python_mb`` inside the producer results, the model latency/memory
    in the ``model`` block, and the model diagnostics collected by
    ``evaluate_corpus``.

    On the challenge corpus ``build_report`` overrides the bar to ``{applies_to,
    thresholds, producers: {}, pass: null, reason: "the challenge corpus is
    the model decision set"}``; ``build_bar`` and ``BAR_APPLIES_TO`` keep their
    signature and four-key output for the 16-document and non-synthetic
    corpora (the ``model`` block is added beside ``bar``).
    """
    producers: dict[str, dict] = {}
    summaries: dict[str, dict] = {}
    for name in sorted(producer_documents):
        documents = producer_documents[name]
        ordered = {
            doc.id: documents[doc.id]
            for doc in corpus.documents if doc.id in documents
        }
        summary = summarize_documents(ordered.values())
        summaries[name] = summary
        producers[name] = {"summary": summary, "documents": ordered}
    expected_abstain = sum(
        1 for doc in corpus.documents if doc.expected_outcome == "abstain")
    bar = build_bar(summaries)
    if corpus.id == CHALLENGE_CORPUS_ID:
        bar = {
            "applies_to": list(BAR_APPLIES_TO),
            "thresholds": BAR_THRESHOLDS,
            "producers": {},
            "pass": None,
            "reason": CHALLENGE_BAR_REASON,
        }
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "evaluator": EVALUATOR,
        "corpus": {
            "id": corpus.id,
            "digest": corpus.digest,
            "documents": [
                {
                    "id": doc.id,
                    "layout": doc.layout,
                    "expected_outcome": doc.expected_outcome,
                }
                for doc in corpus.documents
            ],
            "expected_abstain_docs": expected_abstain,
            "expected_rows_docs": len(corpus.documents) - expected_abstain,
        },
        "tools": {
            "reportlab": reportlab.Version,
            "pdfplumber": pdfplumber.__version__,
        },
        "templates_digest": templates_digest(),
        "producers": producers,
        "bar": bar,
        "model": build_model_block(
            corpus, producer_documents, summaries,
            model_telemetry=model_telemetry, model_info=model_info),
        "taxonomy": {
            "row_codes": list(ROW_CODES),
            "document_codes": list(DOCUMENT_CODES),
            "causes": list(MISSED_ROW_CAUSES),
        },
    }


@contextlib.contextmanager
def quiet_parser_logger():
    """Set the ``parser_integration`` logger to WARNING for the duration of a run.

    The previous level is saved and restored in a ``finally`` (also when a
    document run raises); nothing here runs at import time.
    """
    logger = logging.getLogger(_PARSER_LOGGER_NAME)
    previous_level = logger.level
    logger.setLevel(logging.WARNING)
    try:
        yield
    finally:
        logger.setLevel(previous_level)


def evaluate_corpus(
    corpus: Corpus,
    producer_names: Sequence[str] | None = None,
    show_examples: bool = False,
    producers: dict[str, Callable[[], RowSource]] | None = None,
    model_info: dict | None = None,
) -> dict:
    """Run the selected producers over ``corpus`` and return the JSON report.

    ``producer_names`` defaults to every registered producer in
    ``PRODUCERS``; ``producers`` overrides the registry (tests use a scripted
    source; ``main`` adds the ``model``/``model_only`` factories).  Names are
    sorted for a deterministic report.  The ``parser_integration`` logger is
    quieted only for the duration of the run.

    Local AI Slice 3a lifetime rules: one cached source per producer (the
    factory is called once per producer; the model factories in ``main`` also
    cache their instance), producers run sequentially, one child at a time,
    and the per-producer document loop is wrapped in ``try/finally`` so
    ``getattr(source, "close", None)`` always runs (the geometry sources have
    no ``close``).  After each document the harness reads
    ``source.last_diagnostics`` (model producers only) and collects
    ``model_timing``/``model_memory`` plus the model id for the ``model``
    block.
    """
    registry = dict(PRODUCERS if producers is None else producers)
    if producer_names is None:
        names = sorted(registry)
    else:
        names = sorted(dict.fromkeys(producer_names))
    unknown = [name for name in names if name not in registry]
    if unknown:
        raise ValueError(
            f"unknown producer(s): {', '.join(unknown)}; "
            f"registered: {', '.join(sorted(registry))}")
    if not names:
        raise ValueError("no producer selected")
    producer_documents: dict[str, dict[str, dict]] = {}
    model_telemetry: dict[str, dict[str, dict]] = {}
    with quiet_parser_logger():
        for name in names:
            factory = registry[name]
            source = factory()
            results: dict[str, dict] = {}
            telemetry: dict[str, dict] = {}
            try:
                for doc in corpus.documents:
                    results[doc.id] = evaluate_document(
                        name, doc, corpus.root, lambda: source,
                        show_examples=show_examples)
                    last = getattr(source, "last_diagnostics", None)
                    diagnostics = None
                    if isinstance(last, tuple) and len(last) == 2:
                        diagnostics = last[1]
                    if isinstance(diagnostics, dict) and (
                            "model_timing" in diagnostics
                            or "model_memory" in diagnostics):
                        telemetry[doc.id] = {
                            "model_timing": diagnostics.get("model_timing"),
                            "model_memory": diagnostics.get("model_memory"),
                            "model_id": diagnostics.get("model_id"),
                            "manifest_sha256": diagnostics.get("manifest_sha256"),
                        }
            finally:
                close = getattr(source, "close", None)
                if callable(close):
                    close()
            producer_documents[name] = results
            if telemetry:
                model_telemetry[name] = telemetry
    return build_report(
        corpus, producer_documents, show_examples=show_examples,
        model_telemetry=model_telemetry, model_info=model_info)


# ---------------------------------------------------------------------------
# console and Markdown rendering
# ---------------------------------------------------------------------------

def _fmt_metric(value: Any) -> str:
    """Format a ratio: null, or up to three decimals with at least one."""
    if value is None:
        return "null"
    text = f"{float(value):.3f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return text


def _fmt_number(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):.2f}"


def _render_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    cells = [[str(cell) for cell in row] for row in rows]
    widths = [len(header) for header in headers]
    for row in cells:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def line(values: Sequence[str]) -> str:
        return "  ".join(
            value.ljust(widths[index]) for index, value in enumerate(values)
        ).rstrip()

    output = [line(headers), "  ".join("-" * width for width in widths)]
    output.extend(line(row) for row in cells)
    return "\n".join(output)


def _md_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = [
        "| " + " | ".join(_md_cell(header) for header in headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(cell) for cell in row) + " |")
    return "\n".join(lines)


def _codes_text(codes: dict[str, int]) -> str:
    if not codes:
        return "—"
    return ", ".join(f"{code}×{count}" for code, count in sorted(codes.items()))


def _states_text(states: dict[str, int]) -> str:
    present = [f"{name}={count}" for name, count in states.items() if count]
    return ", ".join(present) if present else "—"


def format_console(report: dict) -> str:
    """The console summary table printed by ``python statement_eval.py``."""
    corpus = report["corpus"]
    lines: list[str] = []
    lines.append(
        f"Statement measurement report — corpus {corpus['id']} "
        f"(digest {corpus['digest']})")
    lines.append(
        f"{len(corpus['documents'])} documents: "
        f"{corpus['expected_rows_docs']} expected rows, "
        f"{corpus['expected_abstain_docs']} expected abstain")
    templates = report.get("templates_digest") or "(none)"
    tools = report.get("tools", {})
    lines.append(
        f"templates digest: {templates}; tools: reportlab "
        f"{tools.get('reportlab')}, pdfplumber {tools.get('pdfplumber')}")
    lines.append("")
    headers = [
        "Producer", "Attempted", "Label", "Extracted", "Paired", "Correct",
        "Recall", "Precision", "RowAcc", "SilentWrong", "SilentDocs", "Flagged",
        "AbstainOK", "AbstainUnexp", "AbstainMissing", "CensusOK",
        "CensusUnknown", "OracleChecked", "OracleMismatch", "Ready",
        "Unverified", "CannotPost",
    ]
    rows: list[list[Any]] = []
    for name in sorted(report["producers"]):
        summary = report["producers"][name]["summary"]
        states = summary["state_counts"]
        rows.append([
            name,
            summary["attempted_docs"],
            summary["label_rows"],
            summary["extracted_rows"],
            summary["paired"],
            summary["correct_rows"],
            _fmt_metric(summary["recall"]),
            _fmt_metric(summary["precision"]),
            _fmt_metric(summary["row_accuracy"]),
            summary["silent_wrong_rows"],
            summary["silent_wrong_docs"],
            summary["flagged_wrong_rows"],
            summary["abstention_ok"],
            summary["abstention_unexpected"],
            summary["abstention_missing"],
            summary["census_ok"],
            summary["census_unknown"],
            summary["oracle_checked"],
            summary["oracle_mismatch"],
            states.get("Ready", 0),
            states.get("Unverified", 0),
            states.get("Cannot post", 0),
        ])
    lines.append("Producer summary")
    lines.append(_render_table(headers, rows))
    lines.append("")
    for name in sorted(report["producers"]):
        summary = report["producers"][name]["summary"]
        failures = ", ".join(
            f"{code}={count}"
            for code, count in sorted(summary["failure_counts"].items())
        ) or "none"
        causes = ", ".join(
            f"{cause}={count}"
            for cause, count in sorted(summary["cause_counts"].items())
        ) or "none"
        latency = summary["latency_ms"]
        peak = summary["peak_python_mb"]
        lines.append(
            f"{name}: failure counts: {failures}; missed-row causes: {causes}")
        lines.append(
            f"{name}: latency total {_fmt_number(latency['total'])} ms, "
            f"max {_fmt_number(latency['max'])} ms, large doc "
            f"{_fmt_number(latency['large_doc'])} ms; peak Python memory "
            f"{_fmt_number(peak['max'])} MB")
    bar = report["bar"]
    if bar.get("reason"):
        lines.append(f"Bar: pass=null ({bar['reason']})")
    elif bar["pass"] is None:
        lines.append(
            "Bar: pass=null (no producer subject to the bar is registered: "
            + ", ".join(bar["applies_to"]) + ")")
    else:
        lines.append(f"Bar: pass={str(bar['pass']).lower()}")
    model = report.get("model")
    if model is not None:
        block_pass = (
            "null" if model["pass"] is None else str(model["pass"]).lower())
        lines.append(
            f"Model decision: evaluated={str(model['evaluated']).lower()}, "
            f"decisive={str(model['decisive']).lower()}, "
            f"status={model['status']}, pass={block_pass}")
    return "\n".join(lines)


def _md_check_value(value: Any) -> str:
    """Render a check value/threshold for the Markdown checks table."""
    if isinstance(value, dict):
        return ", ".join(
            f"{key}={_md_check_value(item)}" for key, item in value.items())
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) or "—"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return _fmt_metric(value)
    return str(value)


def _render_model_decision(report: dict) -> list[str]:
    """The ``## Model decision`` Markdown section (Local AI Slice 3a, D13)."""
    block = report.get("model")
    if block is None:
        return []
    model = block.get("model") or {}
    lines: list[str] = ["## Model decision", ""]
    block_pass = "null" if block["pass"] is None else str(block["pass"]).lower()
    lines.append(
        f"- Evaluated: `{str(block['evaluated']).lower()}`; decisive: "
        f"`{str(block['decisive']).lower()}`; status: `{block['status']}`; "
        f"pass: `{block_pass}`")
    if block.get("reason"):
        lines.append(f"- Reason: {block['reason']}")
    lines.append(
        f"- Corpus: `{block['corpus_id']}`; model: `{model.get('id')}`; "
        f"manifest SHA-256: `{model.get('manifest_sha256')}`; prompt version: "
        f"`{model.get('prompt_version')}`")
    census = block["census"]
    lines.append(
        f"- Census (independent, all documents): checked {census['checked']}, "
        f"ok {census['ok']}, mismatched {census['mismatched']}")
    lines.append("")
    if block["checks"]:
        lines.append("### Checks")
        lines.append("")
        rows = [
            [check["check"], _md_check_value(check["value"]),
             _md_check_value(check["threshold"]),
             "yes" if check["pass"] else "no"]
            for check in block["checks"]
        ]
        lines.append(_md_table(["Check", "Value", "Threshold", "Pass"], rows))
        lines.append("")
    latency = block["latency"]
    lines.append("### Latency")
    lines.append("")
    lines.append(
        f"- median chat: {_fmt_number(latency['median_chat_s'])} s; max chat: "
        f"{_fmt_number(latency['max_chat_s'])} s (budget "
        f"{_fmt_number(latency['budget_s'])} s); cold start: "
        f"{_fmt_number(latency['cold_start_s'])} s")
    lines.append("")
    memory = block["memory"]
    lines.append("### Memory")
    lines.append("")
    lines.append(
        f"- peak_total_mb: {_fmt_number(memory['peak_total_mb'])} (peak commit "
        f"{_fmt_number(memory['peak_commit_mb'])} MB + working set "
        f"{_fmt_number(memory['peak_working_set_mb'])} MB); ceiling "
        f"{memory['ceiling_mb']} MB; sampler interval {memory['interval_s']} s; "
        f"GPU VRAM: {memory['gpu_vram']}")
    lines.append("")
    value = block["value"]
    lines.append("### Value")
    lines.append("")
    lines.append(
        f"- expected-rows documents: {value['expected_rows_docs']}; resolved by "
        f"`model`: {value['expected_rows_docs_resolved']}; auto-abstained: "
        f"{_md_check_value(value['auto_abstained_expected_rows_docs'])}; "
        f"resolved by `model` among those: "
        f"{_md_check_value(value['model_resolved_docs'])}; partial geometry "
        f"documents: {_md_check_value(value['partial_geometry_docs'])}")
    lines.append("")
    reported = block["reported"]
    lines.append("### Reported metrics (not checks)")
    lines.append("")
    lines.append(
        f"- silent wrong documents: {reported['silent_wrong_docs']}; recall: "
        f"{_fmt_metric(reported['recall'])}; precision: "
        f"{_fmt_metric(reported['precision'])}; balance mismatches (all "
        f"documents): {reported['balance_mismatches']}")
    lines.append("")
    lines.append("### Per-document outcomes (`model`, `model_only`, `auto`)")
    lines.append("")
    headers = ["Producer", "Document", "Expected", "Outcome", "Failure",
               "Extracted", "Correct", "States"]
    rows = []
    for producer in ("model", "model_only", "auto"):
        documents = (
            (report.get("producers", {}).get(producer) or {}).get("documents")
            or {})
        for doc_id, result in documents.items():
            rows.append([
                producer, doc_id, result["expected_outcome"], result["outcome"],
                result["failure_code"] or "—",
                f"{result['extracted_rows']}/{result['label_rows']}",
                result["correct_rows"],
                _states_text(result["state_counts"]),
            ])
    if rows:
        lines.append(_md_table(headers, rows))
    else:
        lines.append("No model, model_only or auto producer ran.")
    lines.append("")
    return lines


def render_markdown(report: dict, show_examples: bool = False) -> str:
    """The Markdown report (Component 2 "Markdown")."""
    corpus = report["corpus"]
    tools = report.get("tools", {})
    templates = report.get("templates_digest") or ""
    lines: list[str] = []
    lines.append("# Statement measurement report")
    lines.append("")
    lines.append(
        f"- Corpus: `{corpus['id']}` — digest `{corpus['digest']}` — "
        f"{len(corpus['documents'])} documents "
        f"({corpus['expected_rows_docs']} expected rows, "
        f"{corpus['expected_abstain_docs']} expected abstain)")
    lines.append(
        f"- Templates digest: `{templates}`" if templates
        else "- Templates digest: (none in 2a)")
    lines.append(
        f"- Tools: reportlab {tools.get('reportlab')}, pdfplumber "
        f"{tools.get('pdfplumber')}")
    lines.append("")
    lines.append(
        "Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` "
        "counts rows correct on all five compared fields; silent-wrong rows "
        "are wrong rows that are default-postable.")
    lines.append("")

    names = sorted(report["producers"])
    lines.append("## Producer summary")
    lines.append("")
    headers = [
        "Producer", "Label rows", "Extracted", "Paired", "Missed", "Extra",
        "Correct", "Recall", "Precision", "F1", "Row accuracy",
        "Min doc accuracy", "Silent wrong rows", "Silent wrong docs",
        "Silent wrong rate", "Flagged wrong rows",
    ]
    rows = []
    for name in names:
        summary = report["producers"][name]["summary"]
        rows.append([
            name, summary["label_rows"], summary["extracted_rows"],
            summary["paired"], summary["missed"], summary["extra"],
            summary["correct_rows"], _fmt_metric(summary["recall"]),
            _fmt_metric(summary["precision"]), _fmt_metric(summary["f1"]),
            _fmt_metric(summary["row_accuracy"]),
            _fmt_metric(summary["row_accuracy_min_doc"]),
            summary["silent_wrong_rows"], summary["silent_wrong_docs"],
            _fmt_metric(summary["silent_wrong_rate"]),
            summary["flagged_wrong_rows"],
        ])
    lines.append(_md_table(headers, rows))
    lines.append("")
    headers = [
        "Producer", "Documents", "Attempted", "Abstained", "Expected rows",
        "Expected abstain", "Abstain OK", "Abstain unexpected",
        "Abstain missing", "Census OK", "Census mismatch", "Census unknown",
        "Oracle checked", "Oracle mismatch",
    ]
    rows = []
    for name in names:
        summary = report["producers"][name]["summary"]
        rows.append([
            name, summary["documents"], summary["attempted_docs"],
            summary["abstained_docs"], summary["expected_rows_docs"],
            summary["expected_abstain_docs"], summary["abstention_ok"],
            summary["abstention_unexpected"], summary["abstention_missing"],
            summary["census_ok"], summary["census_mismatch"],
            summary["census_unknown"], summary["oracle_checked"],
            summary["oracle_mismatch"],
        ])
    lines.append(_md_table(headers, rows))
    lines.append("")

    lines.append("## Bar check")
    lines.append("")
    bar = report["bar"]
    lines.append(
        "The bar applies to: "
        + ", ".join(f"`{name}`" for name in bar["applies_to"]) + ".")
    lines.append("")
    if bar.get("reason"):
        lines.append(
            f"Bar not applicable: {bar['reason']}. `pass` is `null`.")
    elif not bar["producers"]:
        lines.append(
            "No producer subject to the bar is registered; `pass` is `null`.")
    else:
        headers = ["Producer", "Check", "Value", "Threshold", "Pass"]
        rows = []
        for name in sorted(bar["producers"]):
            entry = bar["producers"][name]
            for check_name, check in entry["checks"].items():
                value = check["value"]
                if isinstance(value, dict):
                    value = ", ".join(f"{k}={v}" for k, v in value.items())
                elif isinstance(value, list):
                    value = ", ".join(str(item) for item in value) or "—"
                threshold = check["threshold"]
                if isinstance(threshold, dict):
                    threshold = ", ".join(
                        f"{k}={v}" for k, v in threshold.items())
                elif isinstance(threshold, list):
                    threshold = ", ".join(str(item) for item in threshold)
                rows.append([
                    name, check_name, value, threshold,
                    "yes" if check["pass"] else "no",
                ])
        lines.append(_md_table(headers, rows))
        lines.append("")
        lines.append(
            f"Overall bar pass: `{str(bar['pass']).lower()}`.")
    lines.append("")

    lines.extend(_render_model_decision(report))

    lines.append("## Per-document results")
    lines.append("")
    for name in names:
        documents = report["producers"][name]["documents"]
        lines.append(f"### {name}")
        lines.append("")
        headers = [
            "Document", "Layout", "Expected", "Outcome", "Failure",
            "Label rows", "Extracted", "Paired", "Missed", "Extra", "Correct",
            "Recall", "Precision", "Row accuracy", "Silent wrong",
            "Flagged wrong", "States", "Codes", "Causes",
        ]
        rows = []
        for doc_id, result in documents.items():
            rows.append([
                doc_id, result["layout"], result["expected_outcome"],
                result["outcome"], result["failure_code"] or "—",
                result["label_rows"], result["extracted_rows"],
                result["paired"], result["missed"], result["extra"],
                result["correct_rows"], _fmt_metric(result["recall"]),
                _fmt_metric(result["precision"]),
                _fmt_metric(result["row_accuracy"]),
                result["silent_wrong_rows"], result["flagged_wrong_rows"],
                _states_text(result["state_counts"]),
                _codes_text(result["codes"]),
                _codes_text(result["causes"]),
            ])
        lines.append(_md_table(headers, rows))
        lines.append("")

    lines.append("## Failure counts by code")
    lines.append("")
    headers = ["Producer", "Code", "Count"]
    rows = []
    for name in names:
        summary = report["producers"][name]["summary"]
        if not summary["failure_counts"]:
            rows.append([name, "—", 0])
        else:
            for code, count in sorted(summary["failure_counts"].items()):
                rows.append([name, code, count])
    lines.append(_md_table(headers, rows))
    lines.append("")
    lines.append("## Missed-row causes")
    lines.append("")
    headers = ["Producer", "Cause", "Count"]
    rows = []
    for name in names:
        summary = report["producers"][name]["summary"]
        if not summary["cause_counts"]:
            rows.append([name, "—", 0])
        else:
            for cause, count in sorted(summary["cause_counts"].items()):
                rows.append([name, cause, count])
    lines.append(_md_table(headers, rows))
    lines.append("")

    lines.append("## Silent-wrong rows")
    lines.append("")
    any_silent = False
    for name in names:
        documents = report["producers"][name]["documents"]
        entries: list[list[Any]] = []
        for doc_id, result in documents.items():
            for mismatch in result["mismatches"]:
                if not mismatch.get("silent"):
                    continue
                row = [
                    doc_id,
                    mismatch.get("label_index", "—"),
                    mismatch.get("extracted_index", "—"),
                    ", ".join(mismatch["codes"]),
                    mismatch.get("state") or "—",
                ]
                if show_examples:
                    row.extend([
                        mismatch.get("label_description", ""),
                        mismatch.get("extracted_description", ""),
                    ])
                entries.append(row)
        if entries:
            any_silent = True
            headers = [
                "Document", "Label index", "Extracted index", "Codes", "State",
            ]
            if show_examples:
                headers += ["Label description", "Extracted description"]
            lines.append(f"### {name}")
            lines.append("")
            lines.append(_md_table(headers, entries))
            lines.append("")
    if not any_silent:
        lines.append("No silent-wrong rows.")
        lines.append("")

    lines.append("## How to read this report")
    lines.append("")
    lines.append(
        "- `recall`, `precision` and `paired` count pairing only: a paired row "
        "can still be wrong on a field. Unmatched label rows are missed; "
        "unmatched extracted rows are extras.")
    lines.append(
        "- `row_accuracy` counts paired rows correct on all five compared "
        "fields (date, amount, description, direction, contra account). "
        "Descriptions are compared at the posted, 80-character-capped text.")
    lines.append(
        "- A wrong row is silent when its extracted row is default-postable "
        "(`Ready` or `Unverified`, not dropped) and flagged otherwise. "
        "`silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted "
        "documents; it is a ratio, not a percentage, and can exceed 1 when "
        "default-postable extra rows outnumber label rows.")
    lines.append(
        "- Abstention is scored separately against the manifest's "
        "`expected_outcome`; unattempted documents have no recall denominator. "
        "`attempted` means the outcome is `rows` or `empty` (no failure code).")
    lines.append(
        "- The synthetic corpus is the team's own drawing of sixteen layouts: "
        "it is a regression and self-consistency gate, not evidence of "
        "real-statement accuracy. The private real-corpus hand-off (D15) is "
        "the evidence step.")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _fail(message: str, code: int = 2) -> int:
    print(message, file=sys.stderr)
    return code


def _resolve_path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _inside_project(path: Path) -> bool:
    """True when ``path`` resolves inside the harness project root.

    Delegates to ``config.inside_project(path, root=PROJECT_ROOT)``: the
    harness keeps its module-level ``PROJECT_ROOT`` (equal to
    ``config.PROJECT_ROOT``) so the existing monkeypatch tests stay valid, and
    the symlink resolution and the "root or below" rule have one home
    (Local AI Slice 3a, D10).
    """
    return config.inside_project(path, root=PROJECT_ROOT)


def _manifest_documents(corpus_path: Path) -> list[dict] | None:
    """Manifest document dicts, or None when the manifest is unreadable/invalid."""
    try:
        with open(Path(corpus_path) / "manifest.json", "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    documents = data.get("documents")
    if not isinstance(documents, list) or not documents:
        return None
    if not all(isinstance(document, dict) for document in documents):
        return None
    return documents


def _corpus_kind(corpus_path: Path) -> str:
    """Classify a corpus as ``synthetic``, ``non_synthetic`` or ``unknown``.

    A corpus with any ``"synthetic": false`` document is non-synthetic; all
    ``synthetic`` true (the default) is synthetic.  An unreadable/invalid
    manifest is ``unknown`` and falls through to the validation error path.
    """
    documents = _manifest_documents(corpus_path)
    if documents is None:
        return "unknown"
    flags = [document.get("synthetic", True) for document in documents]
    if any(flag is False for flag in flags):
        return "non_synthetic"
    if all(flag is True for flag in flags):
        return "synthetic"
    return "unknown"


def _parse_producer_names(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [part.strip() for part in value.split(",")]


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="statement_eval.py",
        description=(
            "Measure statement row-source producers against a labelled "
            "synthetic (default) or private real corpus."))
    parser.add_argument(
        "--synthetic", action="store_true",
        help="generate the synthetic corpus into a temp directory (the default)")
    parser.add_argument(
        "--corpus", metavar="DIR",
        help="evaluate a corpus directory (same schema; private real corpora "
             "must live outside the repository)")
    parser.add_argument(
        "--synthetic-challenge", action="store_true",
        help="generate the six-document challenge corpus into a temp directory "
             "(mutually exclusive with --synthetic and --corpus)")
    parser.add_argument(
        "--local-ai-config", metavar="PATH", dest="local_ai_config",
        help="local model config for the model/model_only producers "
             "(required only when one of those producers is named)")
    parser.add_argument(
        "--producer", metavar="NAME[,NAME]",
        help="producer(s) to run (default: the geometry producers only: "
             "deterministic, template, positional, auto)")
    parser.add_argument("--json", metavar="PATH", dest="json_path",
                        help="write the JSON report to PATH")
    parser.add_argument("--md", metavar="PATH", dest="md_path",
                        help="write the Markdown report to PATH")
    parser.add_argument(
        "--show-examples", action="store_true",
        help="include row description/date text in mismatches and the report")
    parser.add_argument(
        "--validate-corpus", action="store_true",
        help="validate the corpus and exit (exit 2 on any schema error)")
    parser.add_argument(
        "--write-fixtures", metavar="DIR",
        help="write the synthetic corpus to DIR and exit 0")
    return parser


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _run_and_report(
    args,
    corpus: Corpus,
    producer_names: Sequence[str] | None,
    producers: dict[str, Callable[[], RowSource]] | None = None,
    model_info: dict | None = None,
) -> int:
    """Evaluate the corpus, print the console summary and write reports."""
    report = evaluate_corpus(
        corpus, producer_names=producer_names,
        show_examples=args.show_examples, producers=producers,
        model_info=model_info)
    print(format_console(report))
    json_path = _resolve_path(args.json_path) if args.json_path else None
    md_path = _resolve_path(args.md_path) if args.md_path else None
    try:
        if json_path is not None:
            _write_text(json_path, json.dumps(report, indent=2) + "\n")
            print(f"Wrote JSON report: {json_path}")
        if md_path is not None:
            _write_text(
                md_path,
                render_markdown(report, show_examples=args.show_examples))
            print(f"Wrote Markdown report: {md_path}")
    except OSError as error:
        return _fail(f"Could not write a report: {error}")
    return 0


def _census_report(corpus: Corpus) -> tuple[list[str], int, int]:
    """The D6 census comparison: per document ``id: app=N expected=M ok|MISMATCH``
    plus the summary ``census K/N ok`` (app census vs the labels)."""
    lines: list[str] = []
    ok = 0
    total = 0
    for doc in corpus.documents:
        app = census_candidates(
            read_document_lines(Path(corpus.root) / doc.file))
        expected = doc.labels.expected_candidates
        total += 1
        matches = app == expected
        if matches:
            ok += 1
        lines.append(
            f"{doc.id}: app={app} expected={expected} "
            f"{'ok' if matches else 'MISMATCH'}")
    lines.append(f"census {ok}/{total} ok")
    return lines, ok, total


def _print_corpus_validation(corpus: Corpus) -> int:
    """Print the existing ``Corpus valid:`` line, append the census comparison
    and return 0 when every document matches, 2 otherwise (D6)."""
    print(
        f"Corpus valid: {corpus.id} — {len(corpus.documents)} documents, "
        f"digest {corpus.digest}")
    lines, ok, total = _census_report(corpus)
    for line in lines:
        print(line)
    if ok != total:
        print(
            f"Census disagreement on {total - ok} document(s); reconcile the "
            "label or the predicate before the decisive run.", file=sys.stderr)
        return 2
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns 0 ok, 2 corpus/schema/path error, 3 producer."""
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    # --write-fixtures DIR: write the synthetic corpus there and exit 0.
    if args.write_fixtures:
        target = _resolve_path(args.write_fixtures)
        if _inside_project(target):
            return _fail(
                "Refusing to write synthetic fixtures inside the project "
                f"root: {target}.")
        try:
            corpus = generate_synthetic_corpus(target)
        except (OSError, CorpusError) as error:
            return _fail(f"Could not write the synthetic corpus: {error}")
        print(
            f"Wrote {len(corpus.documents)} documents to {target} "
            f"(digest {corpus.digest}).")
        return 0

    # Producer selection is validated before any corpus work: unknown or empty
    # names exit 3.  The union includes the model producers, which are only
    # registered when named and around --local-ai-config (Local AI Slice 3a).
    union = sorted(set(PRODUCERS) | set(MODEL_PRODUCER_NAMES))
    producer_names = _parse_producer_names(args.producer)
    if producer_names is not None:
        if not producer_names or any(not name for name in producer_names):
            return _fail(
                "No producer selected; give at least one producer name "
                f"(registered: {', '.join(union)}).", code=3)
        unknown = [
            name for name in producer_names
            if name not in PRODUCERS and name not in MODEL_PRODUCER_NAMES
        ]
        if unknown:
            return _fail(
                f"Unknown producer(s): {', '.join(unknown)}. Registered "
                f"producers: {', '.join(union)}.", code=3)

    registry: dict[str, Callable[[], RowSource]] = dict(PRODUCERS)
    model_info: dict | None = None
    model_requested = [
        name for name in (producer_names or [])
        if name in MODEL_PRODUCER_NAMES]
    if model_requested:
        if not args.local_ai_config:
            requested = ", ".join(f"'{name}'" for name in model_requested)
            return _fail(
                f"producer {requested} requires --local-ai-config PATH "
                f"(registered: {', '.join(union)}).", code=3)
        config_path = _resolve_path(args.local_ai_config)
        model_config = load_local_model_config(config_path)
        if model_config is None:
            return _fail(
                f"Could not load the local AI config from {config_path}: it "
                "is missing, disabled, invalid or inside the project root; "
                "refusing to run the model producer(s).", code=2)
        for label, path in (("weights", model_config.weights_path),
                            ("manifest", model_config.manifest_path)):
            if config.inside_project(path, root=PROJECT_ROOT):
                return _fail(
                    f"Refusing to use a local AI {label} path inside the "
                    f"project root: {path}.", code=2)
        # The manifest read here is best-effort model identity for the report;
        # the runtime still verifies the manifest and hashes the weights
        # lazily at the first model-reaching document (failure ->
        # MODEL_UNAVAILABLE there, not an exit here).
        manifest = read_manifest(model_config.manifest_path)
        model_info = {
            "id": manifest.id if manifest is not None else None,
            "manifest_sha256": (
                manifest.sha256 if manifest is not None else None),
            "memory_ceiling_mb": model_config.memory_ceiling_mb,
            "rss_interval_s": rss_interval_s,
        }
        cached_sources: dict[str, RowSource | None] = {
            "model": None, "model_only": None}

        def model_factory():
            # The chain with the model step; the single ModelRowSource (and its
            # one child) is cached for the producer's lifetime.
            if cached_sources["model"] is None:
                cached_sources["model"] = AutoRowSource(
                    model_source=ModelRowSource(config=model_config))
            return cached_sources["model"]

        def model_only_factory():
            if cached_sources["model_only"] is None:
                cached_sources["model_only"] = ModelRowSource(
                    config=model_config)
            return cached_sources["model_only"]

        registry["model"] = model_factory
        registry["model_only"] = model_only_factory

    model_registry = registry if model_requested else None
    model_info_arg = model_info if model_requested else None

    if args.synthetic and args.corpus:
        return _fail("Use either --synthetic or --corpus, not both.")
    if args.synthetic_challenge and (args.synthetic or args.corpus):
        return _fail(
            "Use either --synthetic-challenge, --synthetic or --corpus, not "
            "more than one.")

    if args.corpus:
        corpus_path = _resolve_path(args.corpus)
        kind = _corpus_kind(corpus_path)
        if kind == "synthetic" and _inside_project(corpus_path):
            return _fail(
                "Refusing to use a synthetic corpus directory inside the "
                f"project root: {corpus_path}.")
        if kind == "non_synthetic" and _inside_project(corpus_path):
            return _fail(
                "Refusing to read a non-synthetic corpus from inside the "
                f"project root: {corpus_path}. Move it outside the repository.")
        if args.validate_corpus:
            errors = validate_corpus(corpus_path)
            if errors:
                for error in errors:
                    print(f"Corpus error: {error}", file=sys.stderr)
                return 2
            corpus = load_corpus(corpus_path)
            return _print_corpus_validation(corpus)
        if kind == "non_synthetic":
            for value in (args.json_path, args.md_path):
                if not value:
                    continue
                resolved = _resolve_path(value)
                if _inside_project(resolved):
                    return _fail(
                        "Refusing to write a report for a non-synthetic corpus "
                        f"inside the project root: {resolved}.")
        try:
            corpus = load_corpus(corpus_path)
        except CorpusError as error:
            for line in str(error).splitlines():
                print(f"Corpus error: {line}", file=sys.stderr)
            return 2
        return _run_and_report(
            args, corpus, producer_names, producers=model_registry,
            model_info=model_info_arg)

    # --synthetic-challenge or the default --synthetic: generated into a
    # temporary directory and removed in a finally.  Not refused when the
    # platform temp directory sits inside the project root.
    try:
        with tempfile.TemporaryDirectory(prefix="statement_corpus_") as temp_dir:
            if args.synthetic_challenge:
                corpus = generate_challenge_corpus(Path(temp_dir))
            else:
                corpus = generate_synthetic_corpus(Path(temp_dir))
            if args.validate_corpus:
                return _print_corpus_validation(corpus)
            return _run_and_report(
                args, corpus, producer_names, producers=model_registry,
                model_info=model_info_arg)
    except CorpusError as error:
        for line in str(error).splitlines():
            print(f"Corpus error: {line}", file=sys.stderr)
        return 2
    except OSError as error:
        return _fail(f"Could not create the synthetic corpus: {error}")


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
