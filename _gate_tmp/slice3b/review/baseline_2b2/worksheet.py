"""
worksheet.py ver 0.1
For CogniFinance ver 0.9.73

Qt-free staging, validation, census and posting for the pre-write import
worksheet (Local AI Slice 1).

``prepare_worksheet`` parses the selected PDFs and builds an in-memory
``WorksheetData`` without writing anything. The dialog edits that data; only
``post_worksheet_rows`` writes new statement rows -- the rows accepted in the
dialog and the rows from declined ``Possible match`` decisions (posted by a
second worker with ``allow_possible_match=True``). ``_process_confirmed_matches``
in ``import_manager`` stays the merge writer.

State model: ``Ready``, ``Unverified``, ``Needs a check``, ``Cannot post``,
``Already imported`` and ``Possible match``; ``Dropped`` is a flag, not a
state. Classification precedence is: matcher (Possible match) ->
``_imported_id_exists`` (Already imported, overriding a row-rule failure) ->
row rules (Cannot post) -> coverage (Needs a check / Ready / Unverified).
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from import_rules import (
    attach_statement_ids,
    lines_for_posting,
    normalize_amount,
    normalize_statement_date,
    preflight_row,
)
from parser_integration import UnsupportedStatementError
from reconciliation_matcher import extract_suggested_matches

logger = logging.getLogger(__name__)

# State constants. REJECTED renders as "Cannot post"; Dropped is a flag.
READY = "Ready"
UNVERIFIED = "Unverified"
NEEDS_CHECK = "Needs a check"
REJECTED = "Cannot post"
ALREADY_IMPORTED = "Already imported"
POSSIBLE_MATCH = "Possible match"
DROPPED_LABEL = "Dropped"

#: States whose rows may be posted by ``post_worksheet_rows`` when accepted.
POSTABLE_STATES = (READY, UNVERIFIED, NEEDS_CHECK)
#: States that may be checked in the worksheet (the dialog gates Needs a check
#: behind an explicit tick; Ready/Unverified are checked by default).
CHECKABLE_STATES = POSTABLE_STATES

__all__ = [
    "ALREADY_IMPORTED",
    "DROPPED_LABEL",
    "NEEDS_CHECK",
    "POSSIBLE_MATCH",
    "POSTABLE_STATES",
    "READY",
    "REJECTED",
    "UNVERIFIED",
    "FileRecord",
    "PostSummary",
    "StagedRow",
    "WorksheetData",
    "apply_amount_edit",
    "build_review_dict",
    "default_selected_keys",
    "merge_summaries",
    "post_worksheet_rows",
    "postable_keys",
    "prepare_worksheet",
    "primary_action",
    "recompute_statement_total",
    "validate_after_edit",
]

#: Canonical statement-total copy (Component 13).  Both totals are formatted
#: to two decimals with no currency symbol; the whole-file check names the
#: printed total and the current rows sum.
_TOTAL_MISMATCH_TEMPLATE = (
    "Statement total does not match the rows read: printed {total}, "
    "rows sum to {sum}."
)
_TOTAL_UNCHECKABLE_REASON = (
    "Statement total could not be checked: a row could not be read."
)


@dataclass
class StagedRow:
    """One parsed row staged for review.

    ``tx`` is the current working row (the dialog may replace it on an edit);
    ``parsed_tx`` is the row as parsed with its statement id attached and is
    never replaced. ``imported_id``, ``row_key`` and ``dropped`` are assigned
    once in prepare; an edit never recomputes the id.
    """

    row_key: str
    file_index: int
    file_name: str
    tx: dict
    parsed_tx: dict
    imported_id: str
    state: str
    reasons: tuple[str, ...] = ()
    edited: bool = False
    dropped: bool = False
    match: dict | None = None
    #: True when the row passed its own rules and was put in ``Cannot post``
    #: by the whole-file statement-total override (or the post-time guard).
    #: Appended after ``match`` so existing positional constructions keep
    #: working.  A row that failed its own rules keeps ``total_rejected``
    #: False and its own reasons; a dropped total_rejected row stays dropped
    #: and can be ticked back on, which triggers another recompute.
    total_rejected: bool = False


@dataclass
class FileRecord:
    """What prepare learned about one selected file.

    ``proven_rows`` is not stored: coverage is recomputed from the rows'
    current states (an amount edit clears ``balance_check``, so the row becomes
    Unverified and is no longer proven).
    """

    file_index: int = 0
    file_name: str = ""
    sha256: str | None = None
    error: str | None = None
    rows_parsed: int = 0
    rows_on_document: int | None = None
    lines_skipped: int = 0
    shortfall: int | None = None
    oracle: str = "none"
    #: Structured failure taxonomy code: ``None`` on success; the
    #: ``UnsupportedStatementError.code`` (e.g. ``UNSUPPORTED_FORMAT``) when the
    #: producer raised one, else ``PARSE_ERROR``. Appended after ``oracle`` so
    #: existing positional ``FileRecord(...)`` constructions keep working.
    failure_code: str | None = None
    #: Producer identity (Local AI Slice 2b-1): diagnostics ``producer`` or the
    #: row source's ``producer_name``; ``None`` when neither is set.  Appended
    #: after ``failure_code`` with defaults so existing constructions keep
    #: working.
    producer: str | None = None
    #: The printed whole-file total reported by a producer with
    #: ``oracle == "statement_total"``; ``None`` otherwise.
    declared_total: Decimal | None = None
    #: The current sum of the file's non-dropped rows' readable amounts; set
    #: only for a ``statement_total`` file (``None`` otherwise).
    rows_total: Decimal | None = None
    #: True when the non-dropped rows sum exactly to ``declared_total``;
    #: False when the sum differs or a row's amount could not be read; None
    #: when the file has no statement-total check.
    statement_total_ok: bool | None = None


@dataclass
class WorksheetData:
    """The in-memory worksheet for one import; no derived counters."""

    run_id: str
    files: list[FileRecord]
    rows: list[StagedRow]
    skipped_lines: list[dict]
    balance_mismatches: list[dict]
    prepare_ms: int
    cancelled: bool = False


@dataclass
class PostSummary:
    """Counts from one ``post_worksheet_rows`` call.

    ``accepted`` is the number of keys the call was asked to post; ``imported``
    is what was actually written; ``rejected_match_posts`` is the declined
    ``Possible match`` portion of ``imported``. There is no ``errors`` field:
    unexpected per-row exceptions are recorded in ``refused`` with a reason.
    """

    run_id: str = ""
    accepted: int = 0
    imported: int = 0
    refused: list = field(default_factory=list)
    rejected_match_posts: int = 0
    cancelled: bool = False
    post_ms: int = 0


# ---------------------------------------------------------------------------
# row rules and coverage
# ---------------------------------------------------------------------------

def _validate_row_rules(tx, ledger):
    """Row rules in order, stopping at the first failing stage.

    Returns ``(reasons, date_str)``: ``reasons`` is empty when the row passes
    and ``date_str`` is then the normalised date; when the date itself fails,
    ``date_str`` is None and no later rule (amount, description, preflight) is
    evaluated, so a bad-date foreign-currency row on a locked account reports
    only the date reason.
    """
    if not isinstance(tx, dict):
        return ("Row could not be read.",), None

    raw_date = tx.get("date")
    date_str = normalize_statement_date(raw_date) if isinstance(raw_date, str) else None
    if not date_str:
        return (f"Date could not be read: {raw_date!r}",), None

    raw_amount = tx.get("amount")
    amount = normalize_amount(raw_amount)
    if amount is None:
        return (f"Amount could not be read: {raw_amount!r}",), None
    if amount == 0:
        return ("Amount must not be zero.",), None

    description = tx.get("description")
    if not isinstance(description, str) or not description.strip():
        return ("Description is empty.",), None

    _lines, reasons = preflight_row(tx, ledger, date_str)
    if reasons:
        return tuple(reasons), None
    return (), date_str


def _coverage_state(tx, file):
    """Coverage precedence for a row that passed its row rules."""
    if isinstance(tx, dict) and tx.get("balance_check") == "mismatch":
        return NEEDS_CHECK
    if (
        file is not None
        and getattr(file, "oracle", "none") == "balance_chain"
        and isinstance(tx, dict)
        and tx.get("balance_check") == "ok"
    ):
        return READY
    return UNVERIFIED


def _statement_total_result(rows, record):
    """The whole-file total result for one ``statement_total`` file.

    Returns ``(rows_sum, complete, matched, reason)``:

    * ``rows_sum`` is the sum of the readable amounts of the non-dropped rows
      (``Decimal("0.00")`` for none); dropped rows are excluded from the sum,
      unchecked rows are not;
    * ``complete`` is True when every non-dropped row has a readable Decimal
      amount;
    * ``matched`` is True only when the file is complete, a declared total is
      set and ``rows_sum == declared_total`` exactly;
    * ``reason`` is the current total reason, used both by the override and by
      ``recompute_statement_total``: the mismatch sentence with both totals
      formatted to two decimals (no currency symbol) when the sum was
      computable, else the "could not be checked" sentence.
    """
    amounts: list[Decimal] = []
    complete = True
    for row in rows:
        if row.dropped:
            continue
        tx = row.tx if isinstance(row.tx, dict) else None
        amount = normalize_amount(tx.get("amount")) if tx is not None else None
        if amount is None:
            complete = False
        else:
            amounts.append(amount)
    rows_sum = sum(amounts, Decimal("0.00"))
    declared = getattr(record, "declared_total", None)
    declared = normalize_amount(declared)
    matched = bool(complete and declared is not None and rows_sum == declared)
    if complete and declared is not None:
        reason = _TOTAL_MISMATCH_TEMPLATE.format(
            total=f"{declared:.2f}", sum=f"{rows_sum:.2f}")
    else:
        reason = _TOTAL_UNCHECKABLE_REASON
    return rows_sum, complete, matched, reason


def recompute_statement_total(data, file_index):
    """Recompute one file's whole-file statement-total check; return match.

    Returns ``True`` when the current non-dropped rows sum to the declared
    total, ``False`` when they do not (or a row's amount cannot be read), and
    ``None`` for a file without a ``statement_total`` oracle.

    The file's ``rows_total`` and ``statement_total_ok`` are updated first.
    Matched: every row of the file with ``total_rejected`` -- including a
    dropped one -- takes :func:`_coverage_state` (normally ``Unverified``;
    ``Needs a check`` if the row also carries a balance mismatch), clears its
    reasons and ``total_rejected``; a dropped row stays dropped, so ticking it
    back on is possible and triggers another recompute.  Not matched: every
    currently postable row of the file (``Ready``, ``Unverified``,
    ``Needs a check``, not dropped, not ``Already imported``/``Possible
    match``) becomes ``Cannot post`` with the current total reason and
    ``total_rejected = True``; rows whose own rules failed keep their own
    reasons and ``total_rejected = False``; dropped, ``Already imported`` and
    ``Possible match`` rows are untouched in this branch.  The mutation is
    intended: the dialog calls this on every edit/drop/un-drop/Select all and
    ``post_worksheet_rows`` calls it as the post-time backstop.
    """
    if file_index is None or file_index < 0 or file_index >= len(data.files):
        return None
    record = data.files[file_index]
    if getattr(record, "oracle", "none") != "statement_total":
        return None
    file_rows = [row for row in data.rows if row.file_index == file_index]
    rows_sum, _complete, matched, reason = _statement_total_result(
        file_rows, record)
    record.rows_total = rows_sum
    record.statement_total_ok = matched
    if matched:
        for row in file_rows:
            if not row.total_rejected:
                continue
            # _coverage_state never returns Ready here: a statement_total
            # file's oracle is not balance_chain.  A dropped row stays
            # dropped; only its state/reasons/flags change.
            row.state = _coverage_state(row.tx, record)
            row.reasons = ()
            row.total_rejected = False
        return True
    for row in file_rows:
        if row.dropped:
            continue
        if row.state in (ALREADY_IMPORTED, POSSIBLE_MATCH):
            continue
        if row.total_rejected or row.state in POSTABLE_STATES:
            # A row whose own-rule failure an edit just fixed is postable
            # again, and every row of a previously matched file is postable;
            # both are caught here.  A row already total_rejected gets the
            # current reason (e.g. mismatch -> could-not-be-checked).
            row.state = REJECTED
            row.reasons = (reason,)
            row.total_rejected = True
        # else: a row whose own rules failed stays Cannot post with its own
        # reasons and total_rejected False.
    return False


def validate_after_edit(tx, ledger, file=None):
    """Re-run the row rules and the coverage precedence after an edit.

    Returns ``(state, reasons)``. An amount edit has cleared ``balance_check``,
    so the row becomes Unverified; a date or description edit keeps it. The
    row's statement id is not recomputed here.
    """
    reasons, _date_str = _validate_row_rules(tx, ledger)
    if reasons:
        return REJECTED, tuple(reasons)
    return _coverage_state(tx, file), ()


def _row_order_key(row):
    """(file_index, row_index) from the row key; used by the single writer."""
    try:
        row_index = int(str(row.row_key).rsplit(":", 1)[1])
    except (IndexError, ValueError):
        row_index = 0
    return (row.file_index, row_index)


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------

def _emit_progress(progress, fraction, message):
    if progress is not None:
        progress(fraction, message)


def prepare_worksheet(
    files,
    ledger,
    row_source,
    bank=None,
    statement_type="auto",
    progress=None,
    cancel=None,
):
    """Parse ``files`` into in-memory ``WorksheetData``; never writes.

    Normative per-file pipeline: read bytes and hash -> parse -> normalise
    amounts -> validate rows (date; if the date parses, amount, description,
    preflight) -> attach ids to every row -> matcher on valid rows ->
    ``_imported_id_exists`` on every remaining row with an id -> coverage
    states. ``cancel()`` is checked before each file's read/hash/parse; when it
    returns True prepare stops and returns the partial data with
    ``cancelled=True``. A per-file exception is logged on the ``worksheet``
    logger and recorded on ``FileRecord.error``; it does not abort the other
    files.
    """
    started = time.perf_counter()
    run_id = uuid.uuid4().hex
    file_paths = list(files or [])
    total_files = len(file_paths)
    files_out: list[FileRecord] = []
    rows_out: list[StagedRow] = []
    skipped_all: list[dict] = []
    mismatches_all: list[dict] = []
    occurrence_counts: dict = {}
    cancelled = False

    for file_index, raw_path in enumerate(file_paths):
        if cancel is not None and cancel():
            cancelled = True
            break

        file_name = os.path.basename(str(raw_path))
        _emit_progress(
            progress,
            file_index / total_files if total_files else 1.0,
            f"Parsing {file_name}...",
        )
        sha256 = None
        try:
            with open(raw_path, "rb") as handle:
                blob = handle.read()
            sha256 = hashlib.sha256(blob).hexdigest()
            file_key = sha256[:16]

            parsed_rows, diagnostics = row_source.parse(
                raw_path, ledger, bank=bank, statement_type=statement_type)
            if not isinstance(diagnostics, dict):
                diagnostics = {}
            rows = list(parsed_rows or [])

            file_skipped = []
            for skipped in diagnostics.get("skipped_lines", []) or []:
                if isinstance(skipped, dict):
                    file_skipped.append({"file": file_name, **skipped})
                else:
                    file_skipped.append(
                        {"file": file_name, "line": str(skipped), "reason": ""})
            file_mismatches = []
            for mismatch in diagnostics.get("balance_mismatches", []) or []:
                if isinstance(mismatch, dict):
                    file_mismatches.append({"file": file_name, **mismatch})

            on_document = diagnostics.get("rows_on_document")
            if on_document is not None:
                try:
                    on_document = int(on_document)
                except (TypeError, ValueError):
                    on_document = None
            # Oracle/producer/total fields (Local AI Slice 2b-1).  A
            # statement_total oracle without a readable printed total falls
            # back to "none": no check is claimed that cannot run.  The
            # declared total is only kept for an actual statement_total file.
            oracle = diagnostics.get("oracle")
            if oracle not in ("balance_chain", "statement_total", "none"):
                oracle = "none"
            declared_total = normalize_amount(diagnostics.get("declared_total"))
            if oracle == "statement_total" and declared_total is None:
                oracle = "none"
            if oracle != "statement_total":
                declared_total = None
            producer = (
                diagnostics.get("producer")
                or getattr(row_source, "producer_name", None)
            )
            rows_parsed = len(rows)
            shortfall = (
                max(0, on_document - rows_parsed)
                if on_document is not None
                else None
            )
            record = FileRecord(
                file_index=file_index,
                file_name=file_name,
                sha256=sha256,
                error=None,
                rows_parsed=rows_parsed,
                rows_on_document=on_document,
                lines_skipped=len(file_skipped),
                shortfall=shortfall,
                oracle=oracle,
                producer=producer,
                declared_total=declared_total,
            )

            # Working dict per raw row. A non-dict row becomes {} (and is a
            # "Row could not be read." rejection) but still gets a statement id.
            parsed = []
            is_dict_row = []
            for raw_row in rows:
                if isinstance(raw_row, dict):
                    parsed.append(dict(raw_row))
                    is_dict_row.append(True)
                else:
                    parsed.append({})
                    is_dict_row.append(False)

            # Normalise amounts before validation, id construction and counting.
            for tx in parsed:
                amount = normalize_amount(tx.get("amount"))
                if amount is not None:
                    tx["amount"] = amount

            # Row-rule validation (preflight is read-only).
            rule_reasons = []
            for index, tx in enumerate(parsed):
                if not is_dict_row[index]:
                    rule_reasons.append(("Row could not be read.",))
                    continue
                reasons, _date_str = _validate_row_rules(tx, ledger)
                rule_reasons.append(reasons)

            # Statement ids on every row, before the matcher runs.
            attach_statement_ids(parsed, file_key, occurrence_counts)

            # Matcher on the rows that passed the row rules.
            valid_indices = [
                index for index, reasons in enumerate(rule_reasons) if not reasons
            ]
            valid_rows = [parsed[index] for index in valid_indices]
            matched: dict[int, dict] = {}
            if valid_rows:
                _unique, suggested = extract_suggested_matches(valid_rows, ledger)
                by_identity = {
                    id(tx): index
                    for index, tx in zip(valid_indices, valid_rows)
                }
                for match in suggested or []:
                    matched_tx = match.get("parsed_tx") if isinstance(match, dict) else None
                    index = by_identity.get(id(matched_tx))
                    if index is None and isinstance(matched_tx, dict):
                        # Defensive fallback: map by statement id.
                        imported_id = matched_tx.get("imported_id")
                        for candidate_index in valid_indices:
                            if parsed[candidate_index].get("imported_id") == imported_id:
                                index = candidate_index
                                break
                    if index is not None and index not in matched:
                        matched[index] = match

            # Classification precedence: matcher -> id check -> row rules ->
            # coverage.
            for row_index, tx in enumerate(parsed):
                imported_id = tx.get("imported_id", "")
                reasons = rule_reasons[row_index]
                match = matched.get(row_index)
                if match is not None:
                    state = POSSIBLE_MATCH
                    reasons = ()
                elif imported_id and ledger._imported_id_exists(imported_id):
                    state = ALREADY_IMPORTED
                    reasons = ()
                elif reasons:
                    state = REJECTED
                else:
                    state = _coverage_state(tx, record)
                    reasons = ()
                rows_out.append(StagedRow(
                    row_key=f"{file_index}:{row_index}",
                    file_index=file_index,
                    file_name=file_name,
                    tx=tx,
                    parsed_tx=tx,
                    imported_id=imported_id,
                    state=state,
                    reasons=tuple(reasons),
                    edited=False,
                    dropped=False,
                    match=match,
                ))

            # Whole-file statement-total override: after the per-row states
            # are assigned, a statement_total file whose non-dropped rows do
            # not sum to the declared total puts every postable row of the
            # file in Cannot post with the total reason.  Rows already Cannot
            # post for their own reasons keep their own reasons; Already
            # imported / Possible match rows are untouched.  A matching sum
            # changes no state: rows stay Unverified (or Needs a check), never
            # Ready.
            if oracle == "statement_total":
                file_rows = [
                    row for row in rows_out if row.file_index == file_index
                ]
                rows_sum, _complete, matched, total_reason = (
                    _statement_total_result(file_rows, record))
                record.rows_total = rows_sum
                record.statement_total_ok = matched
                if not matched:
                    for row in file_rows:
                        if row.state in POSTABLE_STATES:
                            row.state = REJECTED
                            row.reasons = (total_reason,)
                            row.total_rejected = True

            files_out.append(record)
            skipped_all.extend(file_skipped)
            mismatches_all.extend(file_mismatches)
        except Exception as error:  # a bad file never aborts the other files
            logger.exception("PDF Import: %s failed: %s", file_name, error)
            failure_code = (
                error.code
                if isinstance(error, UnsupportedStatementError)
                else "PARSE_ERROR"
            )
            files_out.append(FileRecord(
                file_index=file_index,
                file_name=file_name,
                sha256=sha256,
                error=str(error),
                rows_parsed=0,
                rows_on_document=None,
                lines_skipped=0,
                shortfall=None,
                oracle="none",
                failure_code=failure_code,
            ))

    _emit_progress(
        progress, 1.0, "Import cancelled." if cancelled else "Import complete.")
    prepare_ms = int(round((time.perf_counter() - started) * 1000))
    return WorksheetData(
        run_id=run_id,
        files=files_out,
        rows=rows_out,
        skipped_lines=skipped_all,
        balance_mismatches=mismatches_all,
        prepare_ms=prepare_ms,
        cancelled=cancelled,
    )


# ---------------------------------------------------------------------------
# edits
# ---------------------------------------------------------------------------

def apply_amount_edit(tx, magnitude) -> dict:
    """Return a dict copy of ``tx`` with a new signed amount and rebuilt lines.

    The sign is the parsed row's sign; when the parsed amount is unreadable (or
    zero) it comes from ``tx["direction"]``: outflow negative, inflow positive,
    default negative. A simple two-line row is rebuilt with the same accounts
    and direction -- the originally debited account gets ``dr = magnitude`` and
    the originally credited account gets ``cr = magnitude``. ``balance_check``
    is removed: the chain verified the parsed amount, not the edited one, so
    the row re-validates as Unverified (still postable).
    """
    if not isinstance(tx, dict):
        raise ValueError("Row could not be read.")
    edited = dict(tx)

    magnitude_value = normalize_amount(magnitude)
    if magnitude_value is None:
        raise ValueError("Enter an amount like 20.00.")
    magnitude_dec = abs(magnitude_value)

    parsed = normalize_amount(tx.get("amount"))
    if parsed is not None and parsed != 0:
        positive = parsed > 0
    else:
        positive = tx.get("direction") == "inflow"
    edited["amount"] = magnitude_dec if positive else -magnitude_dec

    lines = tx.get("lines")
    if isinstance(lines, (list, tuple)) and len(lines) == 2:
        debit_index = None
        credit_index = None
        for index, line in enumerate(lines):
            if not isinstance(line, (list, tuple)) or len(line) < 3:
                continue
            dr = normalize_amount(line[1])
            cr = normalize_amount(line[2])
            if dr is not None and dr > 0 and debit_index is None:
                debit_index = index
            elif cr is not None and cr > 0 and credit_index is None:
                credit_index = index
        if debit_index is None and credit_index is None:
            debit_index, credit_index = 0, 1
        elif debit_index is None:
            debit_index = 1 - credit_index
        elif credit_index is None:
            credit_index = 1 - debit_index
        zero = Decimal("0.00")
        rebuilt = []
        for index, line in enumerate(lines):
            account = line[0]
            if index == debit_index:
                rebuilt.append((account, magnitude_dec, zero))
            else:
                rebuilt.append((account, zero, magnitude_dec))
        edited["lines"] = rebuilt

    edited.pop("balance_check", None)
    return edited


# ---------------------------------------------------------------------------
# posting: the one writer for new statement rows
# ---------------------------------------------------------------------------

def _refusal(row, date_value, description, reason):
    return {
        "file": row.file_name,
        "row_key": row.row_key,
        "date": date_value,
        "description": description,
        "reason": reason,
    }


def post_worksheet_rows(
    data,
    accepted_keys,
    ledger,
    progress=None,
    cancel=None,
    merchant_learning=None,
    allow_possible_match=False,
) -> PostSummary:
    """Post the accepted staged rows, one ``record_transaction`` per row.

    The only writer of new statement rows: accepted worksheet rows (Ready,
    Unverified, Needs a check, not dropped) and -- with
    ``allow_possible_match=True``, the declined-match path -- accepted Possible
    match rows. Rejected, Already imported and dropped rows never post. Never
    writes the run log. A refusal or unexpected exception is recorded in
    ``refused`` and the other rows continue. ``cancelled`` is set when
    ``cancel()`` returns True between rows; already-posted rows stay.

    Statement-total post guard: after ``to_post`` is built, every
    ``statement_total`` file with accepted rows is recomputed; if its
    non-dropped rows do not sum to the declared total, one refusal per
    accepted row of that file (with the total reason) is recorded, nothing
    from that file is posted, and the other files' rows proceed.
    """
    started = time.perf_counter()
    accepted = len(accepted_keys or [])
    accepted_set = set(accepted_keys or [])
    allowed_states = set(POSTABLE_STATES)
    if allow_possible_match:
        allowed_states.add(POSSIBLE_MATCH)

    ordered = sorted(data.rows, key=_row_order_key)
    to_post = [
        row for row in ordered
        if row.row_key in accepted_set
        and not row.dropped
        and row.state in allowed_states
    ]

    refused: list[dict] = []
    # Whole-file statement-total post guard (Local AI Slice 2b-1).  The
    # accepted set was computed by the dialog against an earlier state; build
    # to_post first, then recompute every statement_total file that has
    # accepted rows.  If the sum no longer matches (or a row's amount cannot
    # be read), refuse one entry per accepted row of that file with the total
    # reason and post nothing from that file; the other files' rows proceed
    # unchanged.  The data mutation is intended: it is the same recompute the
    # dialog uses.
    accepted_by_file: dict[int, list[StagedRow]] = {}
    for row in to_post:
        accepted_by_file.setdefault(row.file_index, []).append(row)
    skipped_files: set[int] = set()
    for file_index in sorted(accepted_by_file):
        if not (0 <= file_index < len(data.files)):
            continue
        record = data.files[file_index]
        if getattr(record, "oracle", "none") != "statement_total":
            continue
        matched = recompute_statement_total(data, file_index)
        if matched is not False:
            continue
        file_rows = [row for row in data.rows if row.file_index == file_index]
        _rows_sum, _complete, _matched, total_reason = _statement_total_result(
            file_rows, record)
        for row in accepted_by_file[file_index]:
            tx = row.tx if isinstance(row.tx, dict) else None
            raw_date = tx.get("date") if tx is not None else None
            description = tx.get("description", "") if tx is not None else ""
            if not isinstance(description, str):
                description = str(description)
            date_value = "" if raw_date is None else str(raw_date)
            refused.append(_refusal(
                row, date_value, description, total_reason))
        skipped_files.add(file_index)
    post_rows = [
        row for row in to_post if row.file_index not in skipped_files
    ]

    imported = 0
    rejected_match_posts = 0
    cancelled = False
    total = len(post_rows)

    for position, row in enumerate(post_rows, start=1):
        if cancel is not None and cancel():
            cancelled = True
            break

        tx = row.tx if isinstance(row.tx, dict) else None
        raw_date = tx.get("date") if tx is not None else None
        description = tx.get("description", "") if tx is not None else ""
        if not isinstance(description, str):
            description = str(description)
        date_value = "" if raw_date is None else str(raw_date)

        _emit_progress(
            progress,
            (position - 1) / total if total else 0.0,
            f"Recording transaction {position}/{total} - {row.file_name}",
        )

        date_str = (
            normalize_statement_date(raw_date)
            if isinstance(raw_date, str)
            else None
        )
        if not date_str:
            refused.append(_refusal(
                row, date_value, description,
                f"Date could not be read: {raw_date!r}"))
            continue

        try:
            lines = lines_for_posting(tx, ledger, date_str)
            ok, message = ledger.record_transaction(
                date_str,
                description,
                lines,
                imported_id=row.imported_id,
                surface="import",
                persist=True,
            )
        except Exception as error:  # unexpected per-row failure: refuse, continue
            refused.append(_refusal(row, date_str, description, str(error)))
            continue

        if not ok:
            refused.append(_refusal(row, date_str, description, message))
            continue

        imported += 1
        is_declined_match = row.state == POSSIBLE_MATCH
        if is_declined_match:
            rejected_match_posts += 1

        # Merchant learning is a passive side channel: a failure there must
        # never turn an already-written row into a refusal.
        if merchant_learning is not None:
            try:
                merchant_learning(ledger, tx, row)
            except Exception:
                logger.exception(
                    "PDF Import: merchant learning failed for '%s'", description)

        statement_balance = tx.get("statement_balance")
        contra_account = tx.get("contra_account")
        if statement_balance is not None and contra_account:
            source = "rejected_match" if is_declined_match else row.file_name
            try:
                ledger.record_statement_balance(
                    contra_account, date_str, statement_balance, source=source)
            except Exception as error:
                logger.warning(
                    "PDF Import: could not record the statement balance for "
                    "'%s' (%s): %s", description, date_str, error)
        elif statement_balance is not None:
            logger.warning(
                "PDF Import: '%s' (%s) has a statement balance but no contra "
                "account; the balance was not recorded.", description, date_str)

    # A cancel that arrives while the last row is being posted (or before a
    # zero-row post starts) still marks the run cancelled, as the old wrapper's
    # post-loop check did.
    if not cancelled and cancel is not None and cancel():
        cancelled = True

    _emit_progress(
        progress, 1.0,
        "Import cancelled." if cancelled else "Import complete.")
    post_ms = int(round((time.perf_counter() - started) * 1000))
    return PostSummary(
        run_id=data.run_id,
        accepted=accepted,
        imported=imported,
        refused=refused,
        rejected_match_posts=rejected_match_posts,
        cancelled=cancelled,
        post_ms=post_ms,
    )


# ---------------------------------------------------------------------------
# summaries and review dicts
# ---------------------------------------------------------------------------

def merge_summaries(base, declined) -> PostSummary:
    """Combine the worksheet post and the declined-match post.

    ``accepted`` sums both (the total the run intended to post, Decision 14);
    ``imported`` sums both (the rows actually written); ``rejected_match_posts``
    is the declined-match portion of ``imported``; ``refused`` is concatenated;
    ``cancelled`` is ORed; ``post_ms`` is summed.
    """
    if declined is None:
        return PostSummary(
            run_id=base.run_id,
            accepted=base.accepted,
            imported=base.imported,
            refused=list(base.refused),
            rejected_match_posts=base.rejected_match_posts,
            cancelled=bool(base.cancelled),
            post_ms=base.post_ms or 0,
        )
    return PostSummary(
        run_id=base.run_id or declined.run_id,
        accepted=base.accepted + declined.accepted,
        imported=base.imported + declined.imported,
        refused=list(base.refused) + list(declined.refused),
        rejected_match_posts=declined.imported,
        cancelled=bool(base.cancelled or declined.cancelled),
        post_ms=(base.post_ms or 0) + (declined.post_ms or 0),
    )


def _state_count(rows, state) -> int:
    """Non-dropped rows in ``state``; a dropped row counts under Dropped only."""
    return sum(1 for row in rows if row.state == state and not row.dropped)


def build_review_dict(data, post, legacy=False) -> dict:
    """Derive the review dict from the staged rows, files and post summary.

    Split shape (the application path): ``rejected_by_ledger`` is
    ``post.refused`` only and ``not_posted`` carries the Cannot post rows plus
    the file errors. Legacy shape (the compatibility wrapper): no ``not_posted``
    key; ``rejected_by_ledger`` is ``post.refused`` followed by those entries,
    and each suggestion carries ``"file"``. Counts are state-based: an
    Unverified row counts in ``unverified_count`` even if the ledger refused it,
    and dropped rows are excluded from their state's count and from
    ``not_posted``.
    """
    rows = list(data.rows)
    not_posted = []
    for row in rows:
        if row.state != REJECTED or row.dropped:
            continue
        tx = row.tx if isinstance(row.tx, dict) else {}
        parsed_tx = row.parsed_tx if isinstance(row.parsed_tx, dict) else {}
        not_posted.append({
            "file": row.file_name,
            "date": tx.get("date") or parsed_tx.get("date") or "",
            "description": tx.get("description", ""),
            "reason": "; ".join(row.reasons),
        })

    first_error = None
    for file_record in data.files:
        if file_record.error:
            not_posted.append({
                "file": file_record.file_name,
                "date": "",
                "description": "file could not be read",
                "reason": file_record.error,
            })
            if first_error is None:
                first_error = file_record.error

    matches = []
    for row in rows:
        if row.state != POSSIBLE_MATCH or row.dropped:
            continue
        match = row.match if isinstance(row.match, dict) else {}
        if legacy:
            matches.append({**match, "file": row.file_name})
        else:
            matches.append(row.match if row.match is not None else {})

    refused = list(post.refused)
    review = {
        "skipped_lines": list(data.skipped_lines),
        "balance_mismatches": list(data.balance_mismatches),
        "unverified_count": _state_count(rows, UNVERIFIED),
        "suggested_matches": matches,
        "skipped_duplicates": _state_count(rows, ALREADY_IMPORTED),
        "accepted": post.accepted,
        "cancelled": bool(post.cancelled),
        "error": first_error,
        "rejected_by_ledger": refused + not_posted if legacy else refused,
    }
    if not legacy:
        review["not_posted"] = not_posted
    return review


# ---------------------------------------------------------------------------
# dialog-facing helpers
# ---------------------------------------------------------------------------

def possible_match_count(data) -> int:
    """D: Possible match rows (never droppable, so dropped is irrelevant)."""
    return sum(
        1 for row in data.rows
        if row.state == POSSIBLE_MATCH and not row.dropped
    )


def default_selected_keys(data) -> list[str]:
    """Ready and Unverified rows, not dropped; in data rows order."""
    return [
        row.row_key for row in data.rows
        if not row.dropped and row.state in (READY, UNVERIFIED)
    ]


def postable_keys(data) -> list[str]:
    """Ready, Unverified and Needs a check rows, not dropped; data rows order."""
    return [
        row.row_key for row in data.rows
        if not row.dropped and row.state in POSTABLE_STATES
    ]


def primary_action(data, checked_keys):
    """The one primary action for the current checked rows.

    ``("post", keys)`` when N > 0 checked postable rows; else ``("review", [])``
    when a Possible match exists; else ``("done", [])`` when rows exist; else
    ``(None, [])`` for zero rows. The shortfall acknowledgement is a button
    gate in the dialog, not part of this label decision.
    """
    checked = set(checked_keys or [])
    keys = [key for key in postable_keys(data) if key in checked]
    if keys:
        return ("post", keys)
    if possible_match_count(data) > 0:
        return ("review", [])
    if data.rows:
        return ("done", [])
    return (None, [])
