"""
import_rules.py ver 0.1
For CogniFinance ver 0.9.73

Pure, Qt-free rules shared by the PDF import workers and the pre-write
worksheet:

  * ``normalize_statement_date`` -- the one statement-date normaliser;
  * ``lines_for_posting`` -- the ledger-ready lines for one parsed row;
  * ``normalize_amount`` -- Decimal normalisation for the parsers' floats;
  * ``attach_statement_ids`` -- the stable statement-fingerprint id per row;
  * ``preflight_row`` -- the pre-write checks that mirror what the ledger
    would refuse (shape, account membership, FX conversion, period lock).

Nothing here imports Qt, writes the ledger, touches the network, or formats
display text. ``pdf_import`` re-exports ``normalize_statement_date`` and
``lines_for_posting`` so existing imports keep working unchanged.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

__all__ = [
    "attach_statement_ids",
    "lines_for_posting",
    "normalize_amount",
    "normalize_statement_date",
    "preflight_row",
]


def normalize_statement_date(
    value: str | None,
    reference_date: datetime | None = None,
) -> str | None:
    """
    Convert common statement date formats to YYYY-MM-DD.
    Returns None if parsing fails.
    """
    if not value:
        return None

    value = value.strip()
    ref = reference_date or datetime.now()

    formats = [
        "%Y-%m-%d",
        "%d-%b-%Y",
        "%d %b %Y",
        "%b %d %Y",
        "%b %d",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(value, fmt)

            # For formats like "Jan 5" with no year
            if dt.year == 1900:
                candidate = dt.replace(year=ref.year)
                if (candidate - ref).days > 60:
                    candidate = candidate.replace(year=ref.year - 1)
                dt = candidate

            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return None


def lines_for_posting(tx: dict, ledger, date_str: str) -> list:
    """
    Ledger-ready lines for one parsed statement transaction.

    * tx["fx"] ({account_name: FxInfo}, optional -- a parser that already
      knows a line's native amount and rate can supply it) is attached as-is.
    * Otherwise, if exactly one line of a TWO-line entry posts to a
      foreign-currency account, the statement amounts are in that
      account's own currency (checked against tx["statement_currency"]
      when the parser supplies it): the amount is converted at the rate for
      `date_str` and BOTH lines are restated in base, with the native
      detail kept on the foreign line.
    * Base-currency entries are returned untouched, unless the row's
      ``statement_currency`` is set and differs from ``ledger.base_currency``:
      with no foreign account to convert through, the amounts would be
      labelled with the wrong currency, so a ValueError is raised (Local AI
      Slice 2b-1 base-currency guard; the foreign-account rule above is
      unchanged).

    Raises ValueError (no rate on file, a shape we can't convert safely, or a
    statement currency that differs from the base currency with no foreign
    account) for the caller to record against that one transaction.
    """
    lines = tx["lines"]
    fx_map = tx.get("fx") or {}
    if fx_map:
        return [(acc, dr, cr, fx_map.get(acc)) for acc, dr, cr in lines]

    stmt_ccy = tx.get("statement_currency")
    foreign = [i for i, (acc, _dr, _cr) in enumerate(lines)
               if acc in ledger.accounts and ledger.accounts[acc].currency != ledger.base_currency]
    if not foreign:
        # Base-currency guard (Local AI Slice 2b-1): with no foreign account
        # to convert through, a statement in another currency would be posted
        # at face value and labelled with the base currency. Refuse the row --
        # preflight_row turns this ValueError into the row's Cannot post
        # reason. The foreign-account branch below keeps its own rule and
        # message: there the statement amount is converted at the rate on
        # file. No FX conversion is added here.
        if stmt_ccy and stmt_ccy != ledger.base_currency:
            raise ValueError(
                f"This statement is in {stmt_ccy}, but the ledger's base currency is {ledger.base_currency}. "
                "Posting would label the amounts with the wrong currency."
            )
        return lines
    if len(lines) != 2 or len(foreign) != 1:
        raise ValueError(
            "Only simple two-line statement entries can post to a foreign-currency account; "
            "enter this one manually."
        )
    idx = foreign[0]
    acc, dr, cr = lines[idx]
    if stmt_ccy and ledger.accounts[acc].currency != stmt_ccy:
        raise ValueError(
            f"This statement is in {stmt_ccy}, but '{acc}' is a {ledger.accounts[acc].currency} account. "
            "Posting would label the amounts with the wrong currency."
        )
    dr, cr = Decimal(str(dr)), Decimal(str(cr))
    base_amount, fx = ledger.convert_to_base(acc, dr if dr > 0 else cr, date_str)
    zero = Decimal("0.00")
    out = []
    for i, (a, d, c) in enumerate(lines):
        out.append((a,
                    base_amount if Decimal(str(d)) > 0 else zero,
                    base_amount if Decimal(str(c)) > 0 else zero,
                    fx if i == idx else None))
    return out


def normalize_amount(value) -> Decimal | None:
    """Normalise a parser's amount to Decimal.

    ``Decimal(str(value))`` for int/float/Decimal/numeric str; None for
    None, non-numeric text, bool and non-finite values (NaN, Infinity).
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            amount = Decimal(text)
        elif isinstance(value, (int, float, Decimal)):
            amount = Decimal(str(value))
        else:
            return None
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not amount.is_finite():
        return None
    return amount


def _raw_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value)


def _description_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def attach_statement_ids(rows, file_key: str, occurrence_counts: dict) -> None:
    """Give every parsed row the stable statement-fingerprint id it posts under.

    This has to happen BEFORE the duplicate matcher runs, not only while
    posting. A confirmed suggestion merges the parsed row into an existing
    ledger row, and the merge copies ``parsed_tx['imported_id']`` onto that row
    (ImportManager._process_confirmed_matches -> edit_transaction). Computing
    the id only inside the posting loop left the merged row carrying the
    pending row's old id, so re-importing the same PDF saw an unknown id and
    posted the same money a second time.

    The id is computed from the parsed values only: the normalised date (or a
    ``?`` plus the stripped raw date text when it does not parse), the
    description's first 40 characters, the amount (``f"{amount:.2f}"`` for a
    numeric amount, raw text only for a non-numeric one) and an occurrence
    counter. ``tx["file_key"]`` rides on every row too: the rejected-match
    re-post's fallback id (ImportManager._process_rejected_matches) must
    include the file key so the same row rejected from two different
    statements does not share one id.
    """
    for tx in rows:
        if not isinstance(tx, dict):
            continue
        raw_date = tx.get("date")
        date_str = normalize_statement_date(raw_date) if isinstance(raw_date, str) else None
        if date_str:
            date_part = date_str
        else:
            date_part = "?" + _raw_text(raw_date)

        desc = _description_text(tx.get("description"))
        raw_amount = tx.get("amount")
        amount = normalize_amount(raw_amount)
        if amount is not None:
            amount_part = f"{amount:.2f}"
        elif raw_amount is None:
            amount_part = ""
        elif isinstance(raw_amount, str):
            amount_part = raw_amount.strip()
        else:
            amount_part = str(raw_amount)

        base_key = (file_key, date_part, desc[:40], amount_part)
        occurrence = occurrence_counts.get(base_key, 0)
        occurrence_counts[base_key] = occurrence + 1
        tx["imported_id"] = (
            f"{file_key}::{date_part}::{desc[:40]}::{amount_part}::{occurrence}"
        )
        tx["file_key"] = file_key


def preflight_row(tx, ledger, date_str: str):
    """Pre-write checks for one parsed row, mirroring what the ledger refuses.

    Returns ``(lines, ())`` when the row may be posted, or ``(None, reasons)``
    when it cannot. The checks are:

      * shape: a dict whose ``lines`` is a list or tuple, else
        ``"Row could not be read."``;
      * ``lines_for_posting`` inside ``try/except (ValueError, KeyError,
        TypeError)`` -- its message (no FX rate, unsupported foreign-currency
        shape) is the reason verbatim;
      * exact account membership against ``ledger.accounts`` (no
        ``resolve_account_name``: a case variant is refused here exactly as
        ``record_transaction`` refuses it) -> ``"Missing account: {name}"``;
      * the period lock, using the ledger's own message verbatim.

    It does not repeat the FX-line and line-balance checks ``record_transaction``
    also performs; those stay as the post-time backstop. ``date_str`` is never
    None: the caller only runs preflight after the date parsed.
    """
    if not isinstance(tx, dict) or not isinstance(tx.get("lines"), (list, tuple)):
        return None, ("Row could not be read.",)

    try:
        lines = lines_for_posting(tx, ledger, date_str)
    except (ValueError, KeyError, TypeError) as error:
        return None, (str(error),)

    reasons = []
    accounts = []
    for line in lines:
        try:
            account = line[0]
        except (TypeError, IndexError, KeyError):
            return None, ("Row could not be read.",)
        accounts.append(account)
        if account not in ledger.accounts:
            reasons.append(f"Missing account: {account}")

    violation = ledger.period_lock_violation(date_str, accounts)
    if violation:
        reasons.append(violation)

    if reasons:
        return None, tuple(reasons)
    return lines, ()
