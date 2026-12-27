"""statement_templates.py ver 0.1
For CogniFinance ver 0.9.73

Qt-free declarative statement templates (Local AI Slice 2b-1, Component 5 of
``docs/designs/measurement_and_positional_extraction.md``).

A template is a small JSON document describing one statement layout: title
markers, the logical header columns it requires and forbids, synonym tokens per
column, ordered date formats, the amount style, the sign rule, the account
type, the currency and the opening/closing/total line tokens.  Seven read-only
templates ship under ``statement_template_data/shipped/`` and are bundled into
the app (``config.SHIPPED_STATEMENT_TEMPLATES_DIR``); there is no user-editable
tier in this slice.

Loading the shipped directory is fail-safe: a missing directory or an invalid
file is logged and skipped, and the valid templates (possibly none) are
returned.  Only an explicitly passed ``directory`` (tests) raises
``TemplateError`` on an invalid file.

``match_template`` is the declarative half of the automatic chain: it picks the
first template (named-bank templates by id, then generic templates by id) whose
title markers appear in the sample, whose required header columns are detected
and whose forbidden columns are not, and whose date formats parse at least one
date-shaped token in the sample body.  Header words are bound longest-token-
first against the template's columns union the default vocabulary.

The date-shape patterns and the header-column binding live here because both
``match_template`` (the date-format condition; required/forbidden detection)
and the positional engine (the date-column candidate predicate and the column
spans) use exactly the same definitions.
"""

from __future__ import annotations

import json
import logging
import re
import warnings
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

import config

logger = logging.getLogger(__name__)

__all__ = [
    "ACCOUNT_TYPES",
    "DATE_SHAPE_PATTERNS",
    "DEFAULT_COLUMNS",
    "LOGICAL_COLUMNS",
    "SIGN_RULES",
    "STATEMENT_TYPES",
    "Template",
    "TemplateError",
    "find_date_shapes",
    "find_header_line",
    "header_bindings",
    "load_templates",
    "match_template",
    "normalize_header_word",
]

#: Logical-column vocabulary (Component 5): used by validation and matching.
LOGICAL_COLUMNS: tuple[str, ...] = (
    "date", "description", "amount", "balance", "post_date", "category",
    "ignored",
)
STATEMENT_TYPES: tuple[str, ...] = ("bank", "credit_card")
SIGN_RULES: tuple[str, ...] = ("balance_chain", "cr_dr", "credit_card_charges")
ACCOUNT_TYPES: tuple[str, ...] = ("BANK", "CREDIT_CARD")
_AMOUNT_DECIMALS: tuple[str, ...] = (".", ",")
_AMOUNT_THOUSANDS: tuple[str, ...] = (",", ".", " ", "")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")

#: Default header vocabulary (Component 6).  Detection for matching is the
#: template's ``columns`` union this map; the positional engine uses it when no
#: template is given.  ``category`` and ``ignored`` share the category tokens:
#: a template that declares one of them binds the words to its own column
#: (template columns take priority), while the plain default binding targets
#: ``category``; both logical names count as detected for the
#: required/forbidden check.
DEFAULT_COLUMNS: dict[str, tuple[str, ...]] = {
    "date": ("date", "trans date", "transaction date"),
    "post_date": ("post date", "posting date", "posted date"),
    "description": (
        "description", "transaction description", "details", "particulars",
        "memo",
    ),
    "amount": ("amount",),
    "balance": ("balance",),
    "category": ("category", "categories"),
    "ignored": ("category", "categories"),
}

#: Date-shape regexes (Component 6, candidate predicate): a date-shaped token
#: is any substring matching one of these.  Month names are alternated
#: explicitly (no locale dependency).
DATE_SHAPE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\d{1,4}[./-]\d{1,2}(?:[./-]\d{2,4})?"),
    re.compile(
        r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
        r"[a-z]*\s+\d{2,4}",
        re.IGNORECASE,
    ),
    re.compile(
        r"\d{1,2}-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
        r"[a-z]*-\d{4}",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
        r"[a-z]*\s+\d{1,2}(?:\s+\d{4})?",
        re.IGNORECASE,
    ),
)

_HEADER_PUNCT_RE = re.compile(r"[()\[\]{}.,$€£:;\"'`~!?*_/\\|<>+=#@&%^-]+")
_ALLOWED_TEMPLATE_KEYS = frozenset({
    "schema_version", "id", "bank", "statement_type", "title_markers",
    "header", "columns", "date_formats", "amount_style", "sign_rule",
    "account_type", "currency", "opening_balance", "closing_balance", "total",
})
_ALLOWED_HEADER_KEYS = frozenset({"required", "forbidden"})
_ALLOWED_AMOUNT_STYLE_KEYS = frozenset({
    "decimal", "thousands", "parentheses_negative", "currency_symbols",
})


class TemplateError(ValueError):
    """A statement template file is missing, malformed or fails validation."""


@dataclass
class Template:
    """One validated statement-layout template (fields mirror the JSON)."""

    schema_version: int
    id: str
    bank: str | None
    statement_type: str
    title_markers: tuple[str, ...]
    header: dict[str, list[str]]
    columns: dict[str, tuple[str, ...]]
    date_formats: tuple[str, ...]
    amount_style: dict[str, Any]
    sign_rule: str
    account_type: str
    currency: str
    opening_balance: tuple[str, ...]
    closing_balance: tuple[str, ...]
    total: tuple[str, ...]

    @property
    def required_columns(self) -> tuple[str, ...]:
        return tuple(self.header.get("required", ()))

    @property
    def forbidden_columns(self) -> tuple[str, ...]:
        return tuple(self.header.get("forbidden", ()))


# ---------------------------------------------------------------------------
# date-shape and header-word primitives (shared with positional_extract)
# ---------------------------------------------------------------------------

def find_date_shapes(text: str) -> list[str]:
    """Date-shaped substrings in ``text``, ordered by position.

    Matches from every pattern are merged and scanned left to right: the
    leftmost match wins (the longer one at the same start), then scanning
    resumes after it.  So ``05 Nov 2025`` is one date token (not ``Nov 20``)
    and ``Nov 05 Nov 06`` yields two tokens (not a cross-boundary
    ``05 Nov 06``); a date cell with two dates reports the first one first.
    """
    if not text:
        return []
    candidates: list[tuple[int, int, int, str]] = []
    for pattern_index, pattern in enumerate(DATE_SHAPE_PATTERNS):
        for match in pattern.finditer(text):
            start = match.start()
            length = match.end() - start
            candidates.append((start, -length, pattern_index, match.group(0)))
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    picked: list[str] = []
    cursor = 0
    for start, negative_length, _pattern_index, value in candidates:
        if start < cursor:
            continue
        picked.append(value)
        cursor = start - negative_length
    return picked


def normalize_header_word(word: Any) -> str:
    """Lower-case a header word and strip currency/punctuation markers."""
    text = str(word).strip().lower()
    text = text.replace("$", "").replace("€", "").replace("£", "")
    text = _HEADER_PUNCT_RE.sub("", text)
    return text.strip()


def _token_words(token: Any) -> tuple[str, ...]:
    return tuple(
        part for part in (normalize_header_word(word) for word in str(token).split())
        if part
    )


def _merged_columns(
    columns: dict[str, Iterable[str]] | None,
) -> tuple[dict[str, list[str]], list[str]]:
    """Merge template columns with the default vocabulary; return order too.

    Template columns keep their declared order and come first in the priority
    list (so a template's own binding wins a same-length token tie such as
    ``category`` vs ``ignored``); default-only logical columns follow in the
    default vocabulary order.
    """
    merged: dict[str, list[str]] = {}
    order: list[str] = []
    for logical, tokens in (columns or {}).items():
        if logical not in merged:
            merged[logical] = []
            order.append(logical)
        for token in tokens:
            if token not in merged[logical]:
                merged[logical].append(token)
    for logical, tokens in DEFAULT_COLUMNS.items():
        if logical not in merged:
            merged[logical] = []
            order.append(logical)
        for token in tokens:
            if token not in merged[logical]:
                merged[logical].append(token)
    return merged, order


def header_bindings(
    raw_words: Sequence[str],
    columns: dict[str, Iterable[str]] | None = None,
) -> tuple[dict[str, list[tuple[int, int]]], set[str]]:
    """Bind one header line's words to logical columns, longest token first.

    ``raw_words`` are the header line's words (as tokenised by ``split``).
    Returns ``(bindings, detected)``:

    * ``bindings`` maps each bound logical column to the ``(start, end)`` word
      index spans it owns -- each word is bound at most once, and a multi-word
      token consumes all its words, so ``post date`` binds to ``post_date`` and
      the generic ``date`` never sees those words;
    * ``detected`` is every logical column that matched: the bound columns plus
      any column whose token matched a bound phrase (so a template that
      forbids ``category`` still detects a ``Category`` header bound to
      ``ignored`` through its own columns).

    ``columns`` is the template's ``columns`` map or ``None`` for the default
    vocabulary; detection is always the union with the default vocabulary.
    """
    merged, order = _merged_columns(columns)
    normalized = [normalize_header_word(word) for word in raw_words]
    candidates: list[tuple[tuple[str, ...], str]] = []
    for logical in order:
        for token in merged.get(logical, ()):
            words = _token_words(token)
            if not words:
                continue
            candidates.append((words, logical))
    # Longest token first; the stable sort keeps the logical priority order
    # for same-length tokens.
    candidates.sort(key=lambda item: -len(item[0]))

    used = [False] * len(normalized)
    bindings: dict[str, list[tuple[int, int]]] = {}
    matched_tokens: set[tuple[str, ...]] = set()
    for words, logical in candidates:
        width = len(words)
        if width == 0 or width > len(normalized):
            continue
        for start in range(0, len(normalized) - width + 1):
            if any(used[start:start + width]):
                continue
            if tuple(normalized[start:start + width]) != words:
                continue
            for index in range(start, start + width):
                used[index] = True
            bindings.setdefault(logical, []).append((start, start + width))
            matched_tokens.add(words)

    detected: set[str] = set(bindings)
    for logical, tokens in merged.items():
        if logical in detected:
            continue
        for token in tokens:
            if _token_words(token) in matched_tokens:
                detected.add(logical)
                break
    return bindings, detected


def find_header_line(
    lines: Sequence[str],
    columns: dict[str, Iterable[str]] | None = None,
) -> tuple[int | None, dict[str, list[tuple[int, int]]], set[str]]:
    """Locate the header line among the first 15 non-empty lines.

    Returns ``(line_index, bindings, detected)``.  A line is a header line when
    its words bind at least two logical columns; ``(None, {}, set())`` when no
    line in the window does.
    """
    seen = 0
    for index, line in enumerate(lines):
        text = str(line).strip()
        if not text:
            continue
        seen += 1
        if seen > 15:
            break
        words = text.split()
        bindings, detected = header_bindings(words, columns)
        if len(detected) >= 2:
            return index, bindings, detected
    return None, {}, set()


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------

def _fail(source: str, message: str) -> None:
    raise TemplateError(f"{source}: {message}")


def _valid_date_format(value: Any) -> bool:
    """True when ``value`` is a strptime format that round-trips a date."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        probe = datetime(2025, 11, 5)
        text = probe.strftime(value)
        with warnings.catch_warnings():
            # Year-less formats ("%b %d") are legitimate layout formats; the
            # year is supplied later by normalize_statement_date.
            warnings.simplefilter("ignore", DeprecationWarning)
            datetime.strptime(text, value)
        return True
    except (ValueError, TypeError, OverflowError):
        return False


def _string_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and all(isinstance(item, str) and item.strip() for item in value)
    )


def _validate_template(data: Any, source: str) -> Template:
    if not isinstance(data, dict):
        _fail(source, "template must be a JSON object")
    unknown = sorted(set(data) - _ALLOWED_TEMPLATE_KEYS)
    if unknown:
        _fail(source, f"unknown key(s): {', '.join(unknown)}")
    missing = sorted(_ALLOWED_TEMPLATE_KEYS - set(data))
    if missing:
        _fail(source, f"missing key(s): {', '.join(missing)}")

    schema_version = data["schema_version"]
    if isinstance(schema_version, bool) or schema_version != 1:
        _fail(source, "schema_version must be 1")

    template_id = data["id"]
    if not isinstance(template_id, str) or not template_id.strip():
        _fail(source, "id must be a non-empty string")

    bank = data["bank"]
    if bank is not None and (not isinstance(bank, str) or not bank.strip()):
        _fail(source, "bank must be null or a non-empty string")

    statement_type = data["statement_type"]
    if statement_type not in STATEMENT_TYPES:
        _fail(
            source,
            f"statement_type must be one of {', '.join(STATEMENT_TYPES)}")

    title_markers = data["title_markers"]
    if not _string_list(title_markers) or not title_markers:
        _fail(source, "title_markers must be a non-empty list of phrases")

    # --- header -----------------------------------------------------------
    header = data["header"]
    if not isinstance(header, dict):
        _fail(source, "header must be an object")
    unknown_header = sorted(set(header) - _ALLOWED_HEADER_KEYS)
    if unknown_header:
        _fail(source, f"header has unknown key(s): {', '.join(unknown_header)}")
    for key in ("required", "forbidden"):
        if key not in header:
            _fail(source, f"header.{key} is required")
    required = header["required"]
    forbidden = header["forbidden"]
    if not _string_list(required) or not required:
        _fail(source, "header.required must be a non-empty list of columns")
    if not _string_list(forbidden):
        _fail(source, "header.forbidden must be a list of columns")
    for name in required:
        if name not in LOGICAL_COLUMNS:
            _fail(source, f"header.required contains unknown column: {name}")
    for name in forbidden:
        if name not in LOGICAL_COLUMNS:
            _fail(source, f"header.forbidden contains unknown column: {name}")
    overlap = sorted(set(required) & set(forbidden))
    if overlap:
        _fail(
            source,
            "header.required and header.forbidden must be disjoint "
            f"(overlap: {', '.join(overlap)})")
    if len(set(required)) != len(required):
        _fail(source, "header.required contains duplicates")
    if len(set(forbidden)) != len(forbidden):
        _fail(source, "header.forbidden contains duplicates")

    # --- columns ----------------------------------------------------------
    raw_columns = data["columns"]
    if not isinstance(raw_columns, dict) or not raw_columns:
        _fail(source, "columns must be a non-empty object")
    columns: dict[str, tuple[str, ...]] = {}
    for logical, tokens in raw_columns.items():
        if logical not in LOGICAL_COLUMNS:
            _fail(source, f"columns contains unknown logical column: {logical}")
        if not _string_list(tokens) or not tokens:
            _fail(
                source,
                f"columns.{logical} must be a non-empty list of header tokens")
        columns[logical] = tuple(tokens)
    for name in required:
        if name not in columns:
            _fail(
                source,
                f"header.required column '{name}' must also be a key of columns")

    # --- date formats -----------------------------------------------------
    date_formats = data["date_formats"]
    if not _string_list(date_formats) or not date_formats:
        _fail(source, "date_formats must be a non-empty list of strptime formats")
    for fmt in date_formats:
        if not _valid_date_format(fmt):
            _fail(source, f"date_formats contains an invalid strptime format: {fmt!r}")

    # --- amount style -----------------------------------------------------
    amount_style = data["amount_style"]
    if not isinstance(amount_style, dict):
        _fail(source, "amount_style must be an object")
    unknown_style = sorted(set(amount_style) - _ALLOWED_AMOUNT_STYLE_KEYS)
    if unknown_style:
        _fail(
            source,
            f"amount_style has unknown key(s): {', '.join(unknown_style)}")
    missing_style = sorted(_ALLOWED_AMOUNT_STYLE_KEYS - set(amount_style))
    if missing_style:
        _fail(source, f"amount_style is missing key(s): {', '.join(missing_style)}")
    decimal = amount_style["decimal"]
    thousands = amount_style["thousands"]
    if decimal not in _AMOUNT_DECIMALS:
        _fail(source, f"amount_style.decimal must be '.' or ',', got {decimal!r}")
    if thousands not in _AMOUNT_THOUSANDS:
        _fail(
            source,
            "amount_style.thousands must be one of ',', '.', ' ' or '', "
            f"got {thousands!r}")
    if thousands == decimal:
        _fail(source, "amount_style.thousands must differ from amount_style.decimal")
    parentheses_negative = amount_style["parentheses_negative"]
    if not isinstance(parentheses_negative, bool):
        _fail(source, "amount_style.parentheses_negative must be a boolean")
    currency_symbols = amount_style["currency_symbols"]
    if not _string_list(currency_symbols):
        _fail(source, "amount_style.currency_symbols must be a list of symbols")

    # --- rule/type/currency ----------------------------------------------
    sign_rule = data["sign_rule"]
    if sign_rule not in SIGN_RULES:
        _fail(source, f"sign_rule must be one of {', '.join(SIGN_RULES)}")
    account_type = data["account_type"]
    if account_type not in ACCOUNT_TYPES:
        _fail(source, f"account_type must be one of {', '.join(ACCOUNT_TYPES)}")
    currency = data["currency"]
    if not isinstance(currency, str) or not _CURRENCY_RE.match(currency):
        _fail(source, "currency must be a three-letter upper-case code")

    # --- balance/total tokens --------------------------------------------
    opening_balance = data["opening_balance"]
    closing_balance = data["closing_balance"]
    total = data["total"]
    for name, value in (
        ("opening_balance", opening_balance),
        ("closing_balance", closing_balance),
        ("total", total),
    ):
        if not _string_list(value):
            _fail(source, f"{name} must be a list of phrases")
    if total and sign_rule == "balance_chain":
        _fail(
            source,
            "total may only be declared with a sign rule that can compare "
            "sums (cr_dr or credit_card_charges); balance_chain uses the "
            "balance trail")

    return Template(
        schema_version=1,
        id=template_id.strip(),
        bank=None if bank is None else bank.strip(),
        statement_type=statement_type,
        title_markers=tuple(marker.strip() for marker in title_markers),
        header={
            "required": [name for name in required],
            "forbidden": [name for name in forbidden],
        },
        columns=columns,
        date_formats=tuple(date_formats),
        amount_style=dict(amount_style),
        sign_rule=sign_rule,
        account_type=account_type,
        currency=currency,
        opening_balance=tuple(opening_balance),
        closing_balance=tuple(closing_balance),
        total=tuple(total),
    )


def _sort_key(template: Template) -> tuple[int, str]:
    """Named-bank templates before generic ones, then by id."""
    return (1 if template.bank is None else 0, template.id)


# ---------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------

def _load_file(path: Path, strict: bool) -> Template | None:
    source = path.name
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        return _validate_template(data, source)
    except (OSError, ValueError) as error:
        if strict:
            if isinstance(error, TemplateError):
                raise
            raise TemplateError(f"{source}: {error}") from error
        logger.warning("Skipping invalid statement template %s: %s", source, error)
        return None


def load_templates(directory=None) -> list[Template]:
    """Load and validate the templates in ``directory`` (sorted).

    ``directory=None`` resolves :data:`config.SHIPPED_STATEMENT_TEMPLATES_DIR`
    and is fail-safe: a missing directory logs a warning and returns ``[]``; an
    invalid file is logged and skipped, and the valid templates are returned;
    nothing on this path raises.  An explicitly passed directory is strict:
    an invalid file (or a missing directory) raises :class:`TemplateError`.
    """
    if directory is None:
        root = Path(config.SHIPPED_STATEMENT_TEMPLATES_DIR)
        if not root.is_dir():
            logger.warning(
                "Statement template directory not found: %s; continuing with "
                "no templates.", root)
            return []
        templates: list[Template] = []
        for path in sorted(root.glob("*.json")):
            template = _load_file(path, strict=False)
            if template is not None:
                templates.append(template)
        return sorted(templates, key=_sort_key)

    root = Path(directory)
    if not root.is_dir():
        raise TemplateError(f"Statement template directory not found: {root}")
    templates = []
    for path in sorted(root.glob("*.json")):
        template = _load_file(path, strict=True)
        if template is not None:
            templates.append(template)
    return sorted(templates, key=_sort_key)


# ---------------------------------------------------------------------------
# matching
# ---------------------------------------------------------------------------

def _normalize_text(text: str) -> str:
    return " ".join(str(text).lower().split())


def _date_token_parses(token_text: str, date_formats: Iterable[str]) -> bool:
    for fmt in date_formats:
        try:
            with warnings.catch_warnings():
                # A year-less token like "Nov 05" under "%b %d" is expected;
                # the year is resolved later by normalize_statement_date.
                warnings.simplefilter("ignore", DeprecationWarning)
                datetime.strptime(token_text, fmt)
            return True
        except (ValueError, TypeError):
            continue
    return False


def _template_matches(template: Template, lines: Sequence[str]) -> bool:
    """True when ``template`` matches the sample lines (bank filter aside)."""
    sample_norm = _normalize_text("\n".join(lines))
    if not sample_norm:
        return False
    # (a) at least one title marker appears in the sample (case-insensitive).
    if not any(
        _normalize_text(marker) in sample_norm
        for marker in template.title_markers
        if marker.strip()
    ):
        return False
    # (b) header required/forbidden: detection is template columns union the
    # default vocabulary.
    header_index, _bindings, detected = find_header_line(
        lines, template.columns)
    if header_index is None:
        return False
    if any(name not in detected for name in template.required_columns):
        return False
    if any(name in detected for name in template.forbidden_columns):
        return False
    # (c) at least one date-shaped token in the sample body parses under one
    # of the template's date formats.
    for line in lines[header_index + 1:]:
        for token_text in find_date_shapes(str(line)):
            if _date_token_parses(token_text, template.date_formats):
                return True
    return False


def match_template(
    text_sample: str | None,
    bank: str | None = None,
    statement_type: str | None = None,
) -> Template | None:
    """The first shipped template matching ``text_sample``, or ``None``.

    The sample must contain a header line.  A template matches when (a) one of
    its title markers appears in the sample (case-insensitive), (b) every
    ``header.required`` column is detected and no ``header.forbidden`` column
    is detected (detection = template columns union the default vocabulary),
    and (c) at least one date-shaped token in the sample body parses under one
    of its ``date_formats``.

    Bank filter: when ``bank`` is a bank name, named templates of other banks
    are skipped and generic templates stay eligible; when ``bank`` is ``None``
    (Auto Detect), no bank filter applies and named templates compete on their
    title markers/header/date formats (sorted named-bank by id, then generic
    by id).  When ``statement_type`` is not ``"auto"`` (and not empty/None),
    the template's ``statement_type`` must match.  First match in sorted order
    wins.
    """
    if not text_sample or not str(text_sample).strip():
        return None
    lines = [line.strip() for line in str(text_sample).splitlines() if line.strip()]
    if not lines:
        return None

    bank_filter = None
    if isinstance(bank, str) and bank.strip():
        bank_filter = bank.strip().lower()
    type_filter = None
    if isinstance(statement_type, str) and statement_type.strip():
        normalized_type = statement_type.strip().lower()
        if normalized_type != "auto":
            type_filter = normalized_type

    for template in load_templates():
        if bank_filter is not None:
            if template.bank is not None and template.bank.lower() != bank_filter:
                continue
        if type_filter is not None and template.statement_type != type_filter:
            continue
        if _template_matches(template, lines):
            return template
    return None
