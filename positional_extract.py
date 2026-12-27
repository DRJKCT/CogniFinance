"""positional_extract.py ver 0.1
For CogniFinance ver 0.9.73

Qt-free positional statement extraction and the three generic row sources
(Local AI Slice 2b-1, Component 6 of
``docs/designs/measurement_and_positional_extraction.md``).

The engine reads pdfplumber word coordinates: words are clustered into lines
(anchored on the first word's top, 2.0 pt tolerance), boilerplate (title area,
header lines, page footers, card-number lines, opening/closing/total lines) is
removed, and header words are bound longest-token-first to logical columns
whose x-ranges give the column spans (boundaries at the midpoints).  A
non-boilerplate line whose date-column cell holds a date-shaped token starts a
row; a line with no date-shaped token and description-column words is a
wrapped description and appends to the pending row (the pending row survives
boilerplate, so a continuation can cross a page break).  Three sign rules
exist and no others: ``balance_chain`` (sign from the running-balance delta),
``cr_dr`` (CR positive, DR negative) and ``credit_card_charges`` (a positive
printed amount is a charge; a credit/payment row is an
``UNSUPPORTED_CREDIT_ROW`` skipped line, never posted).  A template supplies
the account type, sign rule, currency, columns, date formats and amount style;
with no template they are inferred from the header/title and the amount cells,
and the engine abstains (``LAYOUT_UNRESOLVED``) when it cannot tell.

``rows_on_document`` is the independent candidate count: after boilerplate
removal, a line is a candidate when its date-column cell matches a date-shape
regex or the line carries at least two money-shaped tokens.  A candidate that
fails to parse is still counted, so the worksheet shows a shortfall.

Row sources:
  * :class:`PositionalRowSource` -- the engine with no template;
  * :class:`TemplateRowSource` -- require a matching shipped template
    (empty sample -> ``NO_TEXT_LAYER``; no match -> ``LAYOUT_UNRESOLVED``);
  * :class:`AutoRowSource` -- deterministic parser first (accepted only when
    it is complete: >= 1 row, no skipped lines, no shortfall/over-count), then
    a matching template, then the positional engine, else the canonical
    ``"Unrecognised statement layout. The PDF was not imported."`` abstention.

No Qt, no model, no OCR, no ledger writes, no network; rows become ledger-ready
lines through :func:`parser_integration.raw_rows_to_import_lines`.
"""

from __future__ import annotations

import logging
import re
import warnings
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Sequence

import pdfplumber

from parser_integration import UnsupportedStatementError, raw_rows_to_import_lines
from row_source import DeterministicRowSource
from statement_templates import (
    Template,
    find_date_shapes,
    find_header_line,
    header_bindings,
    match_template,
)

logger = logging.getLogger(__name__)

__all__ = [
    "AutoRowSource",
    "BALANCE_TOLERANCE",
    "DEFAULT_AMOUNT_STYLE",
    "DEFAULT_DATE_FORMATS",
    "LAYOUT_INTERNAL_MESSAGE",
    "LAYOUT_UNRESOLVED_MESSAGE",
    "LINE_TOLERANCE",
    "NO_TEXT_LAYER_MESSAGE",
    "NO_TEMPLATE_INTERNAL_MESSAGE",
    "PositionalRowSource",
    "TemplateRowSource",
    "cluster_lines",
    "cr_dr_marker",
    "extract_statement",
    "infer_account_type",
    "infer_currency",
    "infer_sign_rule",
    "money_tokens_in_line",
    "parse_amount",
    "parse_amount_with_marker",
    "parse_date",
    "read_document_lines",
    "read_text_sample",
]

# ---------------------------------------------------------------------------
# canonical copy (Component 13)
# ---------------------------------------------------------------------------

#: User-visible: an unresolved layout (also the ``AutoRowSource`` abstention).
LAYOUT_UNRESOLVED_MESSAGE = "Unrecognised statement layout. The PDF was not imported."
#: User-visible: no text layer (also the producer's raise for an empty sample).
NO_TEXT_LAYER_MESSAGE = (
    "This PDF has no readable text; it may be a scanned image. "
    "Nothing was imported."
)
#: Internal only (never shown to the user): mapped by ``AutoRowSource``.
LAYOUT_INTERNAL_MESSAGE = "Layout could not be resolved"
#: Internal only (never shown to the user): template producer, no match.
NO_TEMPLATE_INTERNAL_MESSAGE = "No template matched this statement"

# ---------------------------------------------------------------------------
# constants (Component 6)
# ---------------------------------------------------------------------------

#: A word joins the current line while ``abs(word.top - anchor) <= 2.0``.
LINE_TOLERANCE = 2.0
#: ``|delta| == |amount|`` within one cent is a balanced row.
BALANCE_TOLERANCE = Decimal("0.01")

#: Default date formats, tried in order; a year-less format emits the raw text.
DEFAULT_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d", "%d %b %Y", "%b %d %Y", "%d %b %y", "%d-%b-%Y",
    "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y", "%b %d",
)

#: Default amount style when no template is given (auto separators).
DEFAULT_AMOUNT_STYLE: dict[str, Any] = {
    "decimal": ".",
    "thousands": ",",
    "parentheses_negative": True,
    "currency_symbols": ["$"],
}

#: Default opening/closing/total line tokens (union with the template's).
DEFAULT_OPENING_TOKENS: tuple[str, ...] = ("opening balance",)
DEFAULT_CLOSING_TOKENS: tuple[str, ...] = ("closing balance",)
DEFAULT_TOTAL_TOKENS: tuple[str, ...] = (
    "total purchases", "total charges", "total amount", "total",
)
#: Currency symbols stripped from amounts / scanned for the currency marker.
DEFAULT_CURRENCY_SYMBOLS: tuple[str, ...] = ("US$", "C$", "$", "€", "£")

#: A money-shaped token (candidate predicate): optional sign/parens, optional
#: currency symbol, digits with a decimal part, optional closing paren, and an
#: optional CR/DR suffix.  (Design regex, with the CR/DR suffix alternative.)
_MONEY_TOKEN_RE = re.compile(
    r"^[-+(]?\s*(?:US\$|C\$|[$€£])?\s*\d[\d.,]*[.,]\d{2}\s*\)?"
    r"(?:\s*(?:CR|DR))?$",
    re.IGNORECASE,
)
_PAGE_FOOTER_RE = re.compile(r"\bpage\s+\d+\s+of\s+\d+\b", re.IGNORECASE)
_CARD_NUMBER_RE = re.compile(r"\bcard\s+number\b", re.IGNORECASE)
_CR_DR_SUFFIX_RE = re.compile(r"(?:CR|DR)\s*$", re.IGNORECASE)
_CR_DR_PREFIX_RE = re.compile(r"^(?:CR|DR)\b", re.IGNORECASE)


def _normalize_text(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


# ---------------------------------------------------------------------------
# text sample and line clustering
# ---------------------------------------------------------------------------

def _page_words(page) -> list[dict]:
    try:
        words = page.extract_words(use_text_flow=False)
    except TypeError:  # pragma: no cover - defensive for fake pages
        words = page.extract_words()
    return [
        word for word in (words or [])
        if isinstance(word, dict) and str(word.get("text", "")).strip()
    ]


def cluster_lines(words: Sequence[dict], tolerance: float = LINE_TOLERANCE) -> list[dict]:
    """Cluster one page's words into reading-order lines.

    Words are sorted by ``(top, x0)``; a line starts with the first unused
    word as its anchor, and a word joins the current line while
    ``abs(word.top - anchor) <= tolerance``; otherwise it starts a new line.
    Each returned line is ``{"anchor": top, "words": [...], "text": "..."}``
    with its words sorted by ``x0`` and joined with single spaces.
    """
    cleaned = [
        word for word in (words or [])
        if isinstance(word, dict) and str(word.get("text", "")).strip()
    ]
    cleaned.sort(key=lambda word: (float(word["top"]), float(word["x0"])))
    lines: list[dict] = []
    for word in cleaned:
        top = float(word["top"])
        if lines and abs(top - lines[-1]["anchor"]) <= tolerance:
            lines[-1]["words"].append(word)
        else:
            lines.append({"anchor": top, "words": [word]})
    for line in lines:
        line["words"].sort(key=lambda word: float(word["x0"]))
        line["text"] = " ".join(str(word["text"]) for word in line["words"])
    return lines


def _read_pages(pdf_path) -> list[dict]:
    """Open the PDF once and return per-page ``{"lines", "bbox"}`` records."""
    pages: list[dict] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_index, page in enumerate(pdf.pages):
            words = _page_words(page)
            lines = cluster_lines(words)
            for line in lines:
                line["page"] = page_index
            bbox = getattr(page, "bbox", None)
            if not bbox:
                bbox = (0.0, 0.0, float(getattr(page, "width", 0.0) or 0.0),
                        float(getattr(page, "height", 0.0) or 0.0))
            pages.append({
                "lines": lines,
                "bbox": tuple(float(value) for value in bbox),
            })
    return pages


def read_text_sample(pdf_path) -> str:
    """The statement's text sample: all pages' clustered lines joined by ``\\n``.

    ``extract_words(use_text_flow=False)`` per page, clustered with
    :func:`cluster_lines`; a line's words are joined with single spaces.  The
    sample is empty exactly when no page has any word -- the ``NO_TEXT_LAYER``
    condition.  One function, used by ``match_template``,
    :class:`TemplateRowSource`, :class:`AutoRowSource` and the engine.
    """
    pages = _read_pages(pdf_path)
    return "\n".join(
        line["text"] for page in pages for line in page["lines"]
    )


def read_document_lines(pdf_path) -> list[dict]:
    """The document's clustered lines in reading order, as plain line dicts.

    Local AI Slice 3a public wrapper over :func:`_read_pages`: flattened
    ``[{"page": int, "text": str, "words": [...]}]`` in reading order (page
    order, then clustered line order).  ``words`` is the exact list
    :func:`cluster_lines` produced -- **passed through unchanged** (never
    re-tokenised), so ``len(line["words"])`` is the single word list for the
    model prompt, the role-length validator and the parser.  A text-less PDF
    returns ``[]`` (no error); an empty list is the ``NO_TEXT_LAYER``
    condition.
    """
    pages = _read_pages(pdf_path)
    return [
        {"page": line["page"], "text": line["text"], "words": line["words"]}
        for page in pages for line in page["lines"]
    ]


# ---------------------------------------------------------------------------
# date and amount parsing
# ---------------------------------------------------------------------------

def parse_date(text: Any, formats: Sequence[str] | None = None) -> str | None:
    """Parse a date-shaped token under the ordered ``formats``.

    Tries each format with ``datetime.strptime``.  A date that carries a year
    is returned as ISO ``YYYY-MM-DD``; a year-less format (``%b %d``) emits
    the raw matched text (e.g. ``"Nov 05"``) so ``normalize_statement_date``
    assigns the year exactly as it does for the CIBC parser.  Returns ``None``
    when no format parses the token.
    """
    if not isinstance(text, str):
        return None
    value = text.strip()
    if not value:
        return None
    for fmt in (formats if formats is not None else DEFAULT_DATE_FORMATS):
        try:
            with warnings.catch_warnings():
                # Year-less formats are legitimate layout formats here; the
                # year is resolved later by normalize_statement_date.
                warnings.simplefilter("ignore", DeprecationWarning)
                parsed = datetime.strptime(value, fmt)
        except (ValueError, TypeError):
            continue
        if "%Y" in fmt or "%y" in fmt:
            return parsed.strftime("%Y-%m-%d")
        return value
    return None


def _strip_currency(text: str, style: dict | None) -> str:
    symbols = list(DEFAULT_CURRENCY_SYMBOLS)
    if style:
        for symbol in style.get("currency_symbols", ()) or ():
            if isinstance(symbol, str) and symbol and symbol not in symbols:
                symbols.append(symbol)
    # Longest markers first, so "US$"/"C$" are removed before the bare "$".
    symbols.sort(key=len, reverse=True)
    result = str(text).strip()
    for symbol in symbols:
        result = result.replace(symbol, "")
    return result.strip()


def _amount_separators(raw: str, style: dict | None) -> tuple[str | None, str | None]:
    """Return ``(decimal_sep, thousands_sep)`` for ``raw`` (digits only)."""
    if style:
        decimal_sep = style.get("decimal", ".")
        thousands_sep = style.get("thousands", ",")
        return decimal_sep, thousands_sep
    dot = raw.rfind(".")
    comma = raw.rfind(",")
    last = max(dot, comma)
    if last == -1:
        return None, None
    sep = raw[last]
    other = "," if sep == "." else "."
    digits_after = len(raw) - last - 1
    if other in raw:
        # Both separators present: the rightmost one is the decimal.
        return sep, other
    count = raw.count(sep)
    if count == 1:
        if digits_after == 3:
            return None, sep  # a lone thousands separator: "1,000"
        return sep, None  # a lone decimal separator: "20.00", "20,00"
    if digits_after in (1, 2):
        return sep, sep  # "1,234,56": the last one is the decimal
    return None, sep  # "1.000.000": all thousands


def _parse_amount_with_marker(
    text: Any, style: dict | None = None,
) -> tuple[Decimal | None, str | None]:
    """Parse one amount cell; return ``(signed Decimal, CR/DR marker)``.

    The value is quantized to two places.  Parentheses and a leading ``-``
    make it negative; a trailing/leading ``DR`` makes it negative, ``CR``
    positive (the marker is also returned so the sign rules can tell a credit
    row from a charge).  Separators follow ``style`` when given, else the
    rightmost-separator auto rule.
    """
    if not isinstance(text, str):
        return None, None
    raw = _strip_currency(text, style)
    if not raw:
        return None, None

    marker: str | None = None
    suffix = _CR_DR_SUFFIX_RE.search(raw)
    if suffix:
        marker = "CR" if suffix.group(0).strip().upper().startswith("CR") else "DR"
        raw = raw[:suffix.start()].strip()
    prefix = _CR_DR_PREFIX_RE.match(raw)
    if prefix and marker is None:
        marker = "CR" if prefix.group(0).strip().upper().startswith("CR") else "DR"
        raw = raw[prefix.end():].strip()
    if not raw:
        return None, None

    negative = False
    if raw.startswith("(") and raw.endswith(")"):
        negative = True
        raw = raw[1:-1].strip()
    if raw.startswith("-"):
        negative = True
        raw = raw[1:].strip()
    elif raw.startswith("+"):
        raw = raw[1:].strip()
    raw = raw.replace(" ", "")
    if not raw or not re.fullmatch(r"\d[\d.,]*", raw):
        return None, None

    decimal_sep, thousands_sep = _amount_separators(raw, style)
    if decimal_sep is None and thousands_sep is None:
        cleaned = raw
    elif thousands_sep and decimal_sep and thousands_sep == decimal_sep:
        last = raw.rfind(decimal_sep)
        cleaned = raw[:last].replace(decimal_sep, "") + "." + raw[last + 1:]
    else:
        cleaned = raw.replace(thousands_sep, "") if thousands_sep else raw
        if decimal_sep:
            cleaned = cleaned.replace(decimal_sep, ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return None, None
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None, None
    if not amount.is_finite():
        return None, None
    try:
        amount = amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return None, None
    if negative:
        amount = -amount
    elif marker == "DR":
        amount = -abs(amount)
    elif marker == "CR":
        amount = abs(amount)
    return amount, marker


def parse_amount(text: Any, style: dict | None = None) -> Decimal | None:
    """Parse one printed amount to a 2-decimal ``Decimal``, or ``None``.

    ``style`` is a template ``amount_style`` (``decimal``/``thousands``/
    ``parentheses_negative``/``currency_symbols``); ``None`` uses the auto
    separator rule (the rightmost separator is the decimal; a lone separator
    followed by three digits is a thousands separator).  Currency symbols and
    spaces are stripped; parentheses and a leading minus make the value
    negative; a trailing/leading ``DR`` is negative and ``CR`` positive.
    """
    return _parse_amount_with_marker(text, style)[0]


def parse_amount_with_marker(
    text: Any, style: dict | None = None,
) -> tuple[Decimal | None, str | None]:
    """Public wrapper over :func:`_parse_amount_with_marker`.

    Returns ``(signed Decimal | None, CR/DR marker | None)``: the engine's
    amount parse with the marker that produced the sign.  Local AI Slice 3a
    exposes it so the model extractor parses amounts and balances with the
    existing money code without importing a private name.
    """
    return _parse_amount_with_marker(text, style)


def _money_tokens(line: dict) -> list[str]:
    """Words of a line that are money-shaped (candidate/total amount scan)."""
    return [
        str(word["text"]) for word in line["words"]
        if _MONEY_TOKEN_RE.match(str(word["text"]))
    ]


def money_tokens_in_line(line: dict) -> list[str]:
    """Public wrapper over :func:`_money_tokens`: the line's money-shaped words."""
    return _money_tokens(line)


def _has_cr_dr(cell_text: str) -> bool:
    text = str(cell_text or "").strip()
    if not text:
        return False
    return bool(_CR_DR_SUFFIX_RE.search(text) or _CR_DR_PREFIX_RE.match(text))


def cr_dr_marker(word: Any) -> bool:
    """True when ``word`` is a CR/DR-shaped token (the engine's marker predicate).

    Local AI Slice 3a public wrapper over :func:`_has_cr_dr` (the same
    ``_CR_DR_SUFFIX_RE`` / ``_CR_DR_PREFIX_RE`` rules the positional engine and
    :func:`infer_sign_rule` use): ``DR``/``CR`` alone or as a suffix/prefix of
    an amount cell (``"20.00 DR"``, ``"DR 20.00"``).
    """
    return _has_cr_dr(str(word or ""))


# ---------------------------------------------------------------------------
# inference (no template): account type, sign rule, currency
# ---------------------------------------------------------------------------

def infer_account_type(
    statement_type: Any,
    title_header_text: str,
    detected: Iterable[str],
) -> tuple[str, str]:
    """Infer ``(account_type, statement_type)`` without a template.

    Order: an explicit ``statement_type`` argument of ``"bank"`` or
    ``"credit_card"``; else a ``balance`` column or a title/header containing
    ``bank``/``chequing``/``savings`` -> ``BANK``; else a title/header
    containing ``credit card`` -> ``CREDIT_CARD``; else abstain with
    ``LAYOUT_UNRESOLVED``.  Returns ``("BANK"|"CREDIT_CARD",
    "bank"|"credit_card")``.
    """
    explicit = statement_type.strip().lower() if isinstance(statement_type, str) else ""
    if explicit in ("bank", "credit_card"):
        return ("BANK" if explicit == "bank" else "CREDIT_CARD"), explicit
    text = _normalize_text(title_header_text)
    detected_set = set(detected or ())
    if "balance" in detected_set or any(
            word in text for word in ("bank", "chequing", "savings")):
        return "BANK", "bank"
    if "credit card" in text:
        return "CREDIT_CARD", "credit_card"
    raise UnsupportedStatementError(
        LAYOUT_INTERNAL_MESSAGE, code="LAYOUT_UNRESOLVED")


def infer_sign_rule(
    account_type: str,
    detected: Iterable[str],
    amount_cells: Iterable[str] = (),
) -> str:
    """Infer the sign rule without a template (three rules only).

    ``balance`` column detected -> ``balance_chain``; else CR/DR suffixes in
    the amount cells -> ``cr_dr``; else a ``CREDIT_CARD`` account type ->
    ``credit_card_charges``; else abstain with ``LAYOUT_UNRESOLVED`` (a
    bank layout with neither a balance column nor CR/DR markers has no safe
    sign).  There is no ``default_outflow`` and no ``debit_credit`` rule.
    """
    if "balance" in set(detected or ()):
        return "balance_chain"
    if any(_has_cr_dr(cell) for cell in (amount_cells or ())):
        return "cr_dr"
    if account_type == "CREDIT_CARD":
        return "credit_card_charges"
    raise UnsupportedStatementError(
        LAYOUT_INTERNAL_MESSAGE, code="LAYOUT_UNRESOLVED")


def infer_currency(title_header_text: str) -> str:
    """Infer the statement currency from the title/header area.

    Markers: an explicit 3-letter code (``CAD``, ``USD``, ``EUR``, ``GBP``),
    ``US$`` -> USD, ``C$`` -> CAD, ``€`` -> EUR, ``£`` -> GBP, ``$`` -> CAD.
    One distinct currency -> use it; more than one -> abstain with
    ``LAYOUT_UNRESOLVED`` (currency cannot be determined); none -> ``CAD``
    (a ``$``-only US statement is therefore inferred as CAD; a real USD layout
    needs a template with ``currency: "USD"`` or an explicit marker).
    """
    text = str(title_header_text or "")
    found: set[str] = set()
    for code in ("CAD", "USD", "EUR", "GBP"):
        if re.search(rf"(?<![A-Za-z]){code}(?![A-Za-z])", text, re.IGNORECASE):
            found.add(code)
    index = 0
    length = len(text)
    while index < length:
        if text.startswith("US$", index) or text.startswith("us$", index):
            found.add("USD")
            index += 3
        elif text.startswith("C$", index) or text.startswith("c$", index):
            found.add("CAD")
            index += 2
        elif text[index] == "$":
            found.add("CAD")
            index += 1
        elif text[index] == "€":
            found.add("EUR")
            index += 1
        elif text[index] == "£":
            found.add("GBP")
            index += 1
        else:
            index += 1
    if len(found) > 1:
        raise UnsupportedStatementError(
            LAYOUT_INTERNAL_MESSAGE, code="LAYOUT_UNRESOLVED")
    if not found:
        return "CAD"
    return next(iter(found))


# ---------------------------------------------------------------------------
# header spans and boilerplate
# ---------------------------------------------------------------------------

def _column_spans(
    header_words: Sequence[dict],
    bindings: dict[str, list[tuple[int, int]]],
    page_left: float,
    page_right: float,
) -> list[tuple[float, float, str]]:
    """Column spans from the header words' x-ranges (midpoint boundaries).

    Each logical column covers its header words' x-range; boundaries between
    adjacent known columns are the midpoints of the gap; outer columns extend
    to the page margins.  Returns ``[(left, right, logical), ...]`` sorted by
    ``left``.
    """
    known: list[tuple[float, float, str]] = []
    for logical, pairs in bindings.items():
        indices = [
            index
            for start, end in pairs
            for index in range(start, end)
            if 0 <= index < len(header_words)
        ]
        if not indices:
            continue
        x0 = min(float(header_words[index]["x0"]) for index in indices)
        x1 = max(float(header_words[index]["x1"]) for index in indices)
        known.append((x0, x1, logical))
    known.sort(key=lambda item: (item[0], item[1]))
    spans: list[tuple[float, float, str]] = []
    for position, (x0, x1, logical) in enumerate(known):
        left = page_left if position == 0 else (known[position - 1][1] + x0) / 2.0
        right = (
            page_right if position == len(known) - 1
            else (x1 + known[position + 1][0]) / 2.0
        )
        spans.append((left, right, logical))
    return spans


def _assign_cells(
    words: Sequence[dict], spans: Sequence[tuple[float, float, str]],
) -> dict[str, list[str]]:
    """Assign a line's words to column spans (by the word's x-centre)."""
    cells: dict[str, list[str]] = {logical: [] for _left, _right, logical in spans}
    if not spans:
        return cells
    first_left = spans[0][0]
    last_right = spans[-1][1]
    for word in words:
        center = (float(word["x0"]) + float(word["x1"])) / 2.0
        chosen = spans[-1][2]
        if center < first_left:
            chosen = spans[0][2]
        elif center < last_right:
            for left, right, logical in spans:
                if left <= center < right:
                    chosen = logical
                    break
        cells[chosen].append(str(word["text"]))
    return cells


def _balance_tokens(template: Template | None) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Opening/closing/total line tokens: the template's union the defaults."""
    opening = tuple(template.opening_balance) if template is not None else ()
    closing = tuple(template.closing_balance) if template is not None else ()
    total = tuple(template.total) if template is not None else ()
    return (
        tuple(dict.fromkeys((*DEFAULT_OPENING_TOKENS, *opening))),
        tuple(dict.fromkeys((*DEFAULT_CLOSING_TOKENS, *closing))),
        tuple(dict.fromkeys((*DEFAULT_TOTAL_TOKENS, *total))),
    )


def _contains_any(norm_text: str, tokens: Iterable[str]) -> bool:
    return any(_normalize_text(token) in norm_text for token in tokens if token)


def _classify_line(
    line: dict,
    *,
    spans: Sequence[tuple[float, float, str]],
    columns_map: dict | None,
    header_norm: str,
    title_area_norms: set[str],
    header_detected: set[str],
    opening_tokens: tuple[str, ...],
    closing_tokens: tuple[str, ...],
    total_tokens: tuple[str, ...],
) -> tuple[bool, str | None]:
    """Decide whether a line is boilerplate and, if so, which balance kind.

    Returns ``(is_boilerplate, balance_kind)`` where ``balance_kind`` is
    ``"opening"``, ``"closing"``, ``"total"`` or ``None``.  Recognised
    boilerplate (independent of row extraction): lines before the header line
    (the title area), the header line and repeated header lines (same text or
    the same column shape), repeated title lines on later pages, ``Page n of
    m`` footers, ``Card number ...`` lines, and opening-balance /
    closing-balance / total lines (template tokens or the defaults).
    """
    norm = _normalize_text(line["text"])
    if norm in title_area_norms:
        return True, None
    if norm == header_norm:
        return True, None
    if _PAGE_FOOTER_RE.search(norm):
        return True, None
    if _CARD_NUMBER_RE.search(norm):
        return True, None
    if _contains_any(norm, opening_tokens):
        return True, "opening"
    if _contains_any(norm, closing_tokens):
        return True, "closing"
    if _contains_any(norm, total_tokens):
        return True, "total"
    # A repeated header with a different spacing/token set: same column shape,
    # and its date cell holds no date-shaped token.
    words = str(line["text"]).split()
    _bindings, detected = header_bindings(words, columns_map)
    if len(detected) >= 2 and header_detected <= detected:
        date_text = " ".join(_assign_cells(line["words"], spans).get("date", []))
        if not find_date_shapes(date_text):
            return True, None
    return False, None


def _first_balance(
    lines: list[dict], style: dict | None,
) -> Decimal | None:
    """The last money-shaped token of the first balance line, parsed."""
    if not lines:
        return None
    tokens = _money_tokens(lines[0])
    if not tokens:
        return None
    return _parse_amount_with_marker(tokens[-1], style)[0]


def _declared_total(
    total_lines: list[list[str]], style: dict | None,
) -> Decimal | None:
    """The unambiguous declared total, or ``None``.

    Only one total-like line may match and it must carry exactly one
    money-shaped token that parses; otherwise no total is used and the oracle
    is ``none`` (never guess and never manufacture a mismatch).
    """
    if len(total_lines) != 1:
        return None
    tokens = total_lines[0]
    if len(tokens) != 1:
        return None
    amount, _marker = _parse_amount_with_marker(tokens[0], style)
    return amount


# ---------------------------------------------------------------------------
# the extraction pipeline
# ---------------------------------------------------------------------------

def extract_statement(
    pdf_path,
    ledger,
    template: Template | None = None,
    statement_type: str = "auto",
    bank: str | None = None,
) -> tuple[list[dict], dict]:
    """Extract one statement's rows and diagnostics.

    Returns ``(rows, diagnostics)`` where ``rows`` are ledger-ready import
    lines built through :func:`parser_integration.raw_rows_to_import_lines`.
    ``template`` supplies the account type, sign rule, currency, columns,
    date formats and amount style; with ``template=None`` those are inferred
    and the engine abstains (``UnsupportedStatementError`` with
    ``LAYOUT_UNRESOLVED``) when the layout cannot be resolved.  A PDF with no
    words at all raises ``NO_TEXT_LAYER``.

    Diagnostics: ``producer`` (``"template:<id>"`` or ``"positional"``),
    ``bank``, ``statement_type``, ``skipped_lines`` (``{line, code, reason}``;
    codes ``WRAPPED_LINE``, ``DATE_UNPARSEABLE``, ``AMOUNT_UNPARSEABLE``,
    ``UNSUPPORTED_CREDIT_ROW``, ``UNMATCHED_LINE``), ``balance_mismatches``,
    ``opening_balance``, ``closing_balance``, ``declared_total``,
    ``rows_on_document`` (the candidate count) and ``oracle``
    (``"balance_chain"``, ``"statement_total"`` or ``"none"``).
    """
    pages = _read_pages(pdf_path)
    all_lines = [line for page in pages for line in page["lines"]]
    if not all_lines:
        raise UnsupportedStatementError(NO_TEXT_LAYER_MESSAGE, code="NO_TEXT_LAYER")

    sample_lines = [line["text"] for line in all_lines]
    columns_map = template.columns if template is not None else None
    header_index, header_bindings_map, header_detected = find_header_line(
        sample_lines, columns_map)
    if header_index is None:
        # No header line: with no template the layout is unresolved; a
        # template whose header cannot be found is equally unusable.
        raise UnsupportedStatementError(
            LAYOUT_INTERNAL_MESSAGE, code="LAYOUT_UNRESOLVED")

    header_line = all_lines[header_index]
    header_page = pages[int(header_line.get("page", 0))]
    page_left, page_right = float(header_page["bbox"][0]), float(header_page["bbox"][2])
    spans = _column_spans(
        header_line["words"], header_bindings_map, page_left, page_right)

    title_lines = all_lines[:header_index]
    title_header_text = " ".join(
        [line["text"] for line in title_lines] + [header_line["text"]])
    title_area_norms = {_normalize_text(line["text"]) for line in title_lines}
    header_norm = _normalize_text(header_line["text"])

    opening_tokens, closing_tokens, total_tokens = _balance_tokens(template)

    # --- account type, sign rule, currency, formats, amount style --------
    if template is not None:
        account_type = template.account_type
        resolved_statement_type = template.statement_type
        sign_rule = template.sign_rule
        currency = template.currency
        date_formats = tuple(template.date_formats)
        amount_style: dict | None = dict(template.amount_style)
    else:
        account_type, resolved_statement_type = infer_account_type(
            statement_type, title_header_text, header_detected)
        currency = infer_currency(title_header_text)
        # Sign inference needs the amount-column text; scan the non-boilerplate
        # lines' amount cells once (cheap, before the row pass).
        provisional_kinds: list[bool] = []
        amount_cells: list[str] = []
        for line in all_lines:
            is_boilerplate, _kind = _classify_line(
                line, spans=spans, columns_map=columns_map,
                header_norm=header_norm, title_area_norms=title_area_norms,
                header_detected=header_detected,
                opening_tokens=opening_tokens,
                closing_tokens=closing_tokens,
                total_tokens=total_tokens)
            provisional_kinds.append(is_boilerplate)
            if is_boilerplate:
                continue
            cells = _assign_cells(line["words"], spans)
            amount_cells.append(" ".join(cells.get("amount", [])))
        sign_rule = infer_sign_rule(account_type, header_detected, amount_cells)
        date_formats = DEFAULT_DATE_FORMATS
        amount_style = None

    # --- classify every line once: boilerplate and balance/total lines ----
    boilerplate: list[bool] = []
    opening_lines: list[dict] = []
    closing_lines: list[dict] = []
    total_lines: list[list[str]] = []
    for line in all_lines:
        is_boilerplate, balance_kind = _classify_line(
            line, spans=spans, columns_map=columns_map,
            header_norm=header_norm, title_area_norms=title_area_norms,
            header_detected=header_detected,
            opening_tokens=opening_tokens,
            closing_tokens=closing_tokens,
            total_tokens=total_tokens)
        boilerplate.append(is_boilerplate)
        if balance_kind == "opening":
            opening_lines.append(line)
        elif balance_kind == "closing":
            closing_lines.append(line)
        elif balance_kind == "total":
            total_lines.append(_money_tokens(line))

    opening_balance = _first_balance(opening_lines, amount_style)
    closing_balance = _first_balance(closing_lines, amount_style)
    declared_total = _declared_total(total_lines, amount_style)

    # --- rows, continuations, skipped lines, candidate count --------------
    rows: list[dict] = []
    pending: dict | None = None
    skipped: list[dict] = []
    candidates = 0

    for index, line in enumerate(all_lines):
        if boilerplate[index]:
            continue
        cells = _assign_cells(line["words"], spans)
        date_cell = " ".join(cells.get("date", []))
        date_tokens = find_date_shapes(date_cell)
        money_words = _money_tokens(line)
        if date_tokens or len(money_words) >= 2:
            candidates += 1
        if date_tokens:
            raw_date = parse_date(date_tokens[0], date_formats)
            if raw_date is None:
                skipped.append({
                    "line": line["text"],
                    "code": "DATE_UNPARSEABLE",
                    "reason": f"date-shaped token could not be parsed: {date_tokens[0]!r}",
                })
                continue
            row = {
                "account_type": account_type,
                "date": raw_date,
                "description": " ".join(cells.get("description", [])),
                "amount": None,
                "balance": None,
                "balance_check": "unverified",
                "balance_check_detail": None,
                "statement_currency": currency,
            }
            pending = row
            amount_cell = " ".join(cells.get("amount", []))
            parsed_amount, marker = _parse_amount_with_marker(
                amount_cell, amount_style)
            if parsed_amount is None:
                skipped.append({
                    "line": line["text"],
                    "code": "AMOUNT_UNPARSEABLE",
                    "reason": f"amount could not be read: {amount_cell!r}",
                })
                continue
            if sign_rule == "credit_card_charges" and (
                    parsed_amount < 0 or marker == "CR"):
                # A credit/payment on a credit-card layout is not a charge:
                # counted as a candidate, never posted.
                skipped.append({
                    "line": line["text"],
                    "code": "UNSUPPORTED_CREDIT_ROW",
                    "reason": (
                        "credit/payment rows on a credit-card statement are "
                        "not supported"),
                })
                continue
            balance_cell = " ".join(cells.get("balance", []))
            balance = parse_amount(balance_cell, amount_style) if balance_cell else None
            row["balance"] = balance
            if sign_rule == "credit_card_charges":
                # A positive printed amount is a charge: positive magnitude,
                # posted as an outflow by raw_rows_to_import_lines.
                row["amount"] = abs(parsed_amount)
            else:
                # balance_chain resolves the sign from the delta below;
                # cr_dr uses the printed CR/DR sign already in the parse.
                row["amount"] = parsed_amount
            rows.append(row)
        else:
            description_words = cells.get("description", [])
            if description_words:
                if pending is not None:
                    extra = " ".join(description_words)
                    current = pending.get("description", "")
                    pending["description"] = (
                        f"{current} {extra}".strip() if current else extra)
                else:
                    skipped.append({
                        "line": line["text"],
                        "code": "WRAPPED_LINE",
                        "reason": (
                            "description continuation line with no preceding "
                            "row"),
                    })
            else:
                skipped.append({
                    "line": line["text"],
                    "code": "UNMATCHED_LINE",
                    "reason": "line did not match a transaction row",
                })

    # --- balance chain (only balance_chain resolves signs from the delta) --
    if sign_rule == "balance_chain" and opening_balance is not None:
        previous = opening_balance
        for row in rows:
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
        for row in rows:
            row["balance_check"] = "unverified"

    balance_mismatches = [
        {
            "date": row["date"],
            "description": row["description"],
            "detail": row["balance_check_detail"],
        }
        for row in rows
        if row.get("balance_check") == "mismatch"
    ]

    # --- oracle -----------------------------------------------------------
    if sign_rule == "balance_chain" and opening_balance is not None:
        oracle = "balance_chain"
    elif declared_total is not None:
        oracle = "statement_total"
    else:
        oracle = "none"

    lines = raw_rows_to_import_lines(rows, ledger)

    diagnostics = {
        "producer": (
            f"template:{template.id}" if template is not None else "positional"),
        "bank": (
            bank if bank is not None
            else (template.bank if template is not None else None)),
        "statement_type": resolved_statement_type,
        "skipped_lines": skipped,
        "balance_mismatches": balance_mismatches,
        "opening_balance": opening_balance,
        "closing_balance": closing_balance,
        "declared_total": declared_total,
        "rows_on_document": candidates,
        "oracle": oracle,
    }
    return lines, diagnostics


# ---------------------------------------------------------------------------
# row sources (the automatic chain's producers)
# ---------------------------------------------------------------------------

class PositionalRowSource:
    """The positional engine with no template (``producer: "positional"``)."""

    producer_name = "positional"

    def parse(
        self,
        path: str,
        ledger,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        return extract_statement(
            path, ledger, template=None, statement_type=statement_type,
            bank=bank)


class TemplateRowSource:
    """Template-first producer: require a shipped template for the sample.

    Empty sample -> ``NO_TEXT_LAYER``; no matching template ->
    ``LAYOUT_UNRESOLVED`` with the internal "no template" message; a match
    extracts through the engine with that template (``producer:
    "template:<id>"``).
    """

    producer_name = "template"

    def parse(
        self,
        path: str,
        ledger,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        sample = read_text_sample(path)
        if not sample:
            raise UnsupportedStatementError(
                NO_TEXT_LAYER_MESSAGE, code="NO_TEXT_LAYER")
        template = match_template(sample, bank, statement_type)
        if template is None:
            raise UnsupportedStatementError(
                NO_TEMPLATE_INTERNAL_MESSAGE, code="LAYOUT_UNRESOLVED")
        return extract_statement(
            path, ledger, template=template, statement_type=statement_type,
            bank=bank)


class AutoRowSource:
    """The automatic chain: deterministic -> matching template -> positional
    -> local model (Local AI Slice 3a; only when a ``model_source`` is given).

    ``parser`` is injectable for tests (the app passes a lambda bound to
    ``pdf_import.parse_statement_to_transactions``; the harness's ``auto``
    uses the default :class:`DeterministicRowSource`).  ``model_source`` is an
    optional model row source (the app's :class:`row_source.ModelRowSource`
    or the harness's ``model`` producer); with ``None`` the chain behaves
    exactly as it did before Slice 3a and abstains with ``LAYOUT_UNRESOLVED``.

    1. Deterministic parser.  A result is accepted only when it is complete:
       at least one row, ``skipped_lines`` empty, and ``rows_on_document`` is
       ``None`` or ``== len(rows)``.  An ``UnsupportedStatementError`` (or an
       incomplete result) falls through to step 2; any other exception
       propagates.  An accepted result returns the parser's rows and a *copy*
       of its diagnostics with ``producer: "deterministic"`` stamped (the
       parser's dict is never mutated).
    2. Matching template from :func:`match_template` on
       :func:`read_text_sample`.  An empty sample raises ``NO_TEXT_LAYER``.
       A match's extraction is returned when it yields at least one row (a
       shortfall is carried to the worksheet, not hidden); zero rows, no
       match, or a matched template that raises ``LAYOUT_UNRESOLVED`` falls
       through to step 3.
    3. Positional engine.  At least one row is returned as-is (shortfall
       carried).  Zero rows or an unresolved layout falls through to step 4; a
       ``NO_TEXT_LAYER`` keeps its own message and never reaches the model.
    4. Local model step (Local AI Slice 3a, D4).  Runs only when steps 1-3
       produced no rows, ``model_source is not None`` and the document was not
       text-less (a partial pre-model read is never retried).  The model
       source's rows and diagnostics are returned (its diagnostics already say
       ``producer: "model"``); an ``UnsupportedStatementError`` from it
       propagates with its own code (a model ``MODEL_UNRESOLVED`` replaces the
       generic layout abstention, ``MODEL_UNAVAILABLE`` from a disabled
       runtime propagates).  A model source that returns no rows falls through
       to the canonical abstention.
    5. Abstain: ``LAYOUT_UNRESOLVED`` with the canonical message.

    ``last_diagnostics`` forwards the model source's last diagnostics (the
    harness reads it after each document for ``model_timing``/``model_memory``
    and the model id); it is ``None`` when the model step did not run for the
    last document.  ``close()`` forwards to the model source.
    """

    producer_name = "auto"

    def __init__(self, parser=None, model_source=None):
        self._parser = parser
        self._model_source = model_source
        self._last_model_diagnostics = None

    @property
    def last_diagnostics(self):
        """The model source's ``(rows, diagnostics)`` from the last parse, or
        ``None`` when the model step did not run."""
        return self._last_model_diagnostics

    def close(self) -> None:
        """Close the model source (kill its child); a no-op without one."""
        close = getattr(self._model_source, "close", None)
        if callable(close):
            close()

    def _deterministic(self) -> DeterministicRowSource:
        return DeterministicRowSource(parser=self._parser)

    @staticmethod
    def _complete(rows, diagnostics: dict) -> bool:
        if len(rows) < 1:
            return False
        if diagnostics.get("skipped_lines"):
            return False
        on_document = diagnostics.get("rows_on_document")
        if on_document is not None and on_document != len(rows):
            return False
        return True

    def parse(
        self,
        path: str,
        ledger,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        # The model diagnostics belong to this parse only: a document that
        # resolves before the model step must not leave a previous document's
        # timing/memory behind for the harness to read.
        self._last_model_diagnostics = None

        # --- step 1: deterministic parser ---------------------------------
        try:
            rows, diagnostics = self._deterministic().parse(
                path, ledger, bank=bank, statement_type=statement_type)
        except UnsupportedStatementError:
            rows, diagnostics = None, None
        if rows is not None:
            if not isinstance(diagnostics, dict):
                diagnostics = {}
            if self._complete(rows, diagnostics):
                copied = dict(diagnostics)
                copied["producer"] = "deterministic"
                return rows, copied

        # --- step 2: matching template ------------------------------------
        sample = read_text_sample(path)
        if not sample:
            raise UnsupportedStatementError(
                NO_TEXT_LAYER_MESSAGE, code="NO_TEXT_LAYER")
        template = match_template(sample, bank, statement_type)
        if template is not None:
            try:
                rows, diagnostics = extract_statement(
                    path, ledger, template=template,
                    statement_type=statement_type, bank=bank)
            except UnsupportedStatementError as error:
                if error.code == "NO_TEXT_LAYER":
                    raise
                rows, diagnostics = [], None
            if rows:
                return rows, diagnostics

        # --- step 3: positional engine ------------------------------------
        try:
            rows, diagnostics = extract_statement(
                path, ledger, template=None, statement_type=statement_type,
                bank=bank)
        except UnsupportedStatementError as error:
            if error.code == "NO_TEXT_LAYER":
                raise
            rows, diagnostics = None, None
        if rows:
            return rows, diagnostics

        # --- step 4: local model (only on geometry abstention, with text) --
        if self._model_source is not None:
            try:
                model_rows, model_diagnostics = self._model_source.parse(
                    path, ledger, bank=bank, statement_type=statement_type)
            finally:
                self._last_model_diagnostics = getattr(
                    self._model_source, "last_diagnostics", None)
            if model_rows:
                return model_rows, model_diagnostics

        raise UnsupportedStatementError(
            LAYOUT_UNRESOLVED_MESSAGE, code="LAYOUT_UNRESOLVED")
