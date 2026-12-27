"""Local AI Slice 3a: the selection contract, prompt, reply parsing, resolution
and the model-independent census (``model_extract.py``).

The model is a *selector*, never a writer (D1/D2): it receives the document's
lettered lines and replies with base-26 line ids, role letters (``D`` date,
``A`` amount, ``B`` balance, ``I`` ignore, ``S`` description word), a kind
(``row``/``cont``/``opening``/``closing``/``total``) and an optional
``date_order`` hint.  A reply containing any digit is rejected whole.  The
application then resolves the selection to source words: the description is
the contiguous source words strictly between the last ``D`` word and the first
``A``/``B`` word (excluding CR/DR markers) plus every word of the continuation
lines; the amount is the single money-shaped ``A`` word plus any adjacent
CR/DR marker; every date, amount and balance is parsed by the existing money
and date code; account type, sign rule, currency and the balance chain are the
existing deterministic rules (the sign/balance loop is duplicated here for the
experiment; ``positional_extract.extract_statement`` is not refactored).

One request per document: the caps are ``max_lines`` (150) and
``max_prompt_chars`` (60,000, measured on the rendered ``DOCUMENT LINES:``
payload); a document over either raises ``MODEL_UNRESOLVED`` before anything
is sent.  A digit or unparseable/wrong-shape JSON is retried once with a
no-statement-text correction hint; a second failure is ``MODEL_OUTPUT``.  A
per-entry structural problem is a skipped line ``MODEL_ROW_INVALID`` and the
rest of the reply is kept.  Zero rows, an undeterminable account type/sign
rule or an over-cap document raise ``MODEL_UNRESOLVED``.

``extract_with_model`` raises :class:`model_runtime.ModelFailure` (including
``NO_TEXT_LAYER``); the ``ModelFailure`` -> ``UnsupportedStatementError``
mapping lives in ``row_source.ModelRowSource``.  Failure detail strings and
skipped lines are statement-free: ids, codes, counts and reasons only -- never
statement words, prompt text or reply text.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any

from parser_integration import UnsupportedStatementError, raw_rows_to_import_lines
from positional_extract import (
    BALANCE_TOLERANCE,
    NO_TEXT_LAYER_MESSAGE,
    _MONEY_TOKEN_RE,
    cr_dr_marker,
    infer_account_type,
    infer_currency,
    infer_sign_rule,
    parse_amount_with_marker,
    parse_date,
    read_document_lines,
)
from statement_templates import find_date_shapes

from model_runtime import (
    DEFAULT_MAX_LINES,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MAX_PROMPT_CHARS,
    MODEL_CANCELLED,
    MODEL_CODES,
    MODEL_MEMORY,
    MODEL_MESSAGES,
    MODEL_OUTPUT,
    MODEL_TIMEOUT,
    MODEL_UNAVAILABLE,
    MODEL_UNRESOLVED,
    ModelFailure,
)

logger = logging.getLogger(__name__)

PROMPT_VERSION = "2"

# ---------------------------------------------------------------------------
# skipped-line codes (the two new ones defined here; the four content codes
# are the engine's existing skipped-line codes, reused unchanged)
# ---------------------------------------------------------------------------

DATE_UNPARSEABLE = "DATE_UNPARSEABLE"
AMOUNT_UNPARSEABLE = "AMOUNT_UNPARSEABLE"
UNSUPPORTED_CREDIT_ROW = "UNSUPPORTED_CREDIT_ROW"
UNMATCHED_LINE = "UNMATCHED_LINE"
MODEL_ROW_INVALID = "MODEL_ROW_INVALID"
ZERO_AMOUNT = "ZERO_AMOUNT"

SKIPPED_CODES: tuple[str, ...] = (
    DATE_UNPARSEABLE,
    AMOUNT_UNPARSEABLE,
    UNSUPPORTED_CREDIT_ROW,
    UNMATCHED_LINE,
    MODEL_ROW_INVALID,
    ZERO_AMOUNT,
)

#: Date formats tried first per order, then the order-free formats (D3).  The
#: slashed and dotted defaults are NOT in the order-free list.
DATE_ORDER_FORMATS: dict[str, tuple[str, ...]] = {
    "dmy": ("%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y"),
    "mdy": ("%m/%d/%Y", "%m-%d-%Y"),
    "ymd": ("%Y-%m-%d", "%Y/%m/%d"),
}
ORDER_FREE_FORMATS: tuple[str, ...] = (
    "%d %b %Y", "%b %d %Y", "%d %b %y", "%d-%b-%Y", "%b %d",
)
DATE_ORDERS: tuple[str, ...] = ("dmy", "mdy", "ymd")

#: The pre-registered D6 summary vocabulary (a line whose normalised text
#: contains one of these phrases is not a census candidate).
SUMMARY_PHRASES: tuple[str, ...] = (
    "opening balance", "closing balance", "previous balance",
    "balance brought forward", "balance carried forward", "new balance",
    "payment due", "minimum payment", "statement period", "amount due",
    "total purchases", "total payments", "total amount", "total due",
    "total for",
)

_PAGE_FOOTER_RE = re.compile(r"\bpage\s+\d+\s+of\s+\d+\b", re.IGNORECASE)
_CARD_NUMBER_RE = re.compile(r"\bcard\s+number\b", re.IGNORECASE)
_DIGIT_RE = re.compile(r"[0-9]")
_LINE_ID_RE = re.compile(r"^[a-z]+$")
_ALPHA_RE = re.compile(r"[A-Za-z]")

#: The fixed prompt (no digit appears anywhere; the worked example is letters
#: only).  Versioned by :data:`PROMPT_VERSION`.
SYSTEM_PROMPT = (
    "You read bank and credit-card statements and select the source words of "
    "transaction rows. You never write a value: no amount, date, balance, "
    "description or other text is copied into the reply, and no digit may "
    "appear anywhere in the reply.\n\n"
    "The user message begins with DOCUMENT LINES: and then lists the "
    "document's lines, one per line, as <id>: word word ... . Reply with JSON "
    "only, in this shape:\n"
    '{"date_order": "dmy" | "mdy" | "ymd", "rows": [{"line": "<id>", '
    '"kind": "row" | "cont" | "opening" | "closing" | "total", '
    '"roles": "<letters>"}]}\n\n'
    "For every line you select, give a role string with exactly one letter "
    "per word of that line: D = date word, A = amount word, B = balance word, "
    "I = ignore, S = description word.\n"
    "- kind row: the D words are the date; the single money-shaped A word is "
    "the amount; the single money-shaped B word is the running balance; the "
    "words strictly between the last D word and the first A or B word are the "
    "description (S or I are both accepted there).\n"
    "- kind cont: a continuation of the previous row's description; use S for "
    "its words and no D, A or B; it must follow a row.\n"
    "- kind opening, closing or total: exactly one money-shaped word is A and "
    "every other word is I.\n"
    "- date_order is dmy, mdy or ymd; give it when the dates are ambiguous.\n"
    "- Select only transaction rows, their continuation lines and the opening, "
    "closing and total lines. Do not select title lines, column headers, "
    "footers, summary lines or prose.\n"
    "- Reply with letters and JSON only: any digit makes the whole reply "
    "unusable.\n\n"
    "Worked example. For the lines\n"
    "a: day COFFEE SHOP amount running\n"
    "b: total amount\n"
    "reply:\n"
    '{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", '
    '"roles": "DSSAB"}, {"line": "b", "kind": "total", '
    '"roles": "IA"}]}\n'
    "Line a has five words, so its role string has five letters "
    "(D + S + S + A + B = DSSAB); line b has two words, so its role string "
    "has two letters (I + A = IA). A role string never contains spaces."
)

#: Appended to the user message for the one whole-reply retry; contains no
#: statement text and no digit.
CORRECTION_HINT = (
    "\n\nCORRECTION: your previous reply was unusable. Reply with JSON only, "
    'in the shape {"date_order": "dmy" | "mdy" | "ymd", "rows": [{"line": '
    '"<id>", "kind": "row" | "cont" | "opening" | "closing" | "total", '
    '"roles": "<letters>"}]}. Use only the line ids from the document and the '
    "role letters D, S, A, B and I; no digit may appear anywhere in the reply."
)


class ReplyError(ValueError):
    """A whole-reply failure: a digit, unparseable JSON or the wrong shape."""


# ---------------------------------------------------------------------------
# line ids and the prompt payload
# ---------------------------------------------------------------------------

def line_id(index: int) -> str:
    """The base-26 line id for a zero-based line ``index``: a..z, aa, ab, ...

    A 150-line document reaches ``et`` (index 149).  The document is capped at
    150 lines, so two letters always suffice; beyond ``zz`` raises
    ``ValueError``.
    """
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError("line index must be an integer")
    if index < 0:
        raise ValueError("line index must be non-negative")
    if index < 26:
        return chr(ord("a") + index)
    index -= 26
    if index >= 26 * 26:
        raise ValueError("document has too many lines for base-26 ids")
    return chr(ord("a") + index // 26) + chr(ord("a") + index % 26)


def _line_words(line: dict) -> list[str]:
    return [str(word.get("text", "")) for word in (line.get("words") or [])]


def _line_text(line: dict) -> str:
    words = _line_words(line)
    if words:
        return " ".join(words)
    return str(line.get("text", ""))


def render_document_lines(document_lines) -> str:
    """The rendered ``DOCUMENT LINES:`` payload (measured for the char cap).

    Each line is ``<id>: <line["words"] joined by single spaces>``; the word
    list is the single token list for the prompt, the role-length validator and
    the parser (never a re-tokenised ``line["text"]``).
    """
    rows = [
        f"{line_id(index)}: {' '.join(_line_words(line))}"
        for index, line in enumerate(document_lines or [])
    ]
    return "DOCUMENT LINES:\n" + "\n".join(rows)


# ---------------------------------------------------------------------------
# census (D6): a pure function of the document lines, never of model output
# ---------------------------------------------------------------------------

def _money_word_indices(words: list[str]) -> list[int]:
    return [
        index for index, word in enumerate(words)
        if _MONEY_TOKEN_RE.match(word)
    ]


def _is_footer_line(norm_text: str) -> bool:
    return bool(_PAGE_FOOTER_RE.search(norm_text)
                or _CARD_NUMBER_RE.search(norm_text))


def _is_summary_line(words: list[str], norm_text: str) -> bool:
    """The D6 summary-phrase rule, including the bare-``total`` rule.

    A phrase match excludes the line.  ``total`` alone excludes only when it is
    the line's first word and no other alphabetic word appears before the first
    money token: ``Total 1,234.56`` matches, ``TOTAL FITNESS 05/11/2025 20.00``
    does not.
    """
    if any(phrase in norm_text for phrase in SUMMARY_PHRASES):
        return True
    if words and re.sub(r"[^a-z]", "", words[0].lower()) == "total":
        money = _money_word_indices(words)
        first_money = money[0] if money else len(words)
        alphabetic_before = [
            word for word in words[:first_money] if _ALPHA_RE.search(word)
        ]
        if len(alphabetic_before) <= 1:
            return True
    return False


def census_candidates(document_lines) -> int:
    """Count the document's census candidates (D6, model-independent).

    A candidate is a line with at least one date-shaped token and at least one
    money-shaped token, excluding only footer lines (``page X of Y``,
    ``card number``) and summary phrases (with the bare-``total`` rule).  There
    is **no title-area exclusion**: the first three non-empty lines are only
    ``title_text`` for the account/type and currency inference.  The model's
    validation lines are not excluded either; the census is a pure function of
    the document lines, so model output is never an input.
    """
    count = 0
    for line in document_lines or []:
        words = _line_words(line)
        text = _line_text(line)
        norm = " ".join(text.lower().split())
        if _is_footer_line(norm):
            continue
        if not find_date_shapes(text):
            continue
        if not any(_MONEY_TOKEN_RE.match(word) for word in words):
            continue
        if _is_summary_line(words, norm):
            continue
        count += 1
    return count


# ---------------------------------------------------------------------------
# reply parsing: whole-reply failure vs per-entry MODEL_ROW_INVALID
# ---------------------------------------------------------------------------

_KINDS: tuple[str, ...] = ("row", "cont", "opening", "closing", "total")
_ROLE_LETTERS = frozenset("DSABI")
_VALIDATION_KINDS = ("opening", "closing", "total")


def _validate_row_roles(roles: str, words: list[str]) -> str | None:
    d_indices = [index for index, letter in enumerate(roles) if letter == "D"]
    a_indices = [index for index, letter in enumerate(roles) if letter == "A"]
    b_indices = [index for index, letter in enumerate(roles) if letter == "B"]
    if not d_indices:
        return "row has no date word"
    if d_indices != list(range(d_indices[0], d_indices[-1] + 1)):
        return "row's date words are not one contiguous run"
    if not a_indices:
        return "row has no amount word"
    a_money = [
        index for index in a_indices if _MONEY_TOKEN_RE.match(words[index])
    ]
    if len(a_money) != 1:
        return "amount run does not contain exactly one money-shaped word"
    b_money = [
        index for index in b_indices if _MONEY_TOKEN_RE.match(words[index])
    ]
    if len(b_money) > 1:
        return "balance run contains more than one money-shaped word"
    return None


def _validate_validation_roles(kind: str, roles: str, words: list[str]) -> str | None:
    if any(letter not in ("A", "I") for letter in roles):
        return f"{kind} line has a role other than A or I"
    a_indices = [index for index, letter in enumerate(roles) if letter == "A"]
    if len(a_indices) != 1:
        return f"{kind} line does not have exactly one amount word"
    if not _MONEY_TOKEN_RE.match(words[a_indices[0]]):
        return f"{kind} line's amount word is not money-shaped"
    return None


def _skipped(line: str, code: str, reason: str) -> dict:
    return {"line": line, "code": code, "reason": reason}


def parse_reply(
    reply_text: str, document_lines,
) -> tuple[list[dict], list[dict], str | None]:
    """Parse the model reply into structural selections.

    Returns ``(entries, skipped, date_order)``.  Raises :class:`ReplyError` for
    a whole-reply failure: any digit anywhere in the reply, JSON that cannot be
    parsed, or the wrong top-level shape (``rows`` not a list).  Everything
    else is per entry: a structural problem drops that entry as a skipped line
    ``MODEL_ROW_INVALID`` (the reason names the rule) and the rest is kept.
    A second valid ``opening``/``closing``/``total`` is dropped -- the first
    valid one wins (document-level).  ``entries`` preserves reply order.
    """
    if not isinstance(reply_text, str):
        raise ReplyError("reply is not text")
    if _DIGIT_RE.search(reply_text):
        raise ReplyError("reply contains a digit")
    try:
        data = json.loads(reply_text)
    except (ValueError, TypeError) as error:
        raise ReplyError("reply is not valid JSON") from error
    if not isinstance(data, dict):
        raise ReplyError("reply JSON is not an object")
    rows = data.get("rows")
    if not isinstance(rows, list):
        raise ReplyError("reply JSON has no rows list")
    hint = data.get("date_order")
    if hint not in DATE_ORDERS:
        hint = None

    documents = list(document_lines or [])
    id_to_index = {line_id(index): index for index in range(len(documents))}
    entries: list[dict] = []
    skipped: list[dict] = []
    seen_ids: set[str] = set()
    seen_validation: set[str] = set()
    row_seen = False

    for raw in rows:
        if not isinstance(raw, dict):
            skipped.append(_skipped("?", MODEL_ROW_INVALID,
                                    "entry is not an object"))
            continue
        raw_id = raw.get("line")
        # Never echo arbitrary reply/statement text: only a base-26-shaped id
        # is named in a skipped line; anything else is "?".
        identifier = (
            raw_id if isinstance(raw_id, str) and _LINE_ID_RE.match(raw_id)
            else "?"
        )

        def drop(reason: str) -> None:
            skipped.append(_skipped(identifier, MODEL_ROW_INVALID, reason))

        if identifier == "?":
            drop("entry has no valid line id")
            continue
        if identifier not in id_to_index:
            drop("unknown line id")
            continue
        index = id_to_index[identifier]
        words = _line_words(documents[index])
        kind = raw.get("kind")
        roles = raw.get("roles")
        if not isinstance(kind, str) or kind not in _KINDS:
            drop("kind is not one of row, cont, opening, closing, total")
            continue
        if not isinstance(roles, str):
            drop("roles is not a string")
            continue
        if len(roles) != len(words):
            drop("role string length does not match the line's word count")
            continue
        if any(letter not in _ROLE_LETTERS for letter in roles):
            drop("role letter outside D, S, A, B, I")
            continue
        if identifier in seen_ids:
            drop("duplicate line id")
            continue

        reason: str | None = None
        if kind == "row":
            reason = _validate_row_roles(roles, words)
        elif kind == "cont":
            if any(letter in "DAB" for letter in roles):
                reason = "continuation line has a date, amount or balance role"
            elif "S" not in roles:
                reason = "continuation line has no description word"
            elif not row_seen:
                reason = "continuation line before any row"
        else:
            reason = _validate_validation_roles(kind, roles, words)
            if reason is None and kind in seen_validation:
                reason = f"second {kind} line (the first valid one wins)"
        if reason is not None:
            drop(reason)
            continue

        seen_ids.add(identifier)
        if kind == "row":
            row_seen = True
        elif kind in _VALIDATION_KINDS:
            seen_validation.add(kind)
        entries.append({
            "line": identifier,
            "line_index": index,
            "kind": kind,
            "roles": roles,
        })
    return entries, skipped, hint


# ---------------------------------------------------------------------------
# resolution: app-derived description, dates, amounts, sign rules, oracle
# ---------------------------------------------------------------------------

class _NoRules:
    """Ledger double: no category rules, so import lines build unchanged."""

    def apply_category_rules(self, description):
        return None


def _validation_amount(words: list[str], roles: str) -> Any:
    """The parsed amount of a structurally valid opening/closing/total line.

    An unparseable amount is ignored (``None``; no oracle claimed).
    """
    a_indices = [index for index, letter in enumerate(roles) if letter == "A"]
    if len(a_indices) != 1:
        return None
    amount, _marker = parse_amount_with_marker(words[a_indices[0]])
    return amount


def _row_date_text(words: list[str], roles: str) -> str:
    return " ".join(
        words[index] for index, letter in enumerate(roles) if letter == "D")


def _row_amount_text(words: list[str], roles: str) -> tuple[str, int]:
    """The amount text: the single money-shaped A word plus any CR/DR-shaped
    word immediately before or after it on the row line, whatever its role."""
    a_money = next(
        index for index, letter in enumerate(roles)
        if letter == "A" and _MONEY_TOKEN_RE.match(words[index])
    )
    parts: list[str] = []
    if a_money > 0 and cr_dr_marker(words[a_money - 1]):
        parts.append(words[a_money - 1])
    parts.append(words[a_money])
    if a_money + 1 < len(words) and cr_dr_marker(words[a_money + 1]):
        parts.append(words[a_money + 1])
    return " ".join(parts), a_money


def _row_description_span(words: list[str], roles: str) -> list[str]:
    """Source words strictly between the last D and the first A/B, excluding
    CR/DR marker words; role letters inside the span do not change it."""
    d_indices = [index for index, letter in enumerate(roles) if letter == "D"]
    ab_indices = [
        index for index, letter in enumerate(roles) if letter in ("A", "B")
    ]
    last_d = max(d_indices)
    first_ab = min(ab_indices)
    return [
        words[index]
        for index in range(last_d + 1, first_ab)
        if not cr_dr_marker(words[index])
    ]


def _date_evidence(formats: tuple[str, ...], date_text: str) -> set[str]:
    """The orders under which ``date_text`` parses via its per-order formats."""
    return {
        order for order in DATE_ORDERS
        if parse_date(date_text, formats[order]) is not None
    } if formats else set()


def resolve_selection(
    document_lines,
    parsed,
    *,
    ledger=None,
    statement_type: str = "auto",
    bank: str | None = None,
    model_id: str | None = None,
    manifest_sha256: str | None = None,
    prompt_version: str = PROMPT_VERSION,
    model_timing: dict | None = None,
    model_memory: dict | None = None,
) -> tuple[list[dict], dict]:
    """Resolve the structural selection to app-parsed rows and diagnostics.

    ``parsed`` is the ``(entries, skipped, date_order)`` returned by
    :func:`parse_reply`.  Raises :class:`ModelFailure` for ``MODEL_OUTPUT``
    (conflicting date-order evidence; ambiguous dates without a hint) and
    ``MODEL_UNRESOLVED`` (helper abstention, zero rows).  The returned rows are
    ledger-ready import lines from ``raw_rows_to_import_lines``; the
    description is app-derived and the fingerprint is not touched.
    """
    if isinstance(parsed, dict):
        entries = list(parsed.get("entries", []))
        skipped = list(parsed.get("skipped", []))
        hint = parsed.get("date_order")
    else:
        entries, skipped, hint = parsed
        skipped = list(skipped)
    documents = list(document_lines or [])
    if hint not in DATE_ORDERS:
        hint = None

    # Group continuation lines onto their preceding row; collect validation
    # lines.  parse_reply has already validated the structure.
    row_groups: list[dict] = []
    openings: list[tuple[list[str], str]] = []
    closings: list[tuple[list[str], str]] = []
    totals: list[tuple[list[str], str]] = []
    current: dict | None = None
    for entry in entries:
        kind = entry["kind"]
        index = int(entry["line_index"])
        words = _line_words(documents[index])
        roles = entry["roles"]
        if kind == "row":
            current = {"entry": entry, "words": words, "roles": roles,
                       "conts": []}
            row_groups.append(current)
        elif kind == "cont":
            if current is not None:
                current["conts"].extend(words)
        elif kind == "opening":
            openings.append((words, roles))
        elif kind == "closing":
            closings.append((words, roles))
        elif kind == "total":
            totals.append((words, roles))

    # Opening / closing / total amounts: an unparseable amount is ignored.
    opening_balance = (
        _validation_amount(*openings[0]) if openings else None)
    closing_balance = (
        _validation_amount(*closings[0]) if closings else None)
    declared_total = _validation_amount(*totals[0]) if totals else None

    # Structural row facts (the description span, the amount text, the date).
    row_infos: list[dict] = []
    for group in row_groups:
        entry = group["entry"]
        words = group["words"]
        roles = group["roles"]
        span_words = _row_description_span(words, roles)
        amount_text, _a_money = _row_amount_text(words, roles)
        b_money = [
            words[index] for index, letter in enumerate(roles)
            if letter == "B" and _MONEY_TOKEN_RE.match(words[index])
        ]
        row_infos.append({
            "entry": entry,
            "line": entry["line"],
            "date_text": _row_date_text(words, roles),
            "amount_text": amount_text,
            "balance_token": b_money[0] if len(b_money) == 1 else None,
            "has_b_role": any(letter == "B" for letter in roles),
            "span_words": span_words,
            "conts": group["conts"],
        })

    # --- date order: evidence decides, the hint is advisory (D3) ----------
    evidences: list[str] = []
    any_ambiguous = False
    for info in row_infos:
        per_order = {
            order for order in DATE_ORDERS
            if parse_date(info["date_text"], DATE_ORDER_FORMATS[order])
            is not None
        }
        if len(per_order) == 1:
            evidences.append(next(iter(per_order)))
        elif len(per_order) > 1:
            any_ambiguous = True
    distinct = set(evidences)
    if len(distinct) > 1:
        raise ModelFailure(
            "MODEL_OUTPUT",
            "conflicting date-order evidence across the selected dates")
    if len(distinct) == 1:
        chosen_order = next(iter(distinct))  # a disagreeing hint is ignored
    elif any_ambiguous:
        if hint is None:
            raise ModelFailure(
                "MODEL_OUTPUT",
                "the selected dates are ambiguous and no date_order hint was given")
        chosen_order = hint
    else:
        chosen_order = hint
    formats = (
        (DATE_ORDER_FORMATS[chosen_order] if chosen_order else ())
        + ORDER_FREE_FORMATS
    )

    # --- account type, sign rule, currency (existing deterministic rules) ---
    title_text = " ".join(
        _line_text(documents[index])
        for index in range(min(3, len(documents)))
    )
    detected = {"balance"} if any(
        info["has_b_role"] for info in row_infos) else set()
    amount_texts = [info["amount_text"] for info in row_infos]
    try:
        account_type, resolved_statement_type = infer_account_type(
            statement_type, title_text, detected)
        currency = infer_currency(title_text)
        sign_rule = infer_sign_rule(account_type, detected, amount_texts)
    except UnsupportedStatementError as error:
        raise ModelFailure(
            "MODEL_UNRESOLVED",
            f"the statement rules could not be inferred ({error.code})",
        ) from error

    # --- rows: content rules (skipped lines) -------------------------------
    raw_rows: list[dict] = []
    for info in row_infos:
        line_ref = info["line"]
        if not info["span_words"]:
            skipped.append(_skipped(
                line_ref, UNMATCHED_LINE,
                "no description words between the date and the amount"))
            continue
        parsed_date = parse_date(info["date_text"], formats)
        if parsed_date is None:
            skipped.append(_skipped(
                line_ref, DATE_UNPARSEABLE, "date could not be parsed"))
            continue
        parsed_amount, marker = parse_amount_with_marker(info["amount_text"])
        if parsed_amount is None:
            skipped.append(_skipped(
                line_ref, AMOUNT_UNPARSEABLE, "amount could not be read"))
            continue
        if parsed_amount == 0:
            skipped.append(_skipped(
                line_ref, ZERO_AMOUNT, "amount is zero"))
            continue
        if sign_rule == "credit_card_charges" and (
                parsed_amount < 0 or marker == "CR"):
            skipped.append(_skipped(
                line_ref, UNSUPPORTED_CREDIT_ROW,
                "credit/payment rows on a credit-card statement are not supported"))
            continue
        balance = None
        if info["balance_token"] is not None:
            balance = parse_amount_with_marker(info["balance_token"])[0]
        description = " ".join(info["span_words"] + info["conts"]).strip()
        row = {
            "account_type": account_type,
            "date": parsed_date,
            "description": description,
            "amount": None,
            "balance": balance,
            "balance_check": "unverified",
            "balance_check_detail": None,
            "statement_currency": currency,
        }
        if sign_rule == "credit_card_charges":
            # A positive printed amount is a charge: positive magnitude,
            # posted as an outflow by raw_rows_to_import_lines.
            row["amount"] = abs(parsed_amount)
        else:
            # balance_chain resolves the sign from the delta below; cr_dr uses
            # the printed CR/DR sign already in the parse.
            row["amount"] = parsed_amount
        raw_rows.append(row)

    if not raw_rows:
        raise ModelFailure(
            "MODEL_UNRESOLVED", "no transaction rows were resolved")

    # --- balance chain: the same loop as extract_statement (duplicated) -----
    if sign_rule == "balance_chain" and opening_balance is not None:
        previous = opening_balance
        for row in raw_rows:
            row_balance = row["balance"]
            printed = row["amount"]
            if row_balance is not None and previous is not None:
                delta = row_balance - previous
                if abs(abs(delta) - abs(printed)) <= BALANCE_TOLERANCE:
                    row["amount"] = delta
                    row["balance_check"] = "ok"
                else:
                    row["balance_check"] = "mismatch"
                    row["balance_check_detail"] = (
                        f"statement balance moved by {delta} but the parsed "
                        f"amount was {abs(printed)}")
                    row["amount"] = printed
            else:
                row["balance_check"] = "unverified"
            if row_balance is not None:
                previous = row_balance
    else:
        for row in raw_rows:
            row["balance_check"] = "unverified"

    balance_mismatches = [
        {
            "date": row["date"],
            "description": row["description"],
            "detail": row["balance_check_detail"],
        }
        for row in raw_rows
        if row.get("balance_check") == "mismatch"
    ]

    # --- oracle ------------------------------------------------------------
    if sign_rule == "balance_chain" and opening_balance is not None:
        oracle = "balance_chain"
    elif declared_total is not None:
        oracle = "statement_total"
    else:
        oracle = "none"

    lines = raw_rows_to_import_lines(raw_rows, ledger or _NoRules())

    diagnostics = {
        "producer": "model",
        "bank": bank,
        "statement_type": resolved_statement_type,
        "skipped_lines": skipped,
        "balance_mismatches": balance_mismatches,
        "opening_balance": opening_balance,
        "closing_balance": closing_balance,
        "declared_total": declared_total,
        "rows_on_document": census_candidates(documents),
        "oracle": oracle,
        "model_id": model_id,
        "manifest_sha256": manifest_sha256,
        "prompt_version": prompt_version,
        "model_timing": dict(model_timing) if model_timing is not None else {
            "hash_s": 0.0, "startup_s": 0.0, "chat_s": None,
            "constrained": True},
        "model_memory": dict(model_memory) if model_memory is not None else {
            "peak_total_mb": None, "peak_commit_mb": None,
            "peak_working_set_mb": None, "samples": 0},
    }
    return lines, diagnostics


# ---------------------------------------------------------------------------
# one request per document
# ---------------------------------------------------------------------------

def _timing_of(runtime) -> dict:
    return {
        "hash_s": round(float(getattr(runtime, "hash_s", 0.0) or 0.0), 4),
        "startup_s": round(float(getattr(runtime, "startup_s", 0.0) or 0.0), 4),
        "chat_s": None,
        "constrained": bool(getattr(runtime, "constrained", True)),
    }


def _memory_of(runtime) -> dict:
    return {
        "peak_total_mb": getattr(runtime, "peak_total_mb", None),
        "peak_commit_mb": getattr(runtime, "peak_commit_mb", None),
        "peak_working_set_mb": getattr(runtime, "peak_working_set_mb", None),
        "samples": int(getattr(runtime, "samples", 0) or 0),
    }


def extract_with_model(
    pdf_path,
    ledger,
    runtime,
    bank: str | None = None,
    statement_type: str = "auto",
    cancel=None,
    notify=None,
) -> tuple[list[dict], dict]:
    """Extract one statement with the local model; return ``(rows, diagnostics)``.

    One request per document (retried once only for a whole-reply failure).
    Raises :class:`ModelFailure` for the ``MODEL_*`` codes and for
    ``NO_TEXT_LAYER``; the failure carries ``diagnostics`` (timing/memory/model
    identity) for the harness.  Over-cap documents raise ``MODEL_UNRESOLVED``
    before anything is sent.  ``notify`` receives
    ``"Reading <file> with the local model…"`` before the request.
    """
    begin = getattr(runtime, "begin_document", None)
    if callable(begin):
        begin()
    timing = _timing_of(runtime)
    memory = _memory_of(runtime)
    sent_any = False
    chat_total = 0.0
    model_id = getattr(runtime, "model_id", None)
    manifest_sha256 = getattr(runtime, "manifest_sha256", None)

    def refresh() -> None:
        nonlocal model_id, manifest_sha256
        current_id = getattr(runtime, "model_id", None)
        current_sha = getattr(runtime, "manifest_sha256", None)
        if current_id:
            model_id = current_id
        if current_sha:
            manifest_sha256 = current_sha
        timing["hash_s"] = round(float(getattr(runtime, "hash_s", 0.0) or 0.0), 4)
        timing["startup_s"] = round(
            float(getattr(runtime, "startup_s", 0.0) or 0.0), 4)
        timing["constrained"] = bool(getattr(runtime, "constrained", True))
        timing["chat_s"] = round(chat_total, 4) if sent_any else None

    def attach_failure(error: ModelFailure) -> ModelFailure:
        nonlocal memory
        refresh()
        # The lifetime memory peaks may have grown during the failed request
        # (the breach sample is reported), so snapshot them again.
        memory = _memory_of(runtime)
        error.diagnostics = {
            "producer": "model",
            "model_id": model_id,
            "manifest_sha256": manifest_sha256,
            "prompt_version": PROMPT_VERSION,
            "model_timing": dict(timing),
            "model_memory": dict(memory),
        }
        return error

    def check_cancel() -> None:
        if callable(cancel) and cancel():
            raise ModelFailure(
                "MODEL_CANCELLED", "cancelled before the request")

    def chat(message: str) -> str:
        nonlocal sent_any, chat_total
        check_cancel()
        try:
            return runtime.chat(SYSTEM_PROMPT, message, int(max_output_tokens))
        finally:
            # "Actually sent a request": the real runtime sets request_sent
            # False when the child failed to start; a test double that returned
            # or raised from a request counts as sent.
            if bool(getattr(runtime, "request_sent", True)):
                sent_any = True
                chat_total += float(getattr(runtime, "chat_s", 0.0) or 0.0)

    try:
        document_lines = read_document_lines(pdf_path)
        if not document_lines:
            raise ModelFailure(
                "NO_TEXT_LAYER", "the document has no text layer",
                message=NO_TEXT_LAYER_MESSAGE)
        model_config = getattr(runtime, "config", None)
        max_lines = getattr(model_config, "max_lines", DEFAULT_MAX_LINES)
        max_prompt_chars = getattr(
            model_config, "max_prompt_chars", DEFAULT_MAX_PROMPT_CHARS)
        max_output_tokens = getattr(
            model_config, "max_output_tokens", DEFAULT_MAX_OUTPUT_TOKENS)
        if len(document_lines) > max_lines:
            raise ModelFailure(
                "MODEL_UNRESOLVED",
                f"document has {len(document_lines)} lines, over the "
                f"{max_lines}-line cap")
        user_prompt = render_document_lines(document_lines)
        if len(user_prompt) > max_prompt_chars:
            raise ModelFailure(
                "MODEL_UNRESOLVED",
                f"document prompt is {len(user_prompt)} characters, over the "
                f"{max_prompt_chars}-character cap")
        if notify is not None:
            try:
                notify(f"Reading {Path(pdf_path).name} with the local model…")
            except Exception:
                logger.debug("local model notify callback failed", exc_info=True)

        reply = chat(user_prompt)
        try:
            parsed = parse_reply(reply, document_lines)
        except ReplyError as first_error:
            # Whole-reply retry once with the no-statement-text correction hint.
            retry_prompt = user_prompt + CORRECTION_HINT
            try:
                reply = chat(retry_prompt)
                parsed = parse_reply(reply, document_lines)
            except ReplyError as second_error:
                raise ModelFailure(
                    "MODEL_OUTPUT",
                    f"reply rejected: {second_error}") from second_error

        refresh()
        memory = _memory_of(runtime)
        rows, diagnostics = resolve_selection(
            document_lines, parsed, ledger=ledger,
            statement_type=statement_type, bank=bank,
            model_id=model_id, manifest_sha256=manifest_sha256,
            prompt_version=PROMPT_VERSION,
            model_timing=dict(timing), model_memory=dict(memory))
        return rows, diagnostics
    except ModelFailure as error:
        if error.diagnostics is None:
            attach_failure(error)
        raise


__all__ = [
    "AMOUNT_UNPARSEABLE",
    "CORRECTION_HINT",
    "DATE_UNPARSEABLE",
    "MODEL_CANCELLED",
    "MODEL_CODES",
    "MODEL_MEMORY",
    "MODEL_MESSAGES",
    "MODEL_OUTPUT",
    "MODEL_ROW_INVALID",
    "MODEL_TIMEOUT",
    "MODEL_UNAVAILABLE",
    "MODEL_UNRESOLVED",
    "ModelFailure",
    "PROMPT_VERSION",
    "ReplyError",
    "SKIPPED_CODES",
    "SYSTEM_PROMPT",
    "UNMATCHED_LINE",
    "UNSUPPORTED_CREDIT_ROW",
    "ZERO_AMOUNT",
    "census_candidates",
    "extract_with_model",
    "line_id",
    "parse_reply",
    "render_document_lines",
    "resolve_selection",
]
