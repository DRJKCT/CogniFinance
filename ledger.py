#Ledger v1.3 (multi-currency foundation: phases 1-2)
#For CogniFinance ver 0.9.73

import os
import functools
import hashlib
import hmac
import json
import logging
import re
import threading
import time
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import List, Dict, Any, Tuple, Optional
from dataclasses import dataclass, field
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from sqlcipher3 import dbapi2 as sqlite3
from calendar import monthrange

from config import BACKUP_DIR
import ledger_messages
from currency import (
    CENT, ZERO, DEFAULT_BASE_CURRENCY, FxInfo, FxRate, normalize_currency,
    quantize_native, quantize_rate, to_base, derive_rate, fx_tolerance, parse_decimal,
)
from period_lock import PeriodLocks, PeriodLockMixin, PeriodLockedError
from reconciliation_rules import reconciliation_tolerance, statement_balance_in_ledger_sign
from merchant_normalization import normalize_merchant
from recurring_engine import (
    detect_recurring_candidates,
    compute_confidence,
    compute_declared_confidence,
    amount_stability,
    INTERVALS,
    PROMOTE_THRESHOLD,
)

# --- Tax category-map entry helpers -----------------------------------------
# A category_map entry is either an account name (adds to the bucket) or
# {"account": name, "sign": -1} (subtracts: expenses, realized losses). The tax
# profile dialog persists the signed shape, so every ledger reader normalises
# entries through these two helpers instead of treating an entry as a name.
def entry_account(entry) -> str:
    return entry["account"] if isinstance(entry, dict) else entry


def entry_sign(entry) -> int:
    return entry.get("sign", 1) if isinstance(entry, dict) else 1


# --- Merchant Memory / learned categorization tunables ---
# All in one place per design decision: never hardcode these inline.
MERCHANT_MEMORY_VOLUME_CAP = 10          # occurrences at which volume_factor saturates to 1.0
MERCHANT_MEMORY_MIN_OCCURRENCES = 2      # below this, don't surface a suggestion at all
MERCHANT_MEMORY_SUGGEST_THRESHOLD = 0.60 # low bar: show a suggestion, user still reviews it
MERCHANT_MEMORY_PROMOTE_THRESHOLD = 0.95 # high bar: allow "Promote to Rule"
MERCHANT_MEMORY_RATING_MODIFIERS = {"green": 1.2, "yellow": 1.0}

#logging for silent ledger failures
logger = logging.getLogger(__name__)

#: Fallback for in-memory test doubles that inherit read methods without
#: running ``GeneralLedger.__init__``. Real ledgers always carry their own lock.
_STATE_GUARD_FALLBACK = threading.RLock()


def _state_guard(ledger):
    """The ledger's own re-entrant state lock (a fallback for test doubles)."""
    lock = getattr(ledger, "_state_lock", None)
    return lock if lock is not None else _STATE_GUARD_FALLBACK


def _locked_read(method):
    """Run a read under the ledger's state lock (a coherent read snapshot).

    Balance and report readers walk the live ``accounts``/``entries`` state; a
    writer publishing a two-line transaction (or creating/deleting an account)
    holds the same lock, so a reader either sees the state before the change or
    after it, never one leg applied and the other not.
    """
    @functools.wraps(method)
    def locked(self, *args, **kwargs):
        with _state_guard(self):
            return method(self, *args, **kwargs)
    return locked


#: Bounded retry policy for SQLITE_BUSY on the non-batch write path. WAL still
#: allows only one writer; serializing in-process writers removes almost all
#: contention, and the retry covers the rest (another app instance or tool).
_WRITE_BUSY_ATTEMPTS = 10
_WRITE_BUSY_BASE_DELAY = 0.01
_WRITE_BUSY_MAX_DELAY = 0.25


def _write_guard(ledger):
    """The ledger's own writer lock (a fallback for test doubles)."""
    lock = getattr(ledger, "_write_lock", None)
    return lock if lock is not None else _STATE_GUARD_FALLBACK


def _is_database_busy(error) -> bool:
    message = str(error).lower()
    return ("database is locked" in message
            or "database table is locked" in message
            or "database is busy" in message)


def _run_with_busy_retry(operation, attempts: int = _WRITE_BUSY_ATTEMPTS,
                         base_delay: float = _WRITE_BUSY_BASE_DELAY,
                         max_delay: float = _WRITE_BUSY_MAX_DELAY):
    """Run a write, retrying only SQLITE_BUSY with bounded backoff.

    A busy database is transient contention, not a rejected transaction: the
    card's four-writer acceptance test intermittently surfaced "database is
    locked" from the first INSERT in the non-batch persist path. Retrying here
    keeps that a slow post instead of a false "post failed".
    """
    for attempt in range(attempts):
        try:
            return operation()
        except sqlite3.OperationalError as error:
            if not _is_database_busy(error) or attempt + 1 >= attempts:
                raise
            delay = min(max_delay, base_delay * (2 ** attempt))
            logger.warning(
                "Ledger write hit a busy database (attempt %d/%d); "
                "retrying in %.3fs", attempt + 1, attempts, delay)
            time.sleep(delay)

def money(value) -> Decimal:
    if value is None:
        return ZERO
    return Decimal(str(value)).quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )

PASSPHRASE = os.environ.get("LEDGER_DB_PASSPHRASE")
SQLCIPHER_COMPATIBILITY = int(os.environ.get("LEDGER_SQLCIPHER_COMPATIBILITY", "4"))
# Pinned explicitly rather than relying on whatever cipher_compatibility's
# implicit default happens to be -- that way the brute-force cost of a
# stolen database file doesn't silently change if the SQLCipher library
# is upgraded and its defaults shift. 256,000 matches SQLCipher 4's own
# default as of this writing; override via env var to raise it further.
SQLCIPHER_KDF_ITER = int(os.environ.get("LEDGER_SQLCIPHER_KDF_ITER", "256000"))


def open_ledger_connection(db_path: str, dek_hex: str, read_only: bool = False):
    """Open the encrypted database with the one policy the whole app uses.

    Every reader and writer comes through here, so the PRAGMAs, the busy timeout
    and the wrong-key translation cannot drift between modules. AuditLogReader and
    the ledger's own ``_connect`` both delegate to it.

    ``read_only`` is the deep-audit path: the connection is switched to
    ``query_only`` so an audit child cannot create or migrate anything in the
    live database.
    """
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        cur.execute(f"PRAGMA key = \"x'{dek_hex}'\"")
        cur.execute(f"PRAGMA cipher_compatibility = {SQLCIPHER_COMPATIBILITY}")
        cur.execute(f"PRAGMA kdf_iter = {SQLCIPHER_KDF_ITER}")
        cur.execute("PRAGMA busy_timeout = 5000;")
        cur.execute("SELECT count(*) FROM sqlite_master;")
        if read_only:
            cur.execute("PRAGMA query_only = ON;")
    except sqlite3.DatabaseError as error:
        conn.close()
        raise ValueError(
            "Failed to unlock database. Invalid passphrase or corrupted file."
        ) from error
    return conn, cur


@dataclass
class Budget:
    category: str
    month: str
    amount: Decimal


@dataclass
class TransactionLine:
    account_name: str
    dr: Decimal = ZERO
    cr: Decimal = ZERO
    id: Optional[int] = None  # the sql_transaction_lines.id, when known --
                               # None for a line that doesn't exist in the
                               # DB yet (e.g. a brand-new line in an edit,
                               # or any line from record_transaction's
                               # plain 3-tuple input, which never had one
                               # to begin with).
    # Foreign-currency detail. None for any line posted to a base-currency
    # account. When present, dr/cr above remain the BASE amounts (so every
    # report and the balance check work unchanged) and fx carries the
    # native amount, the rate used and where it came from.
    fx: Optional[FxInfo] = None

    @property
    def native_dr(self) -> Decimal:
        if self.fx is None:
            return self.dr
        return self.fx.native if self.dr > ZERO else quantize_native(0, self.fx.currency)

    @property
    def native_cr(self) -> Decimal:
        if self.fx is None:
            return self.cr
        return self.fx.native if self.cr > ZERO else quantize_native(0, self.fx.currency)


@dataclass
class Transaction:
    id: Optional[int]
    date: str
    description: str
    lines: List[TransactionLine] = field(default_factory=list)
    imported_id: Optional[str] = None
    reconciled: bool = False
    change_reason: Optional[str] = None
    # Carried for display/audit purposes only (e.g. a UI showing a
    # voided transaction struck through, or linking to its reversal).
    # Never used to exclude a transaction from balances -- see
    # _load_from_db(): every transaction counts, including voided
    # ones, since void_transaction() posts an explicit reversal entry
    # rather than removing the original. The ledger is append-only;
    # nothing is ever excluded, only offset.
    is_voided: bool = False
    reversed_by_tx_id: Optional[int] = None
    reverses_tx_id: Optional[int] = None

@dataclass
class CategoryRule:
    id: Optional[int]
    keyword: str
    category: str
    case_sensitive: bool = False
    enabled: bool = True


# Regex to match invalid XML 1.0 characters (control chars, surrogates, etc.)
_ILLEGAL_XML_RE = re.compile(
    r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f'
    r'\ud800-\udfff\ufdd0-\ufdef\ufffe\uffff]'
)

_FORMULA_INJECTION_CHARS = ('+', '-', '=', '@')
_CSV_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')

def _sanitize_for_csv(value):
    """
    Neutralize CSV formula injection. When a cell's text begins with
    '=', '+', '-', '@', tab, or CR, Excel/LibreOffice/Google Sheets may
    evaluate it as a formula rather than display it as text. Prefixing
    with a single quote turns the cell into a text literal; the visible
    content is unchanged. Numbers and non-strings pass through.
    """
    if isinstance(value, str):
        if value and value[0] in _CSV_FORMULA_PREFIXES:
            return "'" + value
    return value

def _sanitize_for_excel(value):
    """Strips illegal XML control characters from strings to prevent openpyxl crashes."""
    if isinstance(value, str):
        value = _ILLEGAL_XML_RE.sub('', value)
        if value and value[0] in _FORMULA_INJECTION_CHARS:
            value = "'" + value
    return value


# --- Report Lines (optional CoA presentation grouping) ---
# Accounts may be tagged with a "report line"; the balance sheet and P&L
# renderers group by report line when present, falling back to a flat
# per-account listing otherwise. Each report line implies exactly one
# (account_type, subcategory) pair -- the user never picks the
# subcategory directly, it's a rendering-time derivation.
REPORT_LINE_METADATA = {
    # Assets
    "Cash and Cash Equivalents":     ("Asset", "Current Assets"),
    "Accounts Receivable":           ("Asset", "Current Assets"),
    "Inventory":                     ("Asset", "Current Assets"),
    "Prepaid Expenses":              ("Asset", "Current Assets"),
    "Short-Term Investments":        ("Asset", "Current Assets"),
    "Other Current Assets":          ("Asset", "Current Assets"),
    "Property, Plant & Equipment":   ("Asset", "Non-Current Assets"),
    "Intangible Assets":             ("Asset", "Non-Current Assets"),
    "Long-Term Investments":         ("Asset", "Non-Current Assets"),
    "Other Non-Current Assets":      ("Asset", "Non-Current Assets"),

    # Liabilities
    "Accounts Payable":              ("Liability", "Current Liabilities"),
    "Credit Cards":                  ("Liability", "Current Liabilities"),
    "Accrued Liabilities":           ("Liability", "Current Liabilities"),
    "Short-Term Debt":               ("Liability", "Current Liabilities"),
    "Unearned Revenue":              ("Liability", "Current Liabilities"),
    "Other Current Liabilities":     ("Liability", "Current Liabilities"),
    "Long-Term Debt":                ("Liability", "Non-Current Liabilities"),
    "Lease Obligations":             ("Liability", "Non-Current Liabilities"),
    "Other Non-Current Liabilities": ("Liability", "Non-Current Liabilities"),

    # Equity
    "Owner's Contributions":         ("Equity", "Contributed Capital"),
    "Common Stock":                  ("Equity", "Contributed Capital"),
    "Retained Earnings":             ("Equity", "Earnings"),
    "Current Year Earnings":         ("Equity", "Earnings"),
    "Owner's Draws":                 ("Equity", "Distributions"),
    "Dividends":                     ("Equity", "Distributions"),

    # Revenue
    "Product Sales":                 ("Revenue", "Operating Revenue"),
    "Service Revenue":               ("Revenue", "Operating Revenue"),
    "Other Operating Revenue":       ("Revenue", "Operating Revenue"),
    "Interest Income":               ("Revenue", "Non-Operating Revenue"),
    "Gain on Sale of Assets":        ("Revenue", "Non-Operating Revenue"),
    "Other Income":                  ("Revenue", "Non-Operating Revenue"),

    # Expenses
    "Materials":                     ("Expense", "Cost of Goods Sold"),
    "Direct Labour":                 ("Expense", "Cost of Goods Sold"),
    "Manufacturing Overhead":        ("Expense", "Cost of Goods Sold"),
    "Salaries and Wages":            ("Expense", "Operating Expenses"),
    "Rent":                          ("Expense", "Operating Expenses"),
    "Utilities":                     ("Expense", "Operating Expenses"),
    "Office Supplies":               ("Expense", "Operating Expenses"),
    "Professional Fees":             ("Expense", "Operating Expenses"),
    "Marketing and Advertising":     ("Expense", "Operating Expenses"),
    "Insurance":                     ("Expense", "Operating Expenses"),
    "Travel and Meals":              ("Expense", "Operating Expenses"),
    "Other Operating Expenses":      ("Expense", "Operating Expenses"),
    "Depreciation Expense":          ("Expense", "Depreciation & Amortization"),
    "Amortization Expense":          ("Expense", "Depreciation & Amortization"),
    "Interest Expense":              ("Expense", "Interest & Bank Charges"),
    "Bank Charges":                  ("Expense", "Interest & Bank Charges"),
    "Income Tax Expense":            ("Expense", "Income Tax"),

    # Investments (traditional securities) -- see investment_engine.py
    "Investment — Equities":         ("Asset", "Investments"),
    "Investment — Bonds":            ("Asset", "Investments"),
    "Investment — Mutual Funds":     ("Asset", "Investments"),
    "Investment — Realized Gains":   ("Revenue", "Investment Income"),
    "Investment — Dividend Income":  ("Revenue", "Investment Income"),
    "Investment — Eligible Dividends":          ("Revenue", "Investment Income"),
    "Investment — Non-Eligible Dividends":      ("Revenue", "Investment Income"),
    "Investment — Interest Income":             ("Revenue", "Investment Income"),
    "Investment — Capital Gain Distributions":  ("Revenue", "Investment Income"),
    "Investment — Foreign Income":              ("Revenue", "Investment Income"),
    "Investment — Realized Losses":  ("Expense", "Investment Losses"),

    # Crypto -- see crypto_engine.py
    "Crypto — Held":                 ("Asset", "Digital Assets"),
    "Crypto — Staked":               ("Asset", "Digital Assets"),
    "Crypto — LP/Yield":             ("Asset", "Digital Assets"),
    "Crypto — Realized Gains":       ("Revenue", "Crypto Income"),
    "Crypto — Staking Income":       ("Revenue", "Crypto Income"),
    "Crypto — Realized Losses":      ("Expense", "Crypto Losses"),
}

# Precomputed lookups. Built once at import so the account dialog and
# every renderer do O(1) dict lookups rather than re-deriving the
# relationships on each call.
VALID_REPORT_LINES_BY_TYPE: Dict[str, List[str]] = {}
REPORT_LINE_TO_TYPE: Dict[str, str] = {}
REPORT_LINE_TO_SUBCATEGORY: Dict[str, str] = {}
for _rl, (_t, _sub) in REPORT_LINE_METADATA.items():
    VALID_REPORT_LINES_BY_TYPE.setdefault(_t, []).append(_rl)
    REPORT_LINE_TO_TYPE[_rl] = _t
    REPORT_LINE_TO_SUBCATEGORY[_rl] = _sub


class Account:
    NORMAL_BALANCES = {
        "Asset": "DR",
        "Expense": "DR",
        "Liability": "CR",
        "Equity": "CR",
        "Revenue": "CR",
    }

    def __init__(self, name: str, account_type: str, report_line: Optional[str] = None,
                 currency: Optional[str] = None, id: Optional[int] = None,
                 label: Optional[str] = None, validate_report_line: bool = True):
        if account_type not in self.NORMAL_BALANCES:
            raise ValueError("Invalid account type.")
        # Validation is for user input on write. Rows loaded back from the
        # database were validated against the hardcoded table in force when
        # they were written, and that table changes between releases: a
        # renamed or moved line must not make the whole database unopenable.
        if (validate_report_line
                and report_line is not None
                and REPORT_LINE_TO_TYPE.get(report_line) != account_type):
            raise ValueError(f"'{report_line}' is not a valid report line for account type '{account_type}'.")
        self.name = name
        self.account_type = account_type
        self.report_line = report_line
        # Effective currency of this account. The ledger passes the resolved
        # value (explicit code, or the ledger's base currency).
        self.currency = currency or DEFAULT_BASE_CURRENCY
        self.id = id
        self.label = label          # display label; None or "" means the stored name
        self.entries: List[Dict[str, Any]] = []

    @property
    def display_label(self) -> str:
        """What the user sees: the label, or the stored name when none is set."""
        return self.label or self.name

    @property
    def subcategory(self) -> Optional[str]:
        """Derived presentation grouping -- None when no report_line is set, so
        renderers can tell 'unclassified' apart from a real subcategory
        and fall back to a flat listing rather than a fake bucket label.

        A persisted line that no longer exists in the hardcoded table, or one
        that has since moved to another account type, is also unclassified:
        its raw text stays on ``report_line`` for display/round-tripping, but
        it must not be presented under a subcategory that contradicts the
        account's own type."""
        if REPORT_LINE_TO_TYPE.get(self.report_line) != self.account_type:
            return None
        return REPORT_LINE_TO_SUBCATEGORY.get(self.report_line)

    def add_entry(self, date: str, description: str, dr: Decimal, cr: Decimal,
                  ndr: Optional[Decimal] = None, ncr: Optional[Decimal] = None):
        # dr/cr are BASE amounts. ndr/ncr are the same amounts in the account's
        # own currency (equal to dr/cr for a base-currency account).
        dr, cr = money(dr), money(cr)
        self.entries.append({
            "date": date, "description": description, "dr": dr, "cr": cr,
            "ndr": dr if ndr is None else ndr, "ncr": cr if ncr is None else ncr,
        })

    @_locked_read
    def get_balance(self) -> Decimal:
        total_dr = sum((e["dr"] for e in self.entries), ZERO)
        total_cr = sum((e["cr"] for e in self.entries), ZERO)
        bal = total_dr - total_cr if self.NORMAL_BALANCES[self.account_type] == "DR" else total_cr - total_dr
        return money(bal)

    @_locked_read
    def get_native_balance(self) -> Decimal:
        """Balance in the account's own currency (what the bank statement shows)."""
        total_dr = sum((e["ndr"] for e in self.entries), ZERO)
        total_cr = sum((e["ncr"] for e in self.entries), ZERO)
        bal = total_dr - total_cr if self.NORMAL_BALANCES[self.account_type] == "DR" else total_cr - total_dr
        return quantize_native(bal, self.currency)


# --- Account event log ----------------------------------------------------
# A separate append-only, hash-chained log for account identity changes.
# The transaction-history chain (sql_transaction_history) is untouched; this
# chain is canonical from its first row and has no version column.

ACCOUNT_CHAIN_GENESIS = "0" * 64


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _begin_write(cur) -> None:
    """Begin an immediate write transaction.

    One named place for the outermost writer's lock, so every account writer
    takes the same lock mode and the busy-timeout behaviour is uniform.
    """
    cur.execute("BEGIN IMMEDIATE")


def _account_event_payload(account_id, stored_name, event, field, old_value,
                           new_value, changed_at, actor, surface, reason,
                           prev_hash) -> str:
    """The canonical JSON payload hashed into one account event row."""
    return json.dumps({
        "account_id": account_id,
        "stored_name": stored_name,
        "event": event,
        "field": field,
        "old_value": old_value,
        "new_value": new_value,
        "changed_at": changed_at,
        "actor": actor,
        "surface": surface,
        "reason": reason,
        "prev_hash": prev_hash,
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _update_account_chain_head(cur) -> None:
    """Write the head id/hash/count after an append, on the same cursor."""
    cur.execute("SELECT id, row_hash FROM sql_account_events ORDER BY id DESC LIMIT 1")
    last = cur.fetchone()
    cur.execute("SELECT COUNT(*) FROM sql_account_events")
    count = cur.fetchone()[0]
    values = (
        ("account_head_id", str(last[0] if last else 0)),
        ("account_head_hash", last[1] if last else ACCOUNT_CHAIN_GENESIS),
        ("account_head_count", str(count)),
    )
    for key, value in values:
        cur.execute(
            "INSERT INTO sql_ledger_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value))


def _append_account_event(cur, account_id, stored_name, event, field, old_value,
                          new_value, changed_at, actor, surface,
                          reason=None) -> int:
    """Append one event and update the chain head. Caller owns the transaction."""
    cur.execute("SELECT row_hash FROM sql_account_events ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    prev_hash = row[0] if row else ACCOUNT_CHAIN_GENESIS
    payload = _account_event_payload(
        account_id, stored_name, event, field, old_value, new_value,
        changed_at, actor, surface, reason, prev_hash)
    row_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    cur.execute(
        "INSERT INTO sql_account_events (account_id, stored_name, event, field, "
        "old_value, new_value, changed_at, actor, surface, reason, prev_hash, row_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (account_id, stored_name, event, field, old_value, new_value, changed_at,
         actor, surface, reason, prev_hash, row_hash))
    event_id = cur.lastrowid
    _update_account_chain_head(cur)
    return event_id


#: Every ledger table that can hold data a migration could rewrite or that the
#: migration path otherwise touches. The pre-migration backup probe reads these,
#: so a database whose only rows are accounts, budgets, locks or rules still
#: gets a safety backup before the schema changes.
_LEDGER_USER_DATA_TABLES = (
    "sql_accounts",
    "sql_transactions",
    "sql_transaction_lines",
    "sql_transaction_history",
    "sql_account_events",
    "sql_category_rules",
    "sql_budget_envelopes",
    "sql_budget_income_plan",
    "sql_budget_ledger",
    "sql_period_locks",
    "sql_period_lock_log",
    "sql_statement_balances",
    "sql_merchant_draft",
    "sql_merchant_pattern",
    "sql_merchant_blacklist",
    "sql_recurring_draft",
    "sql_recurring_pattern",
    "sql_recurring_blacklist",
    "sql_fx_rates",
    "tax_profile",
)


def _ledger_has_user_data(cur) -> bool:
    """True when the database already holds rows a migration could rewrite.

    Probing only sql_transactions left a real install whose accounts (with
    their labels), budgets or period locks were non-empty -- but which had no
    transaction yet -- migrating with no safety backup. Tables older schemas
    have not created yet are skipped rather than raising.
    """
    for table in _LEDGER_USER_DATA_TABLES:
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,))
        if cur.fetchone() is None:
            continue
        cur.execute(f"SELECT 1 FROM {table} LIMIT 1")
        if cur.fetchone() is not None:
            return True
    return False


def _migrate_ledger_v2(conn, cur) -> None:
    """v2: the label column, the account event log and baseline rows."""
    cur.execute("PRAGMA table_info(sql_accounts)")
    columns = {row[1] for row in cur.fetchall()}
    if "label" not in columns:
        cur.execute("ALTER TABLE sql_accounts ADD COLUMN label TEXT")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS sql_account_events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "account_id INTEGER NOT NULL, "
        "stored_name TEXT NOT NULL, "
        "event TEXT NOT NULL, "
        "field TEXT, "
        "old_value TEXT, "
        "new_value TEXT, "
        "changed_at TEXT NOT NULL, "
        "actor TEXT NOT NULL, "
        "surface TEXT NOT NULL, "
        "reason TEXT, "
        "prev_hash TEXT NOT NULL UNIQUE, "
        "row_hash TEXT NOT NULL)")
    cur.execute("SELECT id, name, account_type FROM sql_accounts ORDER BY id")
    rows = cur.fetchall()
    changed_at = _utc_now_iso()
    for account_id, stored_name, account_type in rows:
        _append_account_event(
            cur, account_id, stored_name, "baseline", None, None, account_type,
            changed_at, "system", "migration",
            "pre-existing account at upgrade")
    # List pre-existing case variants for the startup notice and audit tab;
    # never merge them automatically.
    cur.execute("SELECT name FROM sql_accounts ORDER BY name")
    seen = {}
    variants = []
    for (name,) in cur.fetchall():
        key = name.lower()
        if key in seen and seen[key] != name:
            variants.append([seen[key], name])
        else:
            seen.setdefault(key, name)
    if variants:
        cur.execute(
            "INSERT INTO sql_ledger_meta (key, value) VALUES ('account_case_variants', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(variants),))
    if not rows:
        _update_account_chain_head(cur)


HISTORY_CHAIN_GENESIS = "0" * 64

#: New history rows keep the v2 payload (so the golden v2 pins still hold);
#: the row is covered by a DEK-keyed MAC on top of the public row hash.
HISTORY_CHAIN_ROW_VERSION = 2

#: A keyed anchor over the (id, version, row_hash) sequence. It is what makes
#: the version column non-forgeable: an edit plus a version flip changes the
#: sequence and can only be re-anchored with the key.
HISTORY_CHAIN_ANCHOR_GENESIS = "0" * 64
HISTORY_CHAIN_ANCHOR_META_KEY = "history_chain_anchor"

#: Where the last chain-verification result is stored. The audit reader reads
#: this key; record_chain_verification() is the only writer. The companion MAC
#: key makes that verdict tamper-evident (the value alone is unprotected).
ACCOUNT_VERIFY_META_KEY = "account_last_verify"
ACCOUNT_VERIFY_MAC_KEY = "account_last_verify_mac"


def derive_history_chain_key(dek_hex: str) -> bytes:
    """The HMAC key for the audit chain, derived from the ledger's DEK.

    Kept module-level so the verifier, the writers, the migration and the
    read-only audit child can all derive the same key without holding the
    ledger's private state. The DEK itself is key material -- it is hashed
    into a separate chain key and is never reused as the HMAC key directly.
    """
    if not dek_hex:
        raise ValueError("A DEK is required to derive the audit-chain key")
    return hmac.new(str(dek_hex).encode("utf-8"),
                    b"CogniFinance/history-chain/v1",
                    hashlib.sha256).digest()


def _history_row_mac(chain_key: bytes, row_id: int, version: int,
                     row_hash: str) -> str:
    """Keyed MAC covering one row's identity, pinned version and public hash."""
    payload = (f"CogniFinance/history-row/v1|{row_id}|{int(version)}|"
               f"{row_hash}")
    return hmac.new(chain_key, payload.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def _history_chain_anchor(chain_key: bytes, previous_anchor: str, row_id: int,
                          version: int, row_hash: str) -> str:
    """Extend the keyed anchor with one row position."""
    payload = (f"CogniFinance/history-anchor/v1|{previous_anchor}|{row_id}|"
               f"{int(version)}|{row_hash}")
    return hmac.new(chain_key, payload.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def verdict_mac(dek_hex: str, status: str) -> str:
    """Keyed MAC over a stored "last verified" verdict."""
    payload = f"CogniFinance/verdict/v1|{status}"
    return hmac.new(derive_history_chain_key(dek_hex),
                    payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _history_payload_v2(tx_id, change_type, changed_at, date, description,
                        lines_json, change_reason, actor, surface,
                        prev_hash) -> str:
    """Canonical payload for a v2 transaction-history row."""
    return json.dumps(
        [tx_id, change_type, changed_at, date, description, lines_json,
         change_reason, actor, surface, prev_hash],
        separators=(",", ":"), ensure_ascii=False)


def _update_history_head(cur, chain_key: Optional[bytes] = None) -> None:
    """Write the transaction-history head after an append, on the same cursor.

    When ``chain_key`` is given the keyed anchor is extended too, so every
    write records the row's position and pinned hash version under the DEK.
    """
    cur.execute("SELECT id, row_hash FROM sql_transaction_history ORDER BY id DESC LIMIT 1")
    last = cur.fetchone()
    cur.execute("SELECT COUNT(*) FROM sql_transaction_history")
    count = cur.fetchone()[0]
    values = (
        ("history_head_id", str(last[0] if last else 0)),
        ("history_head_hash", last[1] if last else HISTORY_CHAIN_GENESIS),
        ("history_head_count", str(count)),
    )
    for key, value in values:
        cur.execute(
            "INSERT INTO sql_ledger_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value))

    if chain_key is None or last is None:
        return
    cur.execute("SELECT value FROM sql_ledger_meta WHERE key = ?",
                (HISTORY_CHAIN_ANCHOR_META_KEY,))
    stored = cur.fetchone()
    anchor = stored[0] if stored and stored[0] else HISTORY_CHAIN_ANCHOR_GENESIS
    cur.execute(
        "SELECT id, hash_version, row_hash FROM sql_transaction_history "
        "ORDER BY id DESC LIMIT 1")
    row_id, version, row_hash = cur.fetchone()
    anchor = _history_chain_anchor(chain_key, anchor, row_id,
                                  int(version or 1), row_hash)
    cur.execute(
        "INSERT INTO sql_ledger_meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (HISTORY_CHAIN_ANCHOR_META_KEY, anchor))


def _migrate_ledger_v3(conn, cur) -> None:
    """v3: actor/surface/hash_version columns and the adopted history head."""
    cur.execute("PRAGMA table_info(sql_transaction_history)")
    columns = {row[1] for row in cur.fetchall()}
    if "actor" not in columns:
        cur.execute("ALTER TABLE sql_transaction_history ADD COLUMN actor TEXT")
    if "surface" not in columns:
        cur.execute("ALTER TABLE sql_transaction_history ADD COLUMN surface TEXT")
    if "hash_version" not in columns:
        cur.execute("ALTER TABLE sql_transaction_history ADD COLUMN hash_version INTEGER")

    cur.execute("SELECT COUNT(*) FROM sql_transaction_history")
    count = cur.fetchone()[0]
    cur.execute("SELECT id, row_hash FROM sql_transaction_history ORDER BY id DESC LIMIT 1")
    last = cur.fetchone()
    values = (
        ("history_head_id", str(last[0] if last else 0)),
        ("history_head_hash", last[1] if last else HISTORY_CHAIN_GENESIS),
        ("history_head_count", str(count)),
        # Adoption means rows written before this marker are trustworthy as
        # stored but not independently verifiable against an earlier head.
        ("history_head_adopted", "1" if last else "0"),
    )
    for key, value in values:
        cur.execute(
            "INSERT INTO sql_ledger_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value))


#: The one predicate for "this imported statement id is still owned": only a
#: non-voided row counts. A voided original is a closed correction pair, so its
#: id is free again and a re-import may repost it.
IMPORTED_ID_EXISTS_SQL = (
    "SELECT 1 FROM sql_transactions "
    "WHERE imported_id = ? AND is_voided = 0 LIMIT 1")

#: Partial UNIQUE index that makes the predicate a database invariant: at most
#: one LIVE row may carry a given imported_id. It is partial on is_voided too,
#: because the predicate treats a voided row as no owner (and edit_transaction
#: voids the original before inserting the corrected row that keeps its id).
IMPORTED_ID_UNIQUE_INDEX = "sql_transactions_imported_id_unique"


def _migrate_ledger_v5(conn, cur) -> None:
    """v5: make "one live owner per imported_id" a database invariant.

    The pre-check in record_transaction can race (two writers both see no
    row), so the same predicate is also enforced by a partial UNIQUE index.
    A database written before this index can already hold a duplicated id
    from that race; creating the index over it would make the ledger
    unopenable. Those rows keep their money and history; the later duplicate
    (highest id) gives up imported_id so exactly one live row owns it.
    """
    cur.execute(
        "SELECT imported_id FROM sql_transactions "
        "WHERE imported_id IS NOT NULL AND is_voided = 0 "
        "GROUP BY imported_id HAVING COUNT(*) > 1")
    duplicates = [row[0] for row in cur.fetchall()]
    for imported_id in duplicates:
        cur.execute(
            "SELECT id FROM sql_transactions WHERE imported_id = ? "
            "AND is_voided = 0 ORDER BY id", (imported_id,))
        ids = [row[0] for row in cur.fetchall()]
        for stale_id in ids[1:]:
            cur.execute(
                "UPDATE sql_transactions SET imported_id = NULL WHERE id = ?",
                (stale_id,))
            logger.warning(
                "Ledger upgrade: transaction %s gave up imported_id %r because "
                "another live row already owned it; the row itself is kept.",
                stale_id, imported_id)
    cur.execute(
        f"CREATE UNIQUE INDEX IF NOT EXISTS {IMPORTED_ID_UNIQUE_INDEX} "
        "ON sql_transactions(imported_id) "
        "WHERE imported_id IS NOT NULL AND is_voided = 0")


class GeneralLedger(PeriodLockMixin):
    def __init__(self, db_path: str, dek_hex: str, read_only: bool = False):
        if not dek_hex:
            raise ValueError("A DEK hex string is strictly required to unlock the ledger data")
        if read_only and not os.path.exists(db_path):
            raise FileNotFoundError(
                f"A read-only ledger open requires an existing database: {db_path}")

        self.db_path = db_path
        self.dek_hex = dek_hex
        self.read_only = bool(read_only)
        # One re-entrant lock owned by the ledger. Every publish/mutation of
        # the in-memory state and every public snapshot that must be coherent
        # takes it, so sync/import threads and the UI cannot observe a
        # half-applied change.
        self._state_lock = threading.RLock()
        # One in-process writer at a time: SQLite/WAL still allows a single
        # writer, so serializing here turns cross-thread write contention into
        # an orderly queue instead of SQLITE_BUSY races.
        self._write_lock = threading.RLock()
        self.accounts: Dict[str, Account] = {}
        self.transactions: List[Transaction] = []
        self.category_rules: List[CategoryRule] = []
        self.period_locks = PeriodLocks()
        self.base_currency = DEFAULT_BASE_CURRENCY  # replaced from sql_ledger_meta on load

        # Active connection/pending transactions used only for atomic sync
        # batches. Normal ledger operations continue to use short-lived
        # connections as before.
        self._active_transaction_conn = None
        self._active_transaction_pending: List[Transaction] = []
        self._active_transaction_owner: Optional[int] = None
        # The id of the most recently posted transaction, set in both normal
        # and batch postings, so callers never infer identity from list order.
        self.last_posted_id: Optional[int] = None
        self._event_clock = None      # tests may inject a fixed UTC clock

        if self.read_only:
            # The deep audit opens the live file to verify it: schema
            # creation and migrations are writes and must not run here.
            return

        self._init_db()
        self._load_from_db()

    def _connect(self):
        return open_ledger_connection(
            self.db_path, self.dek_hex,
            read_only=getattr(self, "read_only", False))

    def _history_chain_key(self) -> bytes:
        """The DEK-derived HMAC key for this ledger's audit chain."""
        return derive_history_chain_key(self.dek_hex)

    def _migrate_ledger_v4(self, conn, cur) -> None:
        """v4: key the audit chain (per-row MACs plus a keyed anchor).

        Old rows keep their public v1/v2 row hashes exactly as written; the
        migration only adds the keyed layer on top, so a pre-existing chain
        stays verifiable. Runs once, inside the migration runner's transaction.
        """
        cur.execute("PRAGMA table_info(sql_transaction_history)")
        columns = {row[1] for row in cur.fetchall()}
        if "row_mac" not in columns:
            cur.execute(
                "ALTER TABLE sql_transaction_history ADD COLUMN row_mac TEXT")

        chain_key = self._history_chain_key()
        cur.execute("SELECT COUNT(*), COUNT(row_mac) FROM sql_transaction_history")
        total_rows, keyed_rows = cur.fetchone()
        # A genuine pre-v4 chain is entirely unkeyed. A *mixture* means some
        # rows were written by the keyed code and others had their MAC erased
        # -- there is no legitimate path to that state (v4 runs exactly once),
        # so refuse instead of silently blessing a partly rewritten chain.
        if total_rows and 0 < keyed_rows < total_rows:
            raise RuntimeError(
                "The audit-chain upgrade found a mixture of keyed and unkeyed "
                "history rows, which a normal upgrade cannot produce; refusing "
                "to re-key a chain that may have been rewritten.")

        cur.execute("SELECT id, hash_version, row_hash FROM sql_transaction_history "
                    "ORDER BY id ASC")
        rows = cur.fetchall()
        anchor = HISTORY_CHAIN_ANCHOR_GENESIS
        for row_id, version, row_hash in rows:
            version = int(version or 1)
            cur.execute(
                "UPDATE sql_transaction_history SET row_mac = ? WHERE id = ?",
                (_history_row_mac(chain_key, row_id, version, row_hash), row_id))
            anchor = _history_chain_anchor(chain_key, anchor, row_id, version,
                                           row_hash)
        cur.execute(
            "INSERT INTO sql_ledger_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (HISTORY_CHAIN_ANCHOR_META_KEY, anchor))

    def _harden_file_permissions(self, path: str) -> None:
        """Best-effort: restrict a sensitive file to owner read/write only."""
        try:
            if os.path.exists(path):
                os.chmod(path, 0o600)
        except OSError:
            pass

    def _init_db(self):
        conn, cur = self._connect()
        try:
            # --- NEW: Enable WAL mode so readers (audit.py) don't block writers (ledger.py) ---
            cur.execute("PRAGMA journal_mode = WAL;")

            cur.execute("CREATE TABLE IF NOT EXISTS sql_accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, account_type TEXT, report_line TEXT, currency TEXT)")

            cur.execute("CREATE TABLE IF NOT EXISTS sql_transactions ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "date TEXT, description TEXT, imported_id TEXT, "
                    "reconciled INTEGER DEFAULT 0, "
                    "is_voided INTEGER DEFAULT 0, "
                    "reversed_by_tx_id INTEGER, "
                    "reverses_tx_id INTEGER, "
                    "change_reason TEXT)")

            cur.execute("CREATE TABLE IF NOT EXISTS sql_transaction_lines (id INTEGER PRIMARY KEY AUTOINCREMENT, tx_id INTEGER, account_name TEXT, dr TEXT, cr TEXT, currency TEXT, orig_dr TEXT, orig_cr TEXT, fx_rate TEXT, fx_rate_date TEXT, fx_rate_source TEXT, FOREIGN KEY(tx_id) REFERENCES sql_transactions(id))")
            cur.execute("CREATE TABLE IF NOT EXISTS sql_category_rules (id INTEGER PRIMARY KEY AUTOINCREMENT, keyword TEXT, category TEXT, case_sensitive INTEGER DEFAULT 0, enabled INTEGER DEFAULT 1)")

            # ===================================================================
            # BUDGET ENGINE (ZBB + Envelope)
            # ===================================================================
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_budget_envelopes ("
                "category_name      TEXT PRIMARY KEY, "
                "linked_coa_account TEXT, "
                "rollover_policy    TEXT NOT NULL DEFAULT 'carry_forward', "
                "is_active          INTEGER NOT NULL DEFAULT 1)"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_budget_income_plan ("
                "month           TEXT PRIMARY KEY, "
                "expected_amount TEXT NOT NULL, "
                "income_source   TEXT NOT NULL DEFAULT 'last_month', "
                "derived_amount  TEXT, "
                "created_at      TEXT NOT NULL, "
                "updated_at      TEXT NOT NULL)"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_budget_ledger ("
                "id            INTEGER PRIMARY KEY AUTOINCREMENT, "
                "month         TEXT NOT NULL, "
                "category_name TEXT NOT NULL, "
                "event_type    TEXT NOT NULL, "
                "amount        TEXT NOT NULL, "
                "related_id    INTEGER, "
                "note          TEXT, "
                "created_at    TEXT NOT NULL)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_budget_ledger_category_month "
                "ON sql_budget_ledger (category_name, month)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_budget_ledger_month "
                "ON sql_budget_ledger (month)"
            )
            # Period locks: one row per account = the date it is locked
            # through (inclusive). The log is append-only so every lock and
            # every reopen (a control override) leaves a trail.
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_period_locks ("
                "account_name TEXT PRIMARY KEY, "
                "locked_through TEXT NOT NULL, "
                "updated_at TEXT)"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_period_lock_log ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "account_name TEXT NOT NULL, "
                "action TEXT NOT NULL, "
                "previous_through TEXT, "
                "new_through TEXT, "
                "logged_at TEXT)"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_statement_balances ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "account_name TEXT, "
                "date TEXT, "
                "balance TEXT, "
                "source TEXT, "
                "recorded_at TEXT)"
            )

            # --- Merchant Memory / learned categorization ---
            # Draft rows are staging only: written when a merchant is first
            # normalized, promoted (copied into sql_merchant_pattern, then
            # deleted) on confirm/reconcile, and simply orphaned -- never
            # cleaned up here -- if the transaction is voided/edited first.
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_merchant_draft ("
                "tx_id INTEGER NOT NULL, "
                "line_id INTEGER NOT NULL, "
                "raw_string TEXT, "
                "merchant_key TEXT, "
                "merchant_display TEXT, "
                "category_suggested TEXT, "
                "created_at TEXT, "
                "PRIMARY KEY (tx_id, line_id))"
            )

            # One row per (merchant_key, category). count_total for the
            # confidence formula is deliberately NOT a column here -- it's
            # SUM(occurrences) across all rows sharing a merchant_key,
            # computed at query time so it can never drift from the raw
            # per-category counts. rating is 'green' or 'yellow' only --
            # 'red' never gets stored: it deletes the row and writes to
            # sql_merchant_blacklist instead (see reject_pattern()).
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_merchant_pattern ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "merchant_key TEXT NOT NULL, "
                "merchant_display TEXT NOT NULL, "
                "category TEXT NOT NULL, "
                "occurrences INTEGER NOT NULL DEFAULT 0, "
                "rating TEXT NOT NULL DEFAULT 'yellow', "
                "first_seen_at TEXT, "
                "last_seen_at TEXT, "
                "promoted_rule_id INTEGER, "
                "UNIQUE(merchant_key, category))"
            )

            # Keyed on (merchant_key, category), never merchant alone --
            # blacklisting one category for a merchant must never suppress
            # a different category for that same merchant.
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_merchant_blacklist ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "merchant_key TEXT NOT NULL, "
                "category TEXT NOT NULL, "
                "blacklisted_at TEXT, "
                "UNIQUE(merchant_key, category))"
            )

            # --- Recurring Charges ---
            # Deliberately separate from the Merchant Memory tables
            # above, and deliberately shaped like them. See the
            # "Recurring Charges" section in GeneralLedger for why
            # they cannot be shared: sql_merchant_pattern is keyed
            # UNIQUE(merchant_key, category) and its confidence
            # denominator is SUM(occurrences) per merchant_key, so
            # folding recurring rows into it would both lose multiple
            # cadences for one merchant AND silently corrupt the
            # merchant-memory confidence score.
            #
            # Staged hypotheses, awaiting a human. One row per
            # (merchant, category, interval).
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_recurring_draft ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "merchant_key TEXT NOT NULL, "
                "merchant_display TEXT NOT NULL, "
                "category TEXT NOT NULL, "
                "interval TEXT NOT NULL, "
                "expected_amount TEXT NOT NULL, "
                "amount_variance TEXT NOT NULL, "
                "expected_next_date TEXT, "
                "occurrences INTEGER NOT NULL DEFAULT 0, "
                "interval_regularity REAL NOT NULL DEFAULT 0.0, "
                "evidence_dates TEXT, "
                "created_at TEXT, "
                "UNIQUE(merchant_key, category, interval))"
            )

            # Confirmed patterns -- the record consumers read. rating is
            # 'green' or 'yellow' only; 'red' never gets stored (it
            # deletes the row and writes to sql_recurring_blacklist
            # instead, see reject_recurring).
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_recurring_pattern ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "merchant_key TEXT NOT NULL, "
                "merchant_display TEXT NOT NULL, "
                "category TEXT NOT NULL, "
                "interval TEXT NOT NULL, "
                "expected_amount TEXT NOT NULL, "
                "amount_variance TEXT NOT NULL, "
                "expected_next_date TEXT, "
                "occurrences INTEGER NOT NULL DEFAULT 0, "
                "interval_regularity REAL NOT NULL DEFAULT 0.0, "
                "rating TEXT NOT NULL DEFAULT 'yellow', "
                "user_declared INTEGER NOT NULL DEFAULT 0, "
                "source TEXT NOT NULL DEFAULT 'auto_detected', "
                "first_seen_at TEXT, "
                "last_seen_at TEXT, "
                "created_at TEXT, "
                "updated_at TEXT, "
                "UNIQUE(merchant_key, category, interval))"
            )

            # False-positive suppression, keyed on the same triple as
            # the pattern table so dismissing one cadence for a
            # merchant never suppresses a different cadence for that
            # same merchant. Always individually reversible.
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_recurring_blacklist ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "merchant_key TEXT NOT NULL, "
                "category TEXT NOT NULL, "
                "interval TEXT NOT NULL, "
                "blacklisted_at TEXT, "
                "UNIQUE(merchant_key, category, interval))"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_transaction_history ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "tx_id INTEGER, "
                "change_type TEXT, "
                "changed_at TEXT, "
                "date TEXT, "
                "description TEXT, "
                "lines_json TEXT, "
                "change_reason TEXT, "
                "prev_hash TEXT, "   # NEW: Hash of the previous row
                "row_hash TEXT)"     # NEW: Hash of this row
            )

            cur.execute(
                "CREATE TABLE IF NOT EXISTS tax_profile ("
                "section_name TEXT PRIMARY KEY, "
                "data_json TEXT NOT NULL, "
                "updated_at TEXT)"
            )
            # ===================================================================
            # MULTI-CURRENCY
            # ===================================================================
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_ledger_meta ("
                "key TEXT PRIMARY KEY, "
                "value TEXT)"
            )
            cur.execute(
                "INSERT OR IGNORE INTO sql_ledger_meta (key, value) VALUES ('base_currency', ?)",
                (DEFAULT_BASE_CURRENCY,),
            )
            # Reference data only. Every posted line stores the rate it used,
            # so editing or deleting a row here never changes posted history.
            cur.execute(
                "CREATE TABLE IF NOT EXISTS sql_fx_rates ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "rate_date TEXT NOT NULL, "
                "from_currency TEXT NOT NULL, "
                "to_currency TEXT NOT NULL, "
                "rate TEXT NOT NULL, "
                "source TEXT NOT NULL DEFAULT 'manual', "
                "recorded_at TEXT, "
                "UNIQUE(rate_date, from_currency, to_currency))"
            )

            cur.execute("PRAGMA table_info(sql_transactions)")
            columns = [info[1] for info in cur.fetchall()]

            if "is_voided" not in columns:
                cur.execute("ALTER TABLE sql_transactions ADD COLUMN is_voided INTEGER DEFAULT 0")
            if "reversed_by_tx_id" not in columns:
                cur.execute("ALTER TABLE sql_transactions ADD COLUMN reversed_by_tx_id INTEGER")
            if "reverses_tx_id" not in columns:
                cur.execute("ALTER TABLE sql_transactions ADD COLUMN reverses_tx_id INTEGER")
            if "change_reason" not in columns:
                cur.execute("ALTER TABLE sql_transactions ADD COLUMN change_reason TEXT")

            # Column additions for the recurring tables, for databases
            # created before they existed. Same IF NOT EXISTS + ALTER
            # idiom as sql_transactions above.
            for _table, _columns in (
                ("sql_recurring_draft", {"evidence_dates": "TEXT"}),
                ("sql_recurring_pattern", {
                    "interval_regularity": "REAL NOT NULL DEFAULT 0.0",
                    "user_declared": "INTEGER NOT NULL DEFAULT 0",
                    "source": "TEXT NOT NULL DEFAULT 'auto_detected'",
                    "updated_at": "TEXT",
                }),
                # Multi-currency columns, for databases created before they existed.
                ("sql_accounts", {"currency": "TEXT"}),
                ("sql_transaction_lines", {
                    "currency": "TEXT",
                    "orig_dr": "TEXT",
                    "orig_cr": "TEXT",
                    "fx_rate": "TEXT",
                    "fx_rate_date": "TEXT",
                    "fx_rate_source": "TEXT",
                }),
            ):
                cur.execute(f"PRAGMA table_info({_table})")
                _existing = {info[1] for info in cur.fetchall()}
                for _col, _ddl in _columns.items():
                    if _col not in _existing:
                        cur.execute(f"ALTER TABLE {_table} ADD COLUMN {_col} {_ddl}")

            conn.commit()
        finally:
            conn.close()
        from schema_migrations import Migration, run_migrations
        run_migrations(
            self, "ledger",
            [Migration(2, "account labels and account event log", _migrate_ledger_v2),
             Migration(3, "transaction history actor, surface and head", _migrate_ledger_v3),
             Migration(4, "keyed audit chain (row MACs and anchor)", self._migrate_ledger_v4),
             Migration(5, "one live owner per imported statement id", _migrate_ledger_v5)],
            _ledger_has_user_data,
        )
        self._harden_file_permissions(self.db_path)

    def _load_from_db(self):
        # Reloading replaces every in-memory list: readers must either see the
        # old consistent state or the new one, never the half-built model.
        with _state_guard(self):
            self._load_from_db_locked()

    def _load_from_db_locked(self):
        self.accounts = {}
        self.transactions = []
        self.category_rules = []

        conn, cur = self._connect()
        try:
            cur.execute("SELECT value FROM sql_ledger_meta WHERE key = 'base_currency'")
            _meta = cur.fetchone()
            self.base_currency = _meta[0] if _meta and _meta[0] else DEFAULT_BASE_CURRENCY

            cur.execute("SELECT id, name, account_type, report_line, currency, label FROM sql_accounts")
            rows = cur.fetchall()

            if not rows:
                seeds = [
                    ("Checking Account",      "Asset",     "Cash and Cash Equivalents"),
                    ("Salary Income",         "Revenue",   "Other Operating Revenue"),
                    ("Groceries",             "Expense",   "Other Operating Expenses"),
                    ("Uncategorized Expense", "Expense",   None),
                    ("Uncategorized Income",  "Revenue",   None),
                    ("Credit Card",           "Liability", "Credit Cards"),
                ]
                _begin_write(cur)
                for name, acc_type, report_line in seeds:
                    self._insert_account(cur, name, acc_type, report_line, None,
                                         "system", "seed")
                conn.commit()
                cur.execute("SELECT id, name, account_type, report_line, currency, label FROM sql_accounts")
                rows = cur.fetchall()

            for account_id, name, acc_type, report_line, acc_currency, label in rows:
                # Persisted rows are trusted as stored: the hardcoded report
                # line table can rename or move a line between releases, and
                # re-validating here would make the whole database unopenable.
                # Keep the raw line (so it round-trips), log the drift, and let
                # Account.subcategory treat it as unclassified.
                if report_line is not None and REPORT_LINE_TO_TYPE.get(report_line) != acc_type:
                    logger.warning(
                        "Account %r has persisted report line %r that does not match "
                        "account type %r in this build; treating it as unclassified.",
                        name, report_line, acc_type)
                # NULL currency means "follows the base currency".
                account = Account(
                    name, acc_type, report_line,
                    currency=acc_currency or self.base_currency,
                    id=account_id, label=label, validate_report_line=False)
                # Accounts created by this ledger share its state lock so
                # Account.get_balance() is a coherent read too.
                account._state_lock = self._state_lock
                self.accounts[name] = account

            # Load EVERY transaction, voided or not -- the ledger is
            # append-only, and void_transaction() corrects a mistake by
            # posting an explicit reversal entry, not by making the
            # original disappear. Excluding is_voided=1 rows here would
            # mean only the reversal counts, leaving every voided
            # transaction's accounts off by double the original amount
            # (the bug this fixes). is_voided/reversed_by_tx_id/
            # reverses_tx_id are still carried on the Transaction object
            # for a UI to display a voided entry distinctly if it wants
            # to -- they just no longer gate which rows count.
            cur.execute(
                "SELECT id, date, description, imported_id, reconciled, change_reason, "
                "is_voided, reversed_by_tx_id, reverses_tx_id FROM sql_transactions ORDER BY date"
            )
            for tx_id, date, desc, imp_id, rec, change_reason, is_voided, reversed_by, reverses in cur.fetchall():
                cur.execute(self._LINE_SELECT_SQL, (tx_id,))
                lines = [self._line_from_row(r) for r in cur.fetchall()]
                tx = Transaction(tx_id, date, desc, lines, imp_id, bool(rec), change_reason,
                                  is_voided=bool(is_voided), reversed_by_tx_id=reversed_by, reverses_tx_id=reverses)
                self._apply_transaction_to_accounts(tx)
                self.transactions.append(tx)

            cur.execute("SELECT id, keyword, category, case_sensitive, enabled FROM sql_category_rules ORDER BY id")
            for rid, kw, cat, cs, en in cur.fetchall():
                self.category_rules.append(CategoryRule(rid, kw, cat, bool(cs), bool(en)))

            cur.execute("SELECT account_name, locked_through FROM sql_period_locks")
            self.period_locks = PeriodLocks(dict(cur.fetchall()))
        finally:
            conn.close()

    def _imported_id_exists(self, imported_id):
        """Return True if imported_id is still owned by a non-voided row.

        Both branches use the same predicate (IMPORTED_ID_EXISTS_SQL): a voided
        original no longer owns its statement id, so re-importing the statement
        after a void is allowed. During an atomic sync batch, the query runs on
        the active transaction connection so ids inserted earlier in the same
        uncommitted batch are visible.
        """
        if not imported_id:
            return False

        active_conn = getattr(self, "_active_transaction_conn", None)
        if active_conn is not None:
            violation = self._batch_owner_violation()
            if violation:
                raise RuntimeError(violation)
            row = active_conn.execute(
                IMPORTED_ID_EXISTS_SQL, (imported_id,)).fetchone()
            return row is not None

        conn, cur = self._connect()
        try:
            cur.execute(IMPORTED_ID_EXISTS_SQL, (imported_id,))
            return cur.fetchone() is not None
        finally:
            conn.close()

    @staticmethod
    def _is_imported_id_conflict(exc: BaseException) -> bool:
        """True for the unique-index error the imported_id race produces."""
        return (isinstance(exc, sqlite3.IntegrityError)
                and "imported_id" in str(exc).lower())

    def begin_transaction(self) -> None:
        """Begin an atomic database transaction for a sync batch."""
        if self._active_transaction_conn is not None:
            raise RuntimeError("A ledger transaction is already active.")

        conn, cur = self._connect()
        try:
            cur.execute("BEGIN")
        except Exception:
            conn.close()
            raise

        self._active_transaction_conn = conn
        self._active_transaction_pending = []
        self._active_transaction_owner = threading.get_ident()

    def commit_transaction(self) -> None:
        """Commit the active batch and then publish its in-memory state.

        The database commit is the point of no return: once it succeeds the
        rows are durable. Publishing them to the in-memory accounts/transactions
        is a display step and must never turn a committed batch into a reported
        failure. If publishing raises, in-memory state is reloaded from disk and
        the call returns normally -- "committed but not displayed" -- instead of
        attempting a rollback that can no longer undo anything.
        """
        conn = self._active_transaction_conn
        if conn is None:
            raise RuntimeError("No ledger transaction is active.")
        if self._active_transaction_owner != threading.get_ident():
            raise RuntimeError("Only the owning thread may commit this ledger transaction.")

        pending = self._active_transaction_pending
        try:
            conn.commit()
        except Exception:
            # Nothing became durable: roll the batch back and discard it.
            try:
                conn.rollback()
            finally:
                self._active_transaction_conn = None
                self._active_transaction_pending = []
                self._active_transaction_owner = None
                conn.close()
            raise

        # The batch is durable from here on. Close the batch connection and
        # clear the batch before publishing so the in-memory step cannot see or
        # mutate batch state.
        last_posted_id = self.last_posted_id
        self._active_transaction_conn = None
        self._active_transaction_pending = []
        self._active_transaction_owner = None
        conn.close()

        try:
            with _state_guard(self):
                for tx in pending:
                    self._apply_transaction_to_accounts(tx)
                    self.transactions.append(tx)
        except Exception as e:
            # A publish failure is a display problem, not a commit failure:
            # resynchronize memory from the durable rows. last_posted_id names
            # the last row persisted by _persist_transaction() and must survive
            # the reload so callers can still find the batch's final row.
            logger.error(
                "Ledger batch committed but its in-memory publish failed (%s); "
                "reloading ledger state from the database. The rows are committed.",
                e,
            )
            try:
                self._load_from_db()
            finally:
                self.last_posted_id = last_posted_id

    def rollback_transaction(self) -> None:
        """Roll back the active batch and discard all pending state."""
        conn = self._active_transaction_conn
        if conn is None:
            return
        if self._active_transaction_owner != threading.get_ident():
            raise RuntimeError("Only the owning thread may roll back this ledger transaction.")

        try:
            conn.rollback()
        finally:
            self._active_transaction_conn = None
            self._active_transaction_pending = []
            self._active_transaction_owner = None
            conn.close()

    @contextmanager
    def batch(self):
        """Run a group of ledger and sub-ledger writes as one transaction.

        Use inside the owning thread:

            with ledger.batch():
                ledger.record_transaction(...)
                conn = ledger.require_batch_connection()
                ...lot writes on conn...

        Every write commits together, or none does.
        """
        self.begin_transaction()
        try:
            yield self
        except Exception:
            self.rollback_transaction()
            raise
        else:
            self.commit_transaction()

    @property
    def active_connection(self):
        """The connection of the active batch, or None when no batch is open."""
        return self._active_transaction_conn

    def _batch_owner_violation(self) -> Optional[str]:
        """Why the calling thread may not touch the active batch, or None.

        The batch connection belongs to the thread that opened it (SQLite
        connections are thread-affine). Every write path checks this first so a
        foreign thread gets one clear refusal instead of a raw sqlite
        ProgrammingError -- or, for an in-memory-only post, silently joining the
        batch's pending list.
        """
        if self._active_transaction_conn is None:
            return None
        if self._active_transaction_owner != threading.get_ident():
            return "The ledger batch is owned by another thread."
        return None

    def require_batch_connection(self):
        """The active batch connection, refusing when absent or owned elsewhere.

        Sub-ledgers (investment/crypto) use this to write their lot rows on the
        same connection as the ledger post, so one commit covers both.
        """
        conn = self._active_transaction_conn
        if conn is None:
            raise RuntimeError("No ledger batch is active.")
        violation = self._batch_owner_violation()
        if violation:
            raise RuntimeError(violation)
        return conn

    def _apply_transaction_to_accounts(self, tx: Transaction):
        for line in tx.lines:
            self.accounts[line.account_name].add_entry(
                tx.date, tx.description, line.dr, line.cr, line.native_dr, line.native_cr
            )

    def create_account(self, name: str, acc_type: str, report_line: Optional[str] = None,
                       currency: Optional[str] = None, actor: str = "local user",
                       surface: str = "unknown") -> Tuple[bool, str]:
        """Create an account and write one create event."""
        name = (name or "").strip()
        if not name:
            return False, "Account name cannot be empty."
        if name in self.accounts:
            return False, "Account already exists."
        lowered = name.lower()
        for existing in self.accounts.values():
            if (existing.name.lower() == lowered
                    or (existing.label or "").lower() == lowered):
                return False, (
                    f"The name '{name}' is still in use — it is shown as "
                    f"'{existing.display_label}'.")
        try:
            code = normalize_currency(currency) if currency else self.base_currency
            Account(name, acc_type, report_line, currency=code)  # validates the pair
        except ValueError as e:
            return False, str(e)
        stored_currency = None if code == self.base_currency else code
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            _inserted, account_id = self._insert_account(
                cur, name, acc_type, report_line, stored_currency, actor, surface)
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        with _state_guard(self):
            account = Account(name, acc_type, report_line,
                              currency=code, id=account_id, label=None)
            account._state_lock = self._state_lock
            self.accounts[name] = account
        return True, f"Account '{name}' created."

    def _insert_account(self, cur, name, acc_type, report_line, stored_currency,
                        actor, surface):
        """Insert one account row and its create event on the caller's cursor."""
        cur.execute(
            "INSERT INTO sql_accounts (name, account_type, report_line, currency) "
            "VALUES (?, ?, ?, ?)",
            (name, acc_type, report_line, stored_currency))
        account_id = cur.lastrowid
        _append_account_event(cur, account_id, name, "create", None, None,
                              acc_type, self._event_time(), actor, surface, None)
        return True, account_id

    def _event_time(self) -> str:
        """UTC, with an explicit offset. Tests may inject a fixed clock."""
        clock = getattr(self, "_event_clock", None)
        moment = clock() if callable(clock) else datetime.now(timezone.utc)
        return moment.astimezone(timezone.utc).isoformat(timespec="seconds")

    def set_account_label(self, stored_name: str, label: Optional[str],
                          actor: str = "local user",
                          surface: str = "unknown") -> Tuple[bool, str]:
        """Set the display label. The stored name and every reference stay put."""
        account = self.accounts.get(stored_name)
        if account is None:
            return False, "Account does not exist."
        new_label = (label or "").strip()
        old_label = account.label or ""
        if new_label == old_label:
            return True, "No changes made."
        lowered = new_label.lower()
        for other in self.accounts.values():
            if other is account:
                continue
            if (other.name.lower() == lowered
                    or (other.label or "").lower() == lowered):
                return False, (
                    f"The name '{new_label}' is still in use — it is shown as "
                    f"'{other.display_label}'.")
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            cur.execute("UPDATE sql_accounts SET label = ? WHERE name = ?",
                        (new_label or None, stored_name))
            _append_account_event(
                cur, account.id, stored_name, "rename", "label",
                account.display_label, new_label or None, self._event_time(),
                actor, surface, None)
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        with _state_guard(self):
            account.label = new_label or None
        return True, "Account label updated."

    def account_display_label(self, stored_name: str) -> str:
        account = self.accounts.get(stored_name)
        return account.display_label if account is not None else stored_name

    def resolve_account_name(self, name: str) -> Tuple[Optional[str], List[str]]:
        """Resolve an import/sync-supplied name to exactly one stored account.

        Ladder: exact stored name, case-insensitive stored name, unique label.
        Returns (stored_name, []) on success, or (None, candidates) when the
        name is ambiguous; an unknown name returns (None, []).
        """
        if not name:
            return None, []
        if name in self.accounts:
            return name, []
        lowered = name.lower()
        matches = [acc.name for acc in self.accounts.values()
                   if acc.name.lower() == lowered]
        if len(matches) == 1:
            return matches[0], []
        if len(matches) > 1:
            return None, sorted(matches)
        label_matches = [acc.name for acc in self.accounts.values()
                         if (acc.label or "").lower() == lowered]
        if len(label_matches) == 1:
            return label_matches[0], []
        return None, sorted(label_matches)

    _ACCOUNT_REFERENCES = (
        ("sql_transaction_lines", "account_name", "It is used by posted transactions."),
        ("sql_period_locks", "account_name", "Its periods are locked."),
        ("sql_period_lock_log", "account_name", "Its periods are locked."),
        ("sql_budget_envelopes", "category_name", "It is linked to a budget envelope."),
        ("sql_budget_envelopes", "linked_coa_account", "It is linked to a budget envelope."),
        ("sql_budget_ledger", "category_name", "It has budget history."),
        ("sql_category_rules", "category", "A category rule uses it."),
        ("sql_statement_balances", "account_name", "Reconciliation checkpoints use it."),
        ("sql_merchant_draft", "category_suggested", "Merchant memory uses it."),
        ("sql_merchant_pattern", "category", "Merchant memory uses it."),
        ("sql_merchant_blacklist", "category", "Merchant memory uses it."),
        ("sql_recurring_draft", "category", "Recurring rules use it."),
        ("sql_recurring_pattern", "category", "Recurring rules use it."),
        ("sql_recurring_blacklist", "category", "Recurring rules use it."),
        ("sql_investment_holdings", "account_name", "An investment holding uses it."),
        ("sql_crypto_holdings", "account_name", "A crypto holding uses it."),
    )

    def _account_in_use(self, stored_name: str) -> List[str]:
        """Every reason this account cannot be retyped or deleted, one per table."""
        reasons: List[str] = []
        conn, cur = self._connect()
        try:
            cur.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            tables = {row[0] for row in cur.fetchall()}
            for table, column, message in self._ACCOUNT_REFERENCES:
                if table not in tables:
                    continue
                cur.execute(
                    f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1",
                    (stored_name,))
                if cur.fetchone() and message not in reasons:
                    reasons.append(message)
            if "tax_profile" in tables:
                cur.execute("SELECT data_json FROM tax_profile")
                for (data_json,) in cur.fetchall():
                    if self._tax_map_uses(data_json, stored_name):
                        if "The tax profile maps it." not in reasons:
                            reasons.append("The tax profile maps it.")
                        break
        finally:
            conn.close()
        return reasons

    @staticmethod
    def _tax_map_uses(data_json, stored_name: str) -> bool:
        try:
            data = json.loads(data_json)
        except (TypeError, ValueError):
            return False
        category_map = data.get("category_map") or {}
        for entries in category_map.values():
            if isinstance(entries, str):
                if entries == stored_name:
                    return True
                continue
            for entry in entries or []:
                if isinstance(entry, dict):
                    if entry.get("account") == stored_name:
                        return True
                elif entry == stored_name:
                    return True
        return False

    def change_account_type(self, stored_name: str, new_type: str,
                            actor: str = "local user",
                            surface: str = "unknown") -> Tuple[bool, str]:
        """Change the type of an unused account; validate and record the change."""
        account = self.accounts.get(stored_name)
        if account is None:
            return False, "Account does not exist."
        if new_type not in Account.NORMAL_BALANCES:
            return False, "Invalid account type."
        if new_type == account.account_type:
            return True, "No changes made."
        blockers = self._account_in_use(stored_name)
        if blockers:
            return False, (f"Cannot change the type of '{account.display_label}': "
                           + " ".join(blockers))
        cleared = (account.report_line is not None
                   and REPORT_LINE_TO_TYPE.get(account.report_line) != new_type)
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            cur.execute("UPDATE sql_accounts SET account_type = ? WHERE name = ?",
                        (new_type, stored_name))
            if cleared:
                cur.execute("UPDATE sql_accounts SET report_line = NULL WHERE name = ?",
                            (stored_name,))
            changed_at = self._event_time()
            _append_account_event(cur, account.id, stored_name, "type", "type",
                                  account.account_type, new_type, changed_at,
                                  actor, surface, None)
            if cleared:
                _append_account_event(
                    cur, account.id, stored_name, "report_line", "report_line",
                    account.report_line, None, changed_at, actor, surface,
                    "cleared by the type change")
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        account.account_type = new_type
        if cleared:
            account.report_line = None
        message = "Account type updated."
        if cleared:
            message += (" Its report line was cleared since it no longer applies "
                        "under the new type.")
        return True, message

    def update_account_details(self, stored_name: str, label: Optional[str],
                               new_type: str, currency: Optional[str],
                               actor: str = "local user",
                               surface: str = "unknown") -> Tuple[bool, str]:
        """Label, type and currency in one cursor and one commit.

        A refusal anywhere changes nothing. Each changed field writes its own
        event in the same transaction.
        """
        account = self.accounts.get(stored_name)
        if account is None:
            return False, "Account does not exist."
        if new_type not in Account.NORMAL_BALANCES:
            return False, "Invalid account type."
        new_label = (label or "").strip()
        try:
            code = normalize_currency(currency) if currency else account.currency
        except ValueError as e:
            return False, str(e)

        label_changed = new_label != (account.label or "")
        type_changed = new_type != account.account_type
        currency_changed = code != account.currency

        if not (label_changed or type_changed or currency_changed):
            return True, "No changes made."

        if label_changed:
            lowered = new_label.lower()
            for other in self.accounts.values():
                if other is account:
                    continue
                if (other.name.lower() == lowered
                        or (other.label or "").lower() == lowered):
                    return False, (
                        f"The name '{new_label}' is still in use — it is shown as "
                        f"'{other.display_label}'.")
        if type_changed:
            blockers = self._account_in_use(stored_name)
            if blockers:
                return False, (f"Cannot change the type of '{account.display_label}': "
                               + " ".join(blockers))
        if currency_changed:
            if account.entries:
                return False, (
                    "Can't change the currency of an account that already has "
                    "transactions.")
            if code != self.base_currency and new_type not in ("Asset", "Liability"):
                return False, "Only Asset and Liability accounts can hold a foreign currency."

        cleared = (type_changed and account.report_line is not None
                   and REPORT_LINE_TO_TYPE.get(account.report_line) != new_type)
        stored_currency = None if code == self.base_currency else code
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            if label_changed:
                cur.execute("UPDATE sql_accounts SET label = ? WHERE name = ?",
                            (new_label or None, stored_name))
            if type_changed:
                cur.execute("UPDATE sql_accounts SET account_type = ? WHERE name = ?",
                            (new_type, stored_name))
            if cleared:
                cur.execute("UPDATE sql_accounts SET report_line = NULL WHERE name = ?",
                            (stored_name,))
            if currency_changed:
                cur.execute("UPDATE sql_accounts SET currency = ? WHERE name = ?",
                            (stored_currency, stored_name))
            changed_at = self._event_time()
            if label_changed:
                _append_account_event(
                    cur, account.id, stored_name, "rename", "label",
                    account.display_label, new_label or None, changed_at,
                    actor, surface, None)
            if type_changed:
                _append_account_event(
                    cur, account.id, stored_name, "type", "type",
                    account.account_type, new_type, changed_at, actor, surface, None)
            if cleared:
                _append_account_event(
                    cur, account.id, stored_name, "report_line", "report_line",
                    account.report_line, None, changed_at, actor, surface,
                    "cleared by the type change")
            if currency_changed:
                _append_account_event(
                    cur, account.id, stored_name, "currency", "currency",
                    account.currency, code, changed_at, actor, surface, None)
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        with _state_guard(self):
            if label_changed:
                account.label = new_label or None
            if type_changed:
                account.account_type = new_type
            if cleared:
                account.report_line = None
            if currency_changed:
                account.currency = code
        message = "Account updated."
        if cleared:
            message += (" Its report line was cleared since it no longer applies "
                        "under the new type.")
        return True, message

    def delete_account(self, name: str, actor: str = "local user",
                       surface: str = "unknown") -> Tuple[bool, str]:
        """Delete an account nothing references; the event log keeps its history."""
        account = self.accounts.get(name)
        if account is None:
            return False, "Account does not exist."
        blockers = self._account_in_use(name)
        if blockers:
            return False, (f"Cannot delete '{account.display_label}': "
                           + " ".join(blockers))
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            _append_account_event(cur, account.id, name, "delete", None, None,
                                  None, self._event_time(), actor, surface, None)
            cur.execute("DELETE FROM sql_accounts WHERE name = ?", (name,))
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        with _state_guard(self):
            del self.accounts[name]
        self.period_locks.set(name, None)
        return True, f"Account '{name}' deleted."

    def get_valid_report_lines(self, account_type: str) -> List[str]:
        """Report lines valid for a given account_type -- for populating a dropdown."""
        return list(VALID_REPORT_LINES_BY_TYPE.get(account_type, []))

    def set_account_report_line(self, name: str, report_line: Optional[str],
                                actor: str = "local user",
                                surface: str = "unknown") -> Tuple[bool, str]:
        """
        Set or clear an account's report_line. Separate from
        update_account_details (which handles label, type and currency) since
        this is a narrower, more frequent edit -- classifying an account
        doesn't require touching its name or type.
        """
        if name not in self.accounts:
            return False, "Account does not exist."
        acc = self.accounts[name]
        if report_line is not None and REPORT_LINE_TO_TYPE.get(report_line) != acc.account_type:
            return False, f"'{report_line}' is not a valid report line for account type '{acc.account_type}'."
        if report_line == acc.report_line:
            return True, "No changes made."
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            cur.execute("UPDATE sql_accounts SET report_line = ? WHERE name = ?", (report_line, name))
            _append_account_event(
                cur, acc.id, name, "report_line", "report_line",
                acc.report_line, report_line, self._event_time(), actor, surface,
                None)
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        acc.report_line = report_line
        return True, "Report line updated."

    @_locked_read
    def get_account_hierarchy(self, name: str) -> Optional[Dict[str, Optional[str]]]:
        """The account_type / subcategory / report_line breakdown for one account."""
        acc = self.accounts.get(name)
        if not acc:
            return None
        return {"account_type": acc.account_type, "subcategory": acc.subcategory, "report_line": acc.report_line}

    @_locked_read
    def get_accounts_grouped_for_report(self) -> Dict[str, Dict[Optional[str], List[str]]]:
        """
        Every account nested account_type -> subcategory -> [account
        names], sorted at each level. Accounts with no report_line set
        land under the `None` key rather than a fake "Uncategorized"
        label -- the renderer decides whether that means a flat listing,
        a literal "Uncategorized" heading, or something else; this layer
        just tells you which accounts have a real subcategory and which
        don't.
        """
        grouped: Dict[str, Dict[Optional[str], Dict[Optional[str], List[str]]]] = {}
        for acc in self.accounts.values():
            subcat = acc.subcategory                       # None if no report_line
            rl = acc.report_line                           # None if no report_line
            by_sub = grouped.setdefault(acc.account_type, {})
            by_rl = by_sub.setdefault(subcat, {})
            by_rl.setdefault(rl, []).append(acc.name)

        # Sort account names at the leaf. Sorting the dict keys is left
        # to the renderer, because the correct display order (Assets /
        # Liabilities / Equity, and Unclassified-last within a section)
        # is a presentation concern, not a data concern.
        for by_sub in grouped.values():
            for by_rl in by_sub.values():
                for names in by_rl.values():
                    names.sort()

        return grouped

    def record_transaction(self, date: str, description: str, lines_data: List[Tuple[str, Any, Any]], imported_id: Optional[str] = None, persist: bool = True, actor: str = "local user", surface: str = "unknown") -> Tuple[bool, str]:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            msg = "Invalid date format. Use YYYY-MM-DD."
            logger.warning(f"Ledger rejected transaction '{description}': {msg}")
            return False, msg

        if len(lines_data) < 2:
            msg = "A transaction must contain at least two lines."
            logger.warning(f"Ledger rejected transaction '{description}': {msg}")
            return False, msg

        try:
            lines = []
            for acc, dr, cr, *_rest in lines_data:
                # Optional 4th element: FxInfo for a line posted to a foreign-currency account.
                lines.append(TransactionLine(acc, money(dr), money(cr), fx=_rest[0] if _rest else None))
            for line in lines:
                if not line.dr.is_finite() or not line.cr.is_finite():
                    raise ValueError(f"non-finite amount on account '{line.account_name}'")
        except (InvalidOperation, ValueError, TypeError) as e:
            # Previously uncaught here -- a garbage amount string raised
            # InvalidOperation at parse time, but NaN/Infinity are
            # different: they parse into a valid Decimal successfully and
            # only blow up LATER on the first comparison (line.dr < ZERO
            # below), which is a much nastier failure mode since the
            # traceback points at an unrelated line, not the bad input.
            # The explicit is_finite() check above catches both cases
            # here, in one place, before either can happen.
            msg = f"Invalid amount: {e}"
            logger.warning(f"Ledger rejected transaction '{description}': {msg}")
            return False, msg

        for line in lines:
            if line.dr < ZERO or line.cr < ZERO:
                msg = "Negative debits or credits are not allowed."
                logger.warning(f"Ledger rejected transaction '{description}': {msg}")
                return False, msg
            if line.dr > ZERO and line.cr > ZERO:
                msg = "A transaction line cannot contain both a debit and a credit."
                logger.warning(f"Ledger rejected transaction '{description}': {msg}")
                return False, msg
            if line.dr == ZERO and line.cr == ZERO:
                msg = "A transaction line must contain either a debit or a credit."
                logger.warning(f"Ledger rejected transaction '{description}': {msg}")
                return False, msg
            if line.account_name not in self.accounts:
                msg = f"Missing account: {line.account_name}"
                logger.warning(f"Ledger rejected transaction '{description}': {msg}")
                return False, msg
            fx_msg = self._validate_fx_line(line)
            if fx_msg:
                logger.warning(f"Ledger rejected transaction '{description}': {fx_msg}")
                return False, fx_msg

        total_dr = sum((l.dr for l in lines), ZERO)
        total_cr = sum((l.cr for l in lines), ZERO)

        if total_dr != total_cr:
            msg = f"Transaction out of balance (Dr: {total_dr}, Cr: {total_cr})."
            logger.warning(f"Ledger rejected transaction '{description}': {msg}")
            return False, msg

        lock_msg = self.period_lock_violation(date, [l.account_name for l in lines])
        if lock_msg:
            logger.warning(f"Ledger rejected transaction '{description}': {lock_msg}")
            return False, lock_msg

        # A batch belongs to the thread that began it. Refuse a post from any
        # other thread up front, with one clear answer: it must not be written
        # on that connection nor added to the batch's pending list (the
        # in-memory-only path skipped _persist_transaction and used to queue
        # itself silently).
        owner_msg = self._batch_owner_violation()
        if owner_msg:
            logger.warning(f"Ledger rejected transaction '{description}': {owner_msg}")
            return False, owner_msg

        if imported_id and self._imported_id_exists(imported_id):
            msg = f"Duplicate imported transaction ID: {imported_id}"
            logger.warning(f"Ledger rejected transaction '{description}': {msg}")
            return False, msg

        tx = Transaction(None, date, description, lines, imported_id, False)

        if persist:
            try:
                self._persist_transaction(tx, actor=actor, surface=surface)
            except Exception as e:
                # The pre-check above narrows, but cannot close, the window
                # between "does this id exist?" and "insert the row". The
                # partial unique index is the real invariant, so report a race
                # with the same message the pre-check uses rather than leaking
                # a raw UNIQUE constraint error to the importer.
                if imported_id and self._is_imported_id_conflict(e):
                    msg = f"Duplicate imported transaction ID: {imported_id}"
                    logger.warning(
                        f"Ledger rejected transaction '{description}': {msg}")
                    return False, msg
                logger.error(f"Ledger failed to persist transaction '{description}': {e}")
                return False, str(e)

        with _state_guard(self):
            if self._active_transaction_conn is not None:
                # Do not expose the transaction through in-memory ledger state
                # until the whole batch has committed successfully.
                self._active_transaction_pending.append(tx)
            else:
                self._apply_transaction_to_accounts(tx)
                self.transactions.append(tx)

        return True, "Posted successfully."

    @staticmethod
    def _lines_to_json(lines) -> str:
        """
        Serialize transaction lines (list of TransactionLine, or of
        (line_id, account_name, dr, cr) tuples) into a JSON string for
        storage in the history table. line_id is included so history
        entries can document WHICH specific line changed in a
        multi-line/split transaction, not just that the transaction
        changed somehow.

        Foreign-currency lines also carry their FX detail. Base-currency
        lines serialize exactly as they always did.
        """
        payload = []
        for line in lines:
            if isinstance(line, TransactionLine):
                item = {"id": line.id, "account_name": line.account_name, "dr": str(line.dr), "cr": str(line.cr)}
                if line.fx is not None:
                    item.update({
                        "ccy": line.fx.currency,
                        "orig_dr": str(line.native_dr),
                        "orig_cr": str(line.native_cr),
                        "rate": format(line.fx.rate, "f"),
                        "rate_date": line.fx.rate_date,
                        "rate_src": line.fx.rate_source,
                    })
                payload.append(item)
            else:
                line_id, acc, dr, cr = line
                payload.append({"id": line_id, "account_name": acc, "dr": str(money(dr)), "cr": str(money(cr))})
        return json.dumps(payload)

    # --- line row helpers (single place that knows the column order) ---

    _LINE_SELECT_SQL = (
        "SELECT id, account_name, dr, cr, currency, orig_dr, orig_cr, fx_rate, fx_rate_date, fx_rate_source "
        "FROM sql_transaction_lines WHERE tx_id = ?"
    )
    _LINE_INSERT_SQL = (
        "INSERT INTO sql_transaction_lines "
        "(tx_id, account_name, dr, cr, currency, orig_dr, orig_cr, fx_rate, fx_rate_date, fx_rate_source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )

    @staticmethod
    def _line_params(tx_id: int, line: TransactionLine) -> tuple:
        fx = line.fx
        if fx is None:
            return (tx_id, line.account_name, str(line.dr), str(line.cr), None, None, None, None, None, None)
        return (
            tx_id, line.account_name, str(line.dr), str(line.cr),
            fx.currency, str(line.native_dr), str(line.native_cr),
            format(fx.rate, "f"), fx.rate_date, fx.rate_source,
        )

    @staticmethod
    def _line_from_row(row) -> TransactionLine:
        line_id, acc_name, dr, cr, ccy, orig_dr, orig_cr, rate, rate_date, rate_source = row
        dr_m = money(dr) if dr else ZERO
        cr_m = money(cr) if cr else ZERO
        fx = None
        if ccy:
            native = Decimal(orig_dr) if dr_m > ZERO else Decimal(orig_cr)
            fx = FxInfo(ccy, native, Decimal(rate), rate_date, rate_source or "manual")
        return TransactionLine(acc_name, dr_m, cr_m, id=line_id, fx=fx)

    def _log_history(self, cur, tx_id: Optional[int], change_type: str, date: str, description: str, lines, change_reason: Optional[str] = None, actor: str = "local user", surface: str = "unknown") -> None:
        """
        Record a snapshot of a transaction's state into the history table.
        Must be called using the same cursor/connection as the change
        itself so the log is committed atomically with the change it
        describes.

        change_type: "created" | "updated" | "deleted"
        For "created", the snapshot is the transaction as first entered.
        For "updated"/"deleted", the snapshot should be the state
        *before* the change was applied, so history reads as a log of
        prior versions.

        New rows are v2: UTC timestamps with an offset, the actor and the
        surface, and a canonical JSON payload. Rows written before v2 keep
        their v1 string payload and are verified on that branch.
        """
        cur.execute("SELECT row_hash FROM sql_transaction_history ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        prev_hash = row[0] if row else HISTORY_CHAIN_GENESIS

        lines_json = self._lines_to_json(lines)
        changed_at = self._event_time()
        payload = _history_payload_v2(
            tx_id, change_type, changed_at, date, description, lines_json,
            change_reason, actor, surface, prev_hash)
        row_hash = hashlib.sha256(payload.encode('utf-8')).hexdigest()

        cur.execute(
            "INSERT INTO sql_transaction_history (tx_id, change_type, changed_at, date, description, lines_json, change_reason, prev_hash, row_hash, actor, surface, hash_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 2)",
            (tx_id, change_type, changed_at, date, description, lines_json,
             change_reason, prev_hash, row_hash, actor, surface),
        )
        history_id = cur.lastrowid
        chain_key = self._history_chain_key()
        cur.execute(
            "UPDATE sql_transaction_history SET row_mac = ? WHERE id = ?",
            (_history_row_mac(chain_key, history_id, HISTORY_CHAIN_ROW_VERSION,
                              row_hash), history_id))
        _update_history_head(cur, chain_key)

    def _fetch_transaction_snapshot(self, cur, tx_id: int):
        """Read a transaction's current (date, description, lines) directly
        from the DB. lines is a list of TransactionLine (with fx, if any)."""
        cur.execute("SELECT date, description FROM sql_transactions WHERE id = ?", (tx_id,))
        row = cur.fetchone()
        if row is None:
            return None
        date, description = row
        cur.execute(self._LINE_SELECT_SQL, (tx_id,))
        lines = [self._line_from_row(r) for r in cur.fetchall()]
        return date, description, lines

    def _persist_transaction(self, tx: Transaction, actor: str = "local user",
                            surface: str = "unknown"):
        # During an atomic sync batch, reuse the batch connection and defer
        # the commit until commit_transaction(). Otherwise preserve the
        # normal one-transaction/one-connection behavior.
        active_conn = self._active_transaction_conn
        if active_conn is not None:
            violation = self._batch_owner_violation()
            if violation:
                raise RuntimeError(violation)
            cur = active_conn.cursor()
            cur.execute(
                "INSERT INTO sql_transactions (date, description, imported_id, reconciled) VALUES (?, ?, ?, ?)",
                (tx.date, tx.description, tx.imported_id, 1 if tx.reconciled else 0),
            )
            tx_id = cur.lastrowid
            tx.id = tx_id
            self.last_posted_id = tx_id
            for line in tx.lines:
                cur.execute(self._LINE_INSERT_SQL, self._line_params(tx_id, line))
                line.id = cur.lastrowid
            self._log_history(cur, tx_id, "created", tx.date, tx.description, tx.lines,
                              actor=actor, surface=surface)
            return

        def _write_once():
            conn, cur = self._connect()
            try:
                # Take SQLite's write lock up front. A deferred transaction
                # that does a read before its first write can be refused with
                # SQLITE_BUSY without the busy handler getting to wait.
                _begin_write(cur)
                cur.execute(
                    "INSERT INTO sql_transactions (date, description, imported_id, reconciled) VALUES (?, ?, ?, ?)",
                    (tx.date, tx.description, tx.imported_id, 1 if tx.reconciled else 0),
                )
                tx_id = cur.lastrowid
                tx.id = tx_id
                self.last_posted_id = tx_id
                for line in tx.lines:
                    cur.execute(self._LINE_INSERT_SQL, self._line_params(tx_id, line))
                    line.id = cur.lastrowid
                self._log_history(cur, tx_id, "created", tx.date, tx.description, tx.lines,
                                  actor=actor, surface=surface)
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise
            finally:
                conn.close()

        # One in-process writer at a time; the bounded retry covers a lock
        # held by another process. A busy database is a slow post, never a
        # reported failure, so the import/sync callers do not drop the row.
        with _write_guard(self):
            _run_with_busy_retry(_write_once)

    def read_snapshot(self) -> Tuple[List[Transaction], Dict[str, int]]:
        """A coherent read view: transactions plus per-account entry counts.

        Taken under the ledger's one lock, so a caller comparing the two (or a
        UI rendering both) can never see one side of a half-applied publish.
        """
        with _state_guard(self):
            return (list(self.transactions),
                    {name: len(account.entries)
                     for name, account in self.accounts.items()})

    def get_transactions(self, start_date: Optional[str] = None, end_date: Optional[str] = None, account: Optional[str] = None, search: Optional[str] = None) -> List[Transaction]:
        # A snapshot, not the live list: callers iterate/sort this while import
        # and sync threads publish, and a returned live list would let a caller
        # reorder the ledger (and race the writer).
        with _state_guard(self):
            result = list(self.transactions)
        if start_date:
            try:
                datetime.strptime(start_date, "%Y-%m-%d")
            except ValueError:
                raise ValueError("Invalid start_date format (use YYYY-MM-DD).")
            result = [t for t in result if t.date >= start_date]
        if end_date:
            try:
                datetime.strptime(end_date, "%Y-%m-%d")
            except ValueError:
                raise ValueError("Invalid end_date format (use YYYY-MM-DD).")
            result = [t for t in result if t.date <= end_date]
        if account:
            result = [t for t in result if any(line.account_name == account for line in t.lines)]
        if search:
            q = search.lower()
            result = [t for t in result if q in t.description.lower() or any(q in line.account_name.lower() for line in t.lines)]
        return result

    def get_all_budgets(self) -> List[Budget]:
        """
        Net assigned amount per (category, month), aggregated from
        sql_budget_ledger: assign - unassign + move_in - move_out.
        Summed in Python with Decimal, not SQL, so this can't accumulate
        the binary-float rounding risk a SQL SUM(CAST(... AS REAL)) would
        carry -- consistent with how every other money figure in this
        file is handled.
        """
        conn, cur = self._connect()
        try:
            cur.execute("SELECT category_name, month, event_type, amount FROM sql_budget_ledger")
            rows = cur.fetchall()
        finally:
            conn.close()

        net: Dict[Tuple[str, str], Decimal] = {}
        sign = {"assign": 1, "move_in": 1, "unassign": -1, "move_out": -1}
        for category_name, month, event_type, amount in rows:
            key = (category_name, month)
            net[key] = net.get(key, ZERO) + sign.get(event_type, 0) * money(amount)

        return [Budget(cat, month, amt) for (cat, month), amt in net.items() if amt != ZERO]

    def get_total_revenue_for_month(self, month: str) -> Decimal:
        """Sum of (Revenue credits − Revenue debits) across all transactions dated 'YYYY-MM'."""
        total = ZERO
        for tx in self.transactions:
            if not tx.date.startswith(month):
                continue
            for line in tx.lines:
                acc = self.accounts.get(line.account_name)
                if acc and acc.account_type == "Revenue":
                    total += (line.cr - line.dr)
        return money(total)

    def get_revenue_for_months(self, months: List[str]) -> Decimal:
        """Sum of get_total_revenue_for_month() across months."""
        total = ZERO
        for m in months:
            total += self.get_total_revenue_for_month(m)
        return money(total)

    def get_category_actuals(self, linked_coa_account: str, month: str) -> Decimal:
        """Net spending on linked_coa_account in a single month: debits minus credits.

        Crediting an expense account lowers spending. That is what a refund
        does, and also what the reversal entry posted by void_transaction()
        and edit_transaction() does, so a voided expense nets to zero and an
        edited one counts once. Revenue has always been summed the same
        way (get_total_revenue_for_month: credits minus debits).
        """
        if not linked_coa_account or linked_coa_account not in self.accounts:
            return ZERO
        if self.accounts[linked_coa_account].account_type != "Expense":
            return ZERO
        total = ZERO
        for tx in self.transactions:
            if not tx.date.startswith(month):
                continue
            for line in tx.lines:
                if line.account_name == linked_coa_account:
                    total += line.dr - line.cr
        return money(total)

    def assign_to_envelope(self, month: str, category: str, amount: Decimal,
                            note: Optional[str] = None) -> Tuple[bool, str]:
        """Move money from Ready to Assign into an envelope."""
        try:
            datetime.strptime(month, "%Y-%m")
        except ValueError:
            return False, "Invalid month format (use YYYY-MM)."
        m_amount = money(amount)
        if m_amount <= ZERO:
            return False, "Amount must be positive."
        conn, cur = self._connect()
        try:
            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_budget_ledger "
                "(month, category_name, event_type, amount, related_id, note, created_at) "
                "VALUES (?, ?, 'assign', ?, NULL, ?, ?)",
                (month, category, str(m_amount), note, now)
            )
            conn.commit()
            return True, f"Assigned {m_amount} to {category}."
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def unassign_from_envelope(self, month: str, category: str, amount: Decimal,
                                note: Optional[str] = None) -> Tuple[bool, str]:
        """Return money from an envelope to Ready to Assign."""
        try:
            datetime.strptime(month, "%Y-%m")
        except ValueError:
            return False, "Invalid month format (use YYYY-MM)."
        m_amount = money(amount)
        if m_amount <= ZERO:
            return False, "Amount must be positive."
        conn, cur = self._connect()
        try:
            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_budget_ledger "
                "(month, category_name, event_type, amount, related_id, note, created_at) "
                "VALUES (?, ?, 'unassign', ?, NULL, ?, ?)",
                (month, category, str(m_amount), note, now)
            )
            conn.commit()
            return True, f"Unassigned {m_amount} from {category}."
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def move_budget_money(self, from_category: str, to_category: str,
                           amount: Decimal, month: str,
                           note: Optional[str] = None) -> Tuple[bool, str]:
        """Atomic move between envelopes, same month. Two rows sharing a related_id."""
        try:
            datetime.strptime(month, "%Y-%m")
        except ValueError:
            return False, "Invalid month format (use YYYY-MM)."
        if from_category == to_category:
            return False, "Source and destination envelopes must differ."
        m_amount = money(amount)
        if m_amount <= ZERO:
            return False, "Amount must be positive."
        conn, cur = self._connect()
        try:
            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_budget_ledger "
                "(month, category_name, event_type, amount, related_id, note, created_at) "
                "VALUES (?, ?, 'move_out', ?, NULL, ?, ?)",
                (month, from_category, str(m_amount), note, now)
            )
            move_out_id = cur.lastrowid
            cur.execute(
                "INSERT INTO sql_budget_ledger "
                "(month, category_name, event_type, amount, related_id, note, created_at) "
                "VALUES (?, ?, 'move_in', ?, ?, ?, ?)",
                (month, to_category, str(m_amount), move_out_id, note, now)
            )
            conn.commit()
            return True, f"Moved {m_amount} from {from_category} to {to_category}."
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def set_income_plan(self, month: str, expected: Decimal, source: str,
                         derived: Optional[Decimal]) -> Tuple[bool, str]:
        """Upsert income plan for a month."""
        try:
            datetime.strptime(month, "%Y-%m")
        except ValueError:
            return False, "Invalid month format (use YYYY-MM)."
        if source not in ('last_month', 'avg_3mo', 'avg_6mo', 'manual'):
            return False, "Invalid income_source."
        m_expected = money(expected)
        m_derived = money(derived) if derived is not None else None
        conn, cur = self._connect()
        try:
            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_budget_income_plan "
                "(month, expected_amount, income_source, derived_amount, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(month) DO UPDATE SET "
                "expected_amount = excluded.expected_amount, "
                "income_source = excluded.income_source, "
                "derived_amount = excluded.derived_amount, "
                "updated_at = excluded.updated_at",
                (month, str(m_expected), source, str(m_derived) if m_derived else None, now, now)
            )
            conn.commit()
            return True, "Income plan saved."
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def get_income_plan(self, month: str) -> Optional[Dict[str, Any]]:
        """Get income plan for a month."""
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT month, expected_amount, income_source, derived_amount, created_at, updated_at "
                "FROM sql_budget_income_plan WHERE month = ?",
                (month,)
            )
            row = cur.fetchone()
        finally:
            conn.close()
        if not row:
            return None
        return {
            "month": row[0],
            "expected_amount": money(row[1]),
            "income_source": row[2],
            "derived_amount": money(row[3]) if row[3] else None,
            "created_at": row[4],
            "updated_at": row[5],
        }

    def get_budget_envelopes(self, include_inactive: bool = False) -> List[Dict[str, Any]]:
        """Get all budget envelopes."""
        conn, cur = self._connect()
        try:
            if include_inactive:
                cur.execute(
                    "SELECT category_name, linked_coa_account, rollover_policy, is_active "
                    "FROM sql_budget_envelopes ORDER BY category_name"
                )
            else:
                cur.execute(
                    "SELECT category_name, linked_coa_account, rollover_policy, is_active "
                    "FROM sql_budget_envelopes WHERE is_active = 1 ORDER BY category_name"
                )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [
            {"category_name": r[0], "linked_coa_account": r[1], "rollover_policy": r[2], "is_active": bool(r[3])}
            for r in rows
        ]

    def upsert_budget_envelope(self, category: str, linked_coa_account: Optional[str],
                                rollover_policy: str, is_active: bool) -> Tuple[bool, str]:
        """Create or update a budget envelope."""
        if rollover_policy not in ('reset_monthly', 'carry_forward'):
            return False, "Invalid rollover_policy."
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT INTO sql_budget_envelopes "
                "(category_name, linked_coa_account, rollover_policy, is_active) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(category_name) DO UPDATE SET "
                "linked_coa_account = excluded.linked_coa_account, "
                "rollover_policy = excluded.rollover_policy, "
                "is_active = excluded.is_active",
                (category, linked_coa_account, rollover_policy, 1 if is_active else 0)
            )
            conn.commit()
            return True, "Envelope saved."
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    def get_budget_ledger_rows(self, month: str) -> List[Dict[str, Any]]:
        """Get all budget ledger rows for a month."""
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT id, month, category_name, event_type, amount, related_id, note, created_at "
                "FROM sql_budget_ledger WHERE month = ? ORDER BY id",
                (month,)
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [
            {"id": r[0], "month": r[1], "category_name": r[2], "event_type": r[3],
             "amount": money(r[4]), "related_id": r[5], "note": r[6], "created_at": r[7]}
            for r in rows
        ]

    def get_budget_ledger_rows_for_category(self, category: str) -> List[Dict[str, Any]]:
        """All rows for a single category, across all months, ordered by month ASC."""
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT id, month, category_name, event_type, amount, related_id, note, created_at "
                "FROM sql_budget_ledger WHERE category_name = ? ORDER BY month, id",
                (category,)
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [
            {"id": r[0], "month": r[1], "category_name": r[2], "event_type": r[3],
             "amount": money(r[4]), "related_id": r[5], "note": r[6], "created_at": r[7]}
            for r in rows
        ]

    def spending_by_category(self, month: str) -> Dict[str, Decimal]:
        """Net spending per expense account in a month (debits minus credits).

        Accounts whose net is zero or negative are left out: a chart cannot
        draw a negative slice, and a fully voided expense should not appear.
        """
        net: Dict[str, Decimal] = {}
        for tx in self.transactions:
            if not tx.date.startswith(month):
                continue
            for line in tx.lines:
                acc = self.accounts[line.account_name]
                if acc.account_type == "Expense":
                    net[line.account_name] = net.get(line.account_name, ZERO) + line.dr - line.cr
        return {k: money(v) for k, v in net.items() if money(v) > ZERO}

    @_locked_read
    def balance_sheet(self) -> Dict[str, Dict[str, Any]]:
        result = {k: {"total": ZERO, "accounts": {}} for k in ["assets", "liabilities", "equity", "income", "expenses"]}
        for name, acc in self.accounts.items():
            bal = acc.get_balance()
            if acc.account_type == "Asset":
                result["assets"]["accounts"][name] = bal
                result["assets"]["total"] += bal
            elif acc.account_type == "Liability":
                result["liabilities"]["accounts"][name] = bal
                result["liabilities"]["total"] += bal
            elif acc.account_type == "Equity":
                result["equity"]["accounts"][name] = bal
                result["equity"]["total"] += bal
            elif acc.account_type == "Revenue":
                result["income"]["accounts"][name] = bal
                result["income"]["total"] += bal
            elif acc.account_type == "Expense":
                result["expenses"]["accounts"][name] = bal
                result["expenses"]["total"] += bal

        for k in result:
            result[k]["total"] = money(result[k]["total"])
        return result

    @_locked_read
    def balance_sheet_data(self, as_of_date: str) -> Dict[str, Any]:
        """
        Per-account balances as of a specific date, grouped by
        account_type -> subcategory -> report_line -> [(account, balance)].

        Differs from get_accounts_grouped_for_report() in two ways:
          - balances are computed as of a date cutoff, not current state
          - the leaf is (account_name, balance), not just the account name

        Uses running_balance_as_of() per account so the arithmetic is
        identical to what the Balance Sheet tab already shows for
        today's date, just evaluated at a historical cutoff.

        Returns:
          {
            "Asset": {
              "Current Assets": {
                "Cash and Cash Equivalents": [("Checking Account", Decimal("1000.00")), ...],
                ...
              },
              ...
            },
            ...
          }
        """
        try:
            datetime.strptime(as_of_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Invalid as_of_date format (use YYYY-MM-DD).")

        result: Dict[str, Dict[str, Dict[str, List[Tuple[str, Decimal]]]]] = {}

        for name, acc in self.accounts.items():
            # Compute the balance as of the cutoff date
            bal = self.running_balance_as_of(name, as_of_date)

            subcat = acc.subcategory            # None if no report_line set
            report_line = acc.report_line       # None if unclassified

            by_sub = result.setdefault(acc.account_type, {})
            by_line = by_sub.setdefault(subcat, {})
            by_line.setdefault(report_line, []).append((name, bal))

        # Sort account names within each leaf
        for by_sub in result.values():
            for by_line in by_sub.values():
                for entries in by_line.values():
                    entries.sort(key=lambda t: t[0])

        return result

    @_locked_read
    def equity_statement_data(self, start_date: str, end_date: str) -> Dict[str, Any]:
        """
        Opening balance, period activity, and closing balance for each
        equity subcategory, broken down by account.

        Structure:
          {
            "subcategories": {
              "Contributed Capital": {
                "accounts": [
                  {"name": "Owner's Contributions",
                   "opening": Decimal, "movement": Decimal, "closing": Decimal},
                  ...
                ],
                "opening": Decimal,
                "movement": Decimal,
                "closing": Decimal,
              },
              ...
            },
            "total_opening": Decimal,
            "total_movement": Decimal,
            "total_closing": Decimal,
          }

        Opening balance is computed as of the day before `start_date`;
        closing as of `end_date`. Movement is closing minus opening.
        """
        for d in (start_date, end_date):
            try:
                datetime.strptime(d, "%Y-%m-%d")
            except ValueError:
                raise ValueError("Invalid date format (use YYYY-MM-DD).")

        # Opening = as of the day before start
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        opening_cutoff = (start_dt - timedelta(days=1)).strftime("%Y-%m-%d")

        # Collect Equity accounts grouped by subcategory
        subcategories: Dict[str, List[Dict[str, Any]]] = {}
        for name, acc in self.accounts.items():
            if acc.account_type != "Equity":
                continue
            subcat = acc.subcategory or "Unclassified"
            opening = self.running_balance_as_of(name, opening_cutoff)
            closing = self.running_balance_as_of(name, end_date)
            movement = money(closing - opening)
            if opening == ZERO and closing == ZERO and movement == ZERO:
                continue  # don't clutter the statement with untouched accounts
            subcategories.setdefault(subcat, []).append({
                "name": name,
                "opening": money(opening),
                "movement": movement,
                "closing": money(closing),
            })

        # Sort accounts within each subcategory alphabetically; sort
        # subcategory keys by the canonical order (from REPORT_LINE_METADATA)
        for accounts in subcategories.values():
            accounts.sort(key=lambda a: a["name"])

        # Canonical subcategory ordering for equity
        canonical_order = ["Contributed Capital", "Earnings", "Distributions"]
        ordered_keys = []
        for key in canonical_order:
            if key in subcategories:
                ordered_keys.append(key)
        extras = sorted(k for k in subcategories if k not in canonical_order and k != "Unclassified")
        ordered_keys.extend(extras)
        if "Unclassified" in subcategories:
            ordered_keys.append("Unclassified")

        # Compute subcategory totals
        total_opening = ZERO
        total_movement = ZERO
        total_closing = ZERO
        for key in ordered_keys:
            s_open = sum((a["opening"] for a in subcategories[key]), ZERO)
            s_move = sum((a["movement"] for a in subcategories[key]), ZERO)
            s_close = sum((a["closing"] for a in subcategories[key]), ZERO)
            subcategories[key] = {
                "accounts": subcategories[key],
                "opening": money(s_open),
                "movement": money(s_move),
                "closing": money(s_close),
            }
            total_opening += s_open
            total_movement += s_move
            total_closing += s_close

        # Preserve canonical ordering in the returned dict
        ordered_subcats = {k: subcategories[k] for k in ordered_keys}

        return {
            "subcategories": ordered_subcats,
            "total_opening": money(total_opening),
            "total_movement": money(total_movement),
            "total_closing": money(total_closing),
        }

    def import_ledger_csv(self, path: str) -> int:
        import csv
        conn, cur = self._connect()
        tx_groups = {}
        # Accounts created while reading the file are staged here and only
        # published to self.accounts AFTER the insert transaction commits, so
        # a later parse failure (which rolls the DB back) cannot leave phantom
        # accounts in memory.
        pending_accounts: Dict[str, Account] = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                if not header:
                    return 0
                # Newer exports carry an explicit transaction id, so two
                # distinct transactions that share a date and description are
                # not collapsed into one. Older files have no such column and
                # fall back to the historical (date, description) grouping.
                tx_id_index = None
                for index, name in enumerate(header):
                    if str(name).strip().lower() == "transaction id":
                        tx_id_index = index
                        break
                for row in reader:
                    if len(row) < 6:
                        continue
                    date, desc, acc_name, acc_type, dr_str, cr_str = row[0], row[1], row[2], row[3], row[4], row[5]
                    dr = money(dr_str) if dr_str.strip() else ZERO
                    cr = money(cr_str) if cr_str.strip() else ZERO
                    acc_type = acc_type.strip().capitalize()

                    # Optional multi-currency columns (files exported before v1.3 have none).
                    cell = lambda i: row[i].strip() if len(row) > i else ""
                    file_base = cell(12).upper()
                    if file_base and file_base != self.base_currency:
                        raise ValueError(
                            f"This file's amounts are in {file_base}, but this ledger's base currency is "
                            f"{self.base_currency}. Importing would mislabel every amount."
                        )
                    line_ccy = cell(6).upper()
                    fx = None
                    if line_ccy and line_ccy != self.base_currency:
                        line_ccy = normalize_currency(line_ccy)
                        native = parse_decimal(cell(7) if dr > ZERO else cell(8), "native amount")
                        fx = FxInfo(line_ccy, native, parse_decimal(cell(9), "FX rate"),
                                    cell(10) or date, cell(11) or "manual")
                    if acc_name not in self.accounts and acc_name not in pending_accounts:
                        lowered = acc_name.lower()
                        match = next(
                            (other for other in self.accounts.values()
                             if other.name.lower() == lowered
                             or (other.label or "").lower() == lowered),
                            None)
                        if match is not None:
                            # A case or label variant resolves to the one account.
                            acc_name = match.name
                        else:
                            Account(acc_name, acc_type)  # validate before inserting
                            _inserted, new_id = self._insert_account(
                                cur, acc_name, acc_type, None,
                                line_ccy if fx else None, "local user", "import")
                            new_account = Account(
                                acc_name, acc_type,
                                currency=line_ccy if fx else self.base_currency,
                                id=new_id)
                            new_account._state_lock = self._state_lock
                            pending_accounts[acc_name] = new_account
                    if tx_id_index is not None:
                        tx_id = row[tx_id_index].strip() if len(row) > tx_id_index else ""
                        group_key = ("tx", tx_id) if tx_id else ("date-desc", date, desc)
                    else:
                        group_key = ("date-desc", date, desc)
                    group = tx_groups.get(group_key)
                    if group is None:
                        group = tx_groups[group_key] = {
                            "date": date, "description": desc, "lines": []}
                    group["lines"].append((acc_name, dr, cr, fx))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        # The account inserts are committed now, so it is safe to expose them.
        with _state_guard(self):
            self.accounts.update(pending_accounts)

        imported = 0
        for group in tx_groups.values():
            ok, _ = self.record_transaction(
                group["date"], group["description"], group["lines"], persist=True)
            if ok:
                imported += 1
        return imported

    #: The per-row messages ``mark_reconciled_many`` returns. Identity, not
    #: wording, is what ``mark_reconciled`` maps back to the single-row contract.
    _TX_NOT_FOUND_MESSAGE = "Transaction not found."
    _VOIDED_CANNOT_MARK_MESSAGE = (
        "A voided or reversal transaction cannot be marked reviewed.")

    def mark_reconciled_many(self, tx_ids, reconciled: bool) -> List[Tuple[int, bool, str]]:
        """Set or clear the reconciled flag on several transactions at once.

        Simple Review's Mark and Undo both go through this one write path:
        one batch-owner check, one validation pass, one UPDATE/COMMIT, the
        in-memory flags published only after that commit, and merchant-draft /
        recurring-evidence work only when marking rows reviewed (never when
        undoing). Every id gets its own ``(tx_id, ok, message)`` outcome.

        A missing id, a voided original or its reversal, and a locked period
        are refused per row rather than aborting the batch. The locked message
        is the period-lock text plus ``ledger_messages.LOCK_ADVICE_PRO`` so
        Simple Mode's ``for_simple_mode`` can swap in a way forward.
        """
        ids = [int(tx_id) for tx_id in tx_ids]
        owner_msg = self._batch_owner_violation()
        if owner_msg:
            return [(tx_id, False, owner_msg) for tx_id in ids]

        with _state_guard(self):
            by_id = {tx.id: tx for tx in self.transactions if tx.id is not None}
        outcomes: List[Tuple[int, bool, str]] = []
        valid: List[Transaction] = []
        seen: set = set()
        for tx_id in ids:
            tx = by_id.get(tx_id)
            if tx is None:
                outcomes.append((tx_id, False, self._TX_NOT_FOUND_MESSAGE))
                continue
            if tx.is_voided or tx.reverses_tx_id:
                outcomes.append((tx_id, False, self._VOIDED_CANNOT_MARK_MESSAGE))
                continue
            lock_msg = self.period_lock_violation(
                tx.date, [line.account_name for line in tx.lines])
            if lock_msg:
                outcomes.append(
                    (tx_id, False,
                     f"{lock_msg} {ledger_messages.LOCK_ADVICE_PRO}"))
                continue
            outcomes.append((tx_id, True, ""))
            if tx_id not in seen:
                seen.add(tx_id)
                valid.append(tx)

        if valid:
            conn = None
            try:
                conn, cur = self._connect()
                placeholders = ",".join("?" for _ in valid)
                cur.execute(
                    f"UPDATE sql_transactions SET reconciled = ? "
                    f"WHERE id IN ({placeholders})",
                    [1 if reconciled else 0] + [tx.id for tx in valid])
                conn.commit()
            except Exception as error:
                if conn is not None:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                # The update did not land: every row it covered is a refusal.
                return [(tx_id, False, str(error)) if ok else (tx_id, ok, message)
                        for tx_id, ok, message in outcomes]
            finally:
                if conn is not None:
                    conn.close()

            # The commit succeeded, so the flags may now be published.
            with _state_guard(self):
                for tx in valid:
                    tx.reconciled = bool(reconciled)

        if reconciled:
            # Reconciling is one of the two points a staged merchant_draft gets
            # promoted. Best-effort and logged: most lines here have no draft
            # at all (the bank/asset leg never gets one) and that is a no-op.
            for tx in valid:
                for line in tx.lines:
                    if line.id is None:
                        continue
                    try:
                        self.confirm_merchant_draft(tx.id, line.id, line.account_name)
                    except Exception:
                        logger.exception(
                            "Merchant learning: failed to confirm draft for "
                            "tx %s line %s", tx.id, line.id)
            # Recurring evidence enters here, exactly as the single-row path
            # did; undoing a mark is not new evidence and must not refresh it.
            try:
                self.refresh_recurring_candidates()
            except Exception:
                logger.exception("Recurring detection: refresh failed after reconcile")

        return outcomes

    def mark_reconciled(self, tx_id: int, reconciled: bool) -> bool:
        """Set or clear a transaction's reconciled flag.

        A voided original and its reversal are a closed pair: neither may be
        reconciled. Ticking one would count it in cleared_balance_as_of() and
        corrupt the cleared balance the reconciliation screen checks against
        the statement. Returns False and changes nothing in that case.
        Raises ValueError when the transaction does not exist and
        PeriodLockedError when the row is in a locked period.

        Single-row contract over ``mark_reconciled_many``: the batch helper is
        the one write path (so memory is published after the commit), and this
        method maps its one outcome back to the historical booleans/exceptions.
        """
        outcomes = self.mark_reconciled_many([tx_id], reconciled)
        if not outcomes:
            raise ValueError(self._TX_NOT_FOUND_MESSAGE)
        _tx_id, ok, message = outcomes[0]
        if ok:
            return True
        if message == self._TX_NOT_FOUND_MESSAGE:
            raise ValueError(message)
        if message.startswith("Period is locked"):
            raise PeriodLockedError(message)
        return False

    def get_unreconciled_transactions(self) -> List[Transaction]:
        with _state_guard(self):
            return [t for t in self.transactions if not t.reconciled]

    @_locked_read
    def trial_balance(self) -> List[Dict[str, Any]]:
        rows = []
        for name, acc in self.accounts.items():
            bal = acc.get_balance()
            norm = acc.NORMAL_BALANCES[acc.account_type]
            if norm == "DR":
                dr = bal if bal >= ZERO else ZERO
                cr = -bal if bal < ZERO else ZERO
            else:
                cr = bal if bal >= ZERO else ZERO
                dr = -bal if bal < ZERO else ZERO
            rows.append({"name": name, "type": acc.account_type, "dr": money(dr), "cr": money(cr)})
        return rows

    @_locked_read
    def trial_balance_data(self, as_of_date: str) -> Dict[str, Any]:
        """
        Raw data for a formal trial balance as of a given date.

        Returns accounts grouped by account_type, each entry as
        (account_name, dr_balance, cr_balance) where the two columns are
        zero for the side the account doesn't naturally sit on.

        The DR/CR split uses the account's normal balance convention:
        a DR-normal account with a positive balance contributes to the
        Debit column; a CR-normal account with a positive balance
        contributes to the Credit column. A negative balance on either
        type contributes to the opposite column, preserving the
        accounting identity that total debits equal total credits.
        """
        try:
            datetime.strptime(as_of_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Invalid as_of_date format (use YYYY-MM-DD).")

        grouped: Dict[str, List[Tuple[str, Decimal, Decimal]]] = {
            "Asset": [],
            "Liability": [],
            "Equity": [],
            "Revenue": [],
            "Expense": [],
        }

        total_dr = ZERO
        total_cr = ZERO

        for name, acc in self.accounts.items():
            bal = self.running_balance_as_of(name, as_of_date)
            if bal == ZERO:
                continue  # accounts with no activity don't belong on a trial balance

            norm = acc.NORMAL_BALANCES[acc.account_type]
            if norm == "DR":
                dr = bal if bal >= ZERO else ZERO
                cr = -bal if bal < ZERO else ZERO
            else:
                cr = bal if bal >= ZERO else ZERO
                dr = -bal if bal < ZERO else ZERO

            grouped[acc.account_type].append((name, money(dr), money(cr)))
            total_dr += dr
            total_cr += cr

        for entries in grouped.values():
            entries.sort(key=lambda t: t[0])

        return {
            "as_of_date": as_of_date,
            "groups": grouped,
            "total_dr": money(total_dr),
            "total_cr": money(total_cr),
            "balanced": abs(total_dr - total_cr) < CENT,
            "difference": money(total_dr - total_cr),
        }

    def export_journal_csv(self, path: str):
        import csv
        rows = []
        for tx in self.transactions:
            for line in tx.lines:
                fx = line.fx
                rows.append([
                    _sanitize_for_csv(tx.date),
                    _sanitize_for_csv(tx.description),
                    _sanitize_for_csv(line.account_name),
                    _sanitize_for_csv(self.accounts[line.account_name].account_type),
                    line.dr if line.dr > ZERO else "",
                    line.cr if line.cr > ZERO else "",
                    # Multi-currency columns (blank for base-currency lines).
                    # Debit/Credit above are always BASE amounts.
                    fx.currency if fx else "",
                    line.native_dr if fx and line.dr > ZERO else "",
                    line.native_cr if fx and line.cr > ZERO else "",
                    format(fx.rate, "f") if fx else "",
                    fx.rate_date if fx else "",
                    _sanitize_for_csv(fx.rate_source) if fx else "",
                    self.base_currency,
                    # Explicit transaction identity: without it an import can
                    # only group (date, description) and two distinct
                    # same-day transactions would collapse into one.
                    tx.id if tx.id is not None else "",
                    _sanitize_for_csv(self.account_display_label(line.account_name)),
                ])
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Date", "Description", "Account Name", "Account Type", "Debit (base)", "Credit (base)",
                        "Currency", "Native Debit", "Native Credit", "FX Rate", "FX Rate Date",
                        "FX Rate Source", "Base Currency", "Transaction ID", "Account Label"])
            w.writerows(rows)

    def add_category_rule(self, keyword: str, category: str, case_sensitive: bool = False, enabled: bool = True) -> Tuple[bool, str]:
        if category not in self.accounts:
            return False, f"Category '{category}' does not exist."
        conn, cur = self._connect()
        try:
            cur.execute("INSERT INTO sql_category_rules (keyword, category, case_sensitive, enabled) VALUES (?, ?, ?, ?)", (keyword, category, 1 if case_sensitive else 0, 1 if enabled else 0))
            rid = cur.lastrowid
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        with _state_guard(self):
            self.category_rules.append(CategoryRule(rid, keyword, category, case_sensitive, enabled))
        return True, "Rule created."

    def update_category_rule(self, rule_id: int, keyword: str, category: str, case_sensitive: bool, enabled: bool) -> Tuple[bool, str]:
        if category not in self.accounts:
            return False, f"Category '{category}' does not exist."
        if self.accounts[category].account_type != "Expense":
            return False, "Category must be an Expense account."
        conn, cur = self._connect()
        try:
            cur.execute("UPDATE sql_category_rules SET keyword = ?, category = ?, case_sensitive = ?, enabled = ? WHERE id = ?", (keyword, category, 1 if case_sensitive else 0, 1 if enabled else 0, rule_id))
            if cur.rowcount == 0:
                return False, "Rule not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        for rule in self.category_rules:
            if rule.id == rule_id:
                rule.keyword = keyword
                rule.category = category
                rule.case_sensitive = case_sensitive
                rule.enabled = enabled
                break
        return True, "Rule updated."

    def delete_category_rule(self, rule_id: int) -> Tuple[bool, str]:
        conn, cur = self._connect()
        try:
            cur.execute("DELETE FROM sql_category_rules WHERE id = ?", (rule_id,))
            if cur.rowcount == 0:
                return False, "Rule not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        self.category_rules = [r for r in self.category_rules if r.id != rule_id]
        return True, "Rule deleted."

    def get_category_rules(self) -> List[CategoryRule]:
        return list(self.category_rules)

    def apply_category_rules(self, description: str) -> Optional[str]:
        for rule in self.category_rules:
            if not rule.enabled:
                continue
            kw = rule.keyword if rule.case_sensitive else rule.keyword.lower()
            desc = description if rule.case_sensitive else description.lower()
            if kw in desc:
                return rule.category
        return None

    # ---------------- Merchant Memory ----------------

    def record_merchant_draft(self, tx_id: int, line_id: int, raw_string: str,
                               merchant_key: str, merchant_display: str,
                               category_suggested: Optional[str]) -> Tuple[bool, str]:
        """
        Stage a merchant normalization result for one transaction line.
        Zero-risk: never touches ledger math, only the draft table used to
        seed sql_merchant_pattern once the transaction is confirmed. Safe
        to call more than once for the same (tx_id, line_id) -- it
        replaces rather than duplicates the draft row.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT INTO sql_merchant_draft "
                "(tx_id, line_id, raw_string, merchant_key, merchant_display, category_suggested, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(tx_id, line_id) DO UPDATE SET "
                "raw_string = excluded.raw_string, "
                "merchant_key = excluded.merchant_key, "
                "merchant_display = excluded.merchant_display, "
                "category_suggested = excluded.category_suggested, "
                "created_at = excluded.created_at",
                (tx_id, line_id, raw_string, merchant_key, merchant_display,
                 category_suggested, datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Draft recorded."

    def confirm_merchant_draft(self, tx_id: int, line_id: int, final_category: str) -> Tuple[bool, str]:
        """
        Promote a staged draft into the permanent learned pattern once the
        user confirms the transaction (Add/Edit) or reconciles it. Always
        feeds the raw occurrence counts with real data, regardless of
        whether final_category matches the original suggestion -- but
        never touches rating; a correction during review is a data point,
        not a deliberate Green/Red vouch.

        Blacklist status is deliberately NOT checked here: a blacklisted
        (merchant_key, category) pair still silently accumulates counts in
        the background so it can re-cross the suggestion threshold someday
        -- the blacklist only suppresses it from being *surfaced*
        (see get_merchant_patterns), not from being *counted*.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT merchant_key, merchant_display FROM sql_merchant_draft "
                "WHERE tx_id = ? AND line_id = ?",
                (tx_id, line_id),
            )
            row = cur.fetchone()
            if not row:
                return False, "No draft found for this line."
            merchant_key, merchant_display = row
            if not merchant_key:
                cur.execute("DELETE FROM sql_merchant_draft WHERE tx_id = ? AND line_id = ?", (tx_id, line_id))
                conn.commit()
                return True, "Draft had no merchant_key; discarded."

            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_merchant_pattern "
                "(merchant_key, merchant_display, category, occurrences, rating, first_seen_at, last_seen_at) "
                "VALUES (?, ?, ?, 1, 'yellow', ?, ?) "
                "ON CONFLICT(merchant_key, category) DO UPDATE SET "
                "occurrences = occurrences + 1, "
                "merchant_display = excluded.merchant_display, "
                "last_seen_at = excluded.last_seen_at",
                (merchant_key, merchant_display, final_category, now, now),
            )
            cur.execute("DELETE FROM sql_merchant_draft WHERE tx_id = ? AND line_id = ?", (tx_id, line_id))
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Pattern updated."

    def rate_pattern(self, merchant_key: str, category: str, rating: str, mode: str = "pro") -> Tuple[bool, str]:
        """
        Apply a Green/Yellow rating. In Pro Mode this touches exactly one
        (merchant_key, category) row. In Simple Mode it fans out to every
        granular pattern sharing that pair's merchant_display -- a
        deliberate one-to-many write, not a single-row update. Storage is
        always granular regardless of mode; this is the only place mode
        actually changes behavior.
        """
        if rating not in ("green", "yellow"):
            return False, "rating must be 'green' or 'yellow' (use reject_pattern for Red)."

        conn, cur = self._connect()
        try:
            if mode == "simple":
                cur.execute(
                    "SELECT merchant_display FROM sql_merchant_pattern WHERE merchant_key = ? AND category = ?",
                    (merchant_key, category),
                )
                row = cur.fetchone()
                if not row:
                    return False, "Pattern not found."
                cur.execute(
                    "UPDATE sql_merchant_pattern SET rating = ? WHERE merchant_display = ? AND category = ?",
                    (rating, row[0], category),
                )
            else:
                cur.execute(
                    "UPDATE sql_merchant_pattern SET rating = ? WHERE merchant_key = ? AND category = ?",
                    (rating, merchant_key, category),
                )
            affected = cur.rowcount
            if affected == 0:
                conn.rollback()
                return False, "Pattern not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, f"Rated {affected} pattern(s) '{rating}'."

    def reject_pattern(self, merchant_key: str, category: str, mode: str = "pro") -> Tuple[bool, str]:
        """
        Red: 'this is wrong, don't count it.' Deletes the accumulated
        counts for the affected pattern(s) and blacklists each
        (merchant_key, category) pair individually so it can't quietly
        resurface once occurrences pile back up. Fans out the same way
        Green/Yellow do in Simple Mode (one write per underlying
        merchant_key sharing the pooled merchant_display+category) -- but
        the blacklist rows themselves stay per-granular-key, never
        per-display, so "Blacklisted Patterns" in Category Rules tab
        always shows real, individually reversible granular entries even
        if the user never saw them one at a time.
        """
        conn, cur = self._connect()
        try:
            if mode == "simple":
                cur.execute(
                    "SELECT merchant_display FROM sql_merchant_pattern WHERE merchant_key = ? AND category = ?",
                    (merchant_key, category),
                )
                row = cur.fetchone()
                if not row:
                    return False, "Pattern not found."
                cur.execute(
                    "SELECT merchant_key FROM sql_merchant_pattern WHERE merchant_display = ? AND category = ?",
                    (row[0], category),
                )
                target_keys = [r[0] for r in cur.fetchall()]
            else:
                target_keys = [merchant_key]

            if not target_keys:
                return False, "Pattern not found."

            now = datetime.now().isoformat(timespec="seconds")
            for key in target_keys:
                cur.execute("DELETE FROM sql_merchant_pattern WHERE merchant_key = ? AND category = ?", (key, category))
                cur.execute(
                    "INSERT OR IGNORE INTO sql_merchant_blacklist (merchant_key, category, blacklisted_at) VALUES (?, ?, ?)",
                    (key, category, now),
                )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, f"Blacklisted {len(target_keys)} pattern(s)."

    def unblacklist_pattern(self, merchant_key: str, category: str) -> Tuple[bool, str]:
        """
        Reverse a blacklist entry. Always single-row/granular, even for
        patterns originally blacklisted via a Simple Mode pooled Red --
        visibility and reversibility have to operate at the level the
        user can actually see them at in the Blacklisted Patterns list.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "DELETE FROM sql_merchant_blacklist WHERE merchant_key = ? AND category = ?",
                (merchant_key, category),
            )
            if cur.rowcount == 0:
                return False, "Blacklist entry not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Un-blacklisted."

    def get_merchant_blacklist(self) -> List[Dict[str, Any]]:
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT merchant_key, category, blacklisted_at FROM sql_merchant_blacklist "
                "ORDER BY blacklisted_at DESC"
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [{"merchant_key": r[0], "category": r[1], "blacklisted_at": r[2]} for r in rows]

    def build_promotion_rule_defaults(self, merchant_key: str, category: str, mode: str = "pro") -> Optional[Dict[str, Any]]:
        """
        Pre-fill values for the Add/Edit Category Rule form when the user
        clicks 'Promote to Rule'. keyword is merchant_key in Pro Mode
        (store-specific) or merchant_display in Simple Mode -- since
        merchant_display is always a substring of every granular
        description under it, one Simple Mode rule naturally covers every
        location with no fan-out logic needed for rule creation itself.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT merchant_display FROM sql_merchant_pattern WHERE merchant_key = ? AND category = ?",
                (merchant_key, category),
            )
            row = cur.fetchone()
        finally:
            conn.close()
        if not row:
            return None
        keyword = row[0] if mode == "simple" else merchant_key
        return {"keyword": keyword, "category": category, "case_sensitive": False, "enabled": True}

    def promote_pattern(self, merchant_key: str, category: str, rule_id: int, mode: str = "pro") -> Tuple[bool, str]:
        """
        Stamp promoted_rule_id after a Category Rule has been created from
        this pattern (see build_promotion_rule_defaults for the pre-fill
        step, called just before this). Fans out in Simple Mode -- same
        underlying engine as rating -- so a pooled promotion marks every
        granular pattern it actually covers as already-ruled. This is
        what makes Simple -> Pro non-destructive: the granular patterns
        already exist and already know they're covered, so Pro Mode never
        has to re-accumulate ("re-train") anything.
        """
        conn, cur = self._connect()
        try:
            if mode == "simple":
                cur.execute(
                    "SELECT merchant_display FROM sql_merchant_pattern WHERE merchant_key = ? AND category = ?",
                    (merchant_key, category),
                )
                row = cur.fetchone()
                if not row:
                    return False, "Pattern not found."
                cur.execute(
                    "UPDATE sql_merchant_pattern SET promoted_rule_id = ? WHERE merchant_display = ? AND category = ?",
                    (rule_id, row[0], category),
                )
            else:
                cur.execute(
                    "UPDATE sql_merchant_pattern SET promoted_rule_id = ? WHERE merchant_key = ? AND category = ?",
                    (rule_id, merchant_key, category),
                )
            affected = cur.rowcount
            if affected == 0:
                conn.rollback()
                return False, "Pattern not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, f"Marked {affected} pattern(s) as promoted."

    @staticmethod
    def _confidence_row(merchant_key, merchant_display, category, count_this_category,
                         count_total, rating, promoted_rule_id) -> Dict[str, Any]:
        consistency_ratio = (count_this_category / count_total) if count_total else 0.0
        volume_factor = min(1.0, count_this_category / MERCHANT_MEMORY_VOLUME_CAP)
        base_confidence = consistency_ratio * volume_factor
        modifier = MERCHANT_MEMORY_RATING_MODIFIERS.get(rating, 1.0)
        # Deliberately NOT clamped to 1.0 -- a deliberate Green vouch can
        # push a pattern over threshold even where raw math alone
        # wouldn't. Intentional, not a bug.
        final_confidence = base_confidence * modifier

        return {
            "merchant_key": merchant_key,
            "merchant_display": merchant_display,
            "category": category,
            "occurrences": count_this_category,
            "count_total": count_total,
            "consistency_ratio": consistency_ratio,
            "rating": rating,
            "final_confidence": final_confidence,
            "can_promote": final_confidence >= MERCHANT_MEMORY_PROMOTE_THRESHOLD,
            "promoted_rule_id": promoted_rule_id,
        }

    def get_merchant_patterns(self, mode: str = "pro", min_confidence: Optional[float] = None) -> List[Dict[str, Any]]:
        """
        Live-computed view of learned patterns -- never a cached score.
        Pro Mode: one row per (merchant_key, category). Simple Mode: rows
        sharing (merchant_display, category) are pooled -- occurrences
        summed, rating is 'green' only if every underlying granular row is
        'green' (a straggler direct-Pro rating shouldn't overstate a
        pooled view's confidence). Blacklisted (merchant_key, category)
        pairs are excluded entirely; patterns below
        MERCHANT_MEMORY_MIN_OCCURRENCES never surface, regardless of how
        high a raw ratio would otherwise compute.
        """
        conn, cur = self._connect()
        try:
            cur.execute("SELECT merchant_key, category FROM sql_merchant_blacklist")
            blacklisted = set(cur.fetchall())

            cur.execute(
                "SELECT merchant_key, merchant_display, category, occurrences, rating, promoted_rule_id "
                "FROM sql_merchant_pattern"
            )
            raw_rows = cur.fetchall()
        finally:
            conn.close()

        raw_rows = [r for r in raw_rows if (r[0], r[2]) not in blacklisted]

        # merchant_key -> total occurrences across ALL its categories --
        # consistency_ratio's denominator, computed here, never stored.
        key_totals: Dict[str, int] = {}
        for merchant_key, _disp, _cat, occurrences, _rating, _promo in raw_rows:
            key_totals[merchant_key] = key_totals.get(merchant_key, 0) + occurrences

        results: List[Dict[str, Any]] = []

        if mode == "simple":
            pooled: Dict[Tuple[str, str], Dict[str, Any]] = {}
            for merchant_key, merchant_display, category, occurrences, rating, promoted_rule_id in raw_rows:
                entry = pooled.setdefault((merchant_display, category), {
                    "occurrences": 0, "all_green": True,
                    "promoted_rule_id": None, "merchant_keys": [],
                })
                entry["occurrences"] += occurrences
                entry["all_green"] = entry["all_green"] and (rating == "green")
                entry["merchant_keys"].append(merchant_key)
                if promoted_rule_id is not None:
                    entry["promoted_rule_id"] = promoted_rule_id

            for (merchant_display, category), entry in pooled.items():
                total = sum(key_totals[k] for k in set(entry["merchant_keys"]))
                row = self._confidence_row(
                    merchant_key=None, merchant_display=merchant_display, category=category,
                    count_this_category=entry["occurrences"], count_total=total,
                    rating="green" if entry["all_green"] else "yellow",
                    promoted_rule_id=entry["promoted_rule_id"],
                )
                # Read-path enhancement: the pooled row covers granular
                # patterns; expose them so Simple Mode can disclose the
                # fan-out scope and the user can see/re-rate individual rows.
                # No storage change; existing consumers don't read these keys.
                row["merchant_keys"] = sorted(set(entry["merchant_keys"]))
                row["pooled_count"] = len(row["merchant_keys"])
                results.append(row)
        else:
            for merchant_key, merchant_display, category, occurrences, rating, promoted_rule_id in raw_rows:
                results.append(self._confidence_row(
                    merchant_key=merchant_key, merchant_display=merchant_display, category=category,
                    count_this_category=occurrences, count_total=key_totals[merchant_key],
                    rating=rating, promoted_rule_id=promoted_rule_id,
                ))

        results = [r for r in results if r["occurrences"] >= MERCHANT_MEMORY_MIN_OCCURRENCES]
        if min_confidence is not None:
            results = [r for r in results if r["final_confidence"] >= min_confidence]
        return sorted(results, key=lambda r: r["final_confidence"], reverse=True)

    def get_last_transaction(self) -> Optional[Transaction]:
        """
        The most recently posted transaction, with real line ids attached.
        record_transaction() intentionally still returns (bool, str) --
        changing that would ripple through every existing caller -- so
        this is how a caller that needs the new tx_id/line ids (e.g. to
        record a merchant draft right after posting) gets them, without
        touching that contract. Only meaningful immediately after a
        successful, non-batched record_transaction() call: during an
        active sync-transaction batch, newly posted transactions aren't
        appended to self.transactions until the whole batch commits.
        """
        with _state_guard(self):
            return self.transactions[-1] if self.transactions else None
    def get_pattern(self, merchant_key: str, category: str) -> Optional[Dict[str, Any]]:
        """
        Confidence view for one exact (merchant_key, category) pair.
        Used by UI surfaces that already know which category a
        transaction is about to post to (e.g. the reconcile/merge
        dialog's confidence tag) and want live confidence for
        specifically that pairing -- as opposed to
        get_best_suggestion_for_merchant's "what's the best category
        overall for this merchant." Returns None if there's no pattern
        row for this pair, or if it's blacklisted.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT occurrences, rating, promoted_rule_id FROM sql_merchant_pattern "
                "WHERE merchant_key = ? AND category = ?",
                (merchant_key, category),
            )
            row = cur.fetchone()
            if not row:
                return None
            cur.execute(
                "SELECT 1 FROM sql_merchant_blacklist WHERE merchant_key = ? AND category = ?",
                (merchant_key, category),
            )
            if cur.fetchone():
                return None
            cur.execute(
                "SELECT SUM(occurrences) FROM sql_merchant_pattern WHERE merchant_key = ?",
                (merchant_key,),
            )
            count_total = cur.fetchone()[0] or 0
        finally:
            conn.close()
        occurrences, rating, promoted_rule_id = row
        if occurrences < MERCHANT_MEMORY_MIN_OCCURRENCES:
            return None
        return self._confidence_row(merchant_key, None, category, occurrences, count_total, rating, promoted_rule_id)

    def get_best_suggestion_for_merchant(self, merchant_key: str) -> Optional[Dict[str, Any]]:
        """
        Best current merchant-memory suggestion for one granular
        merchant_key -- used to populate a merchant_draft's
        category_suggested at import time. Deliberately independent of
        Simple/Pro mode and of category_rules: those are separate
        signals from "what has this exact merchant_key been categorized
        as before." Returns None if nothing clears the minimum
        occurrence floor, or every candidate category for this
        merchant_key is blacklisted.
        """
        if not merchant_key:
            return None
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT category, occurrences, rating, promoted_rule_id FROM sql_merchant_pattern "
                "WHERE merchant_key = ?",
                (merchant_key,),
            )
            rows = cur.fetchall()
            if not rows:
                return None
            cur.execute(
                "SELECT category FROM sql_merchant_blacklist WHERE merchant_key = ?",
                (merchant_key,),
            )
            blacklisted_categories = {r[0] for r in cur.fetchall()}
        finally:
            conn.close()

        rows = [r for r in rows if r[0] not in blacklisted_categories]
        if not rows:
            return None
        count_total = sum(r[1] for r in rows)
        candidates = [
            self._confidence_row(merchant_key, None, category, occurrences, count_total, rating, promoted_rule_id)
            for category, occurrences, rating, promoted_rule_id in rows
        ]
        candidates = [c for c in candidates if c["occurrences"] >= MERCHANT_MEMORY_MIN_OCCURRENCES]
        if not candidates:
            return None
        return max(candidates, key=lambda c: c["final_confidence"])

    # ---------------- Recurring Charges ----------------
    #
    # Mirrors the Merchant Memory lifecycle -- stage a draft, let the
    # user confirm it, promote it to a pattern, blacklist it when it's
    # a false positive, and always keep the blacklist reversible --
    # but over its own tables. The two subsystems deliberately do NOT
    # share tables: sql_merchant_pattern is keyed
    # UNIQUE(merchant_key, category) and its confidence denominator is
    # SUM(occurrences) per merchant_key, so folding recurring rows
    # into it would both lose multiple cadences for one merchant and
    # silently corrupt the merchant-memory confidence score.

    def _recurring_charge_rows(self) -> List[Dict[str, Any]]:
        """
        Build the plain-data evidence the recurring engine consumes.

        One row per (transaction, expense category): a split
        transaction that touches the same category twice is merged into
        a single occurrence, so a charge is counted once rather than
        once per line.

        Voided transactions are skipped. The ledger keeps them for
        audit and posts an explicit reversal alongside them, so
        counting a voided charge would teach the detector that a
        cancelled subscription recurs.
        """
        rows: List[Dict[str, Any]] = []
        for tx in self.transactions:
            if tx.is_voided:
                continue

            amounts: Dict[str, Decimal] = {}
            for line in tx.lines:
                account = self.accounts.get(line.account_name)
                if account is None or account.account_type != "Expense":
                    continue
                if line.dr <= 0:
                    continue
                amounts[line.account_name] = amounts.get(line.account_name, ZERO) + line.dr
            if not amounts:
                continue

            merchant_key, merchant_display = normalize_merchant(tx.description or "")
            if not merchant_key:
                continue

            for category, amount in amounts.items():
                if amount <= 0:
                    continue
                rows.append({
                    "tx_id": tx.id,
                    "date": tx.date,
                    "merchant_key": merchant_key,
                    "merchant_display": merchant_display,
                    "category": category,
                    "amount": amount,
                })
        return rows

    def refresh_recurring_candidates(self) -> List[Dict[str, Any]]:
        """
        Re-run recurring detection and stage or refresh what it finds.

        This is where new *evidence* enters the recurring subsystem --
        the counterpart to confirm_merchant_draft being called from
        mark_reconciled(). Reconciling a transaction can extend a
        staged candidate's evidence set, or advance an already
        confirmed pattern's occurrence count and next-expected date.

        What it deliberately does NOT do is promote a draft into a
        pattern. A recurring claim is about the future ("this will
        charge again next month"), so reconciling one charge does not
        vouch for it -- the user confirms that in the Recurring tab.

        Never touches the accounting ledger, never changes a rating,
        and never creates a pattern on its own.
        """
        try:
            candidates = detect_recurring_candidates(self._recurring_charge_rows())
        except Exception:
            logger.exception("Recurring detection: candidate scan failed")
            return []

        blacklisted = {
            (r["merchant_key"], r["category"], r["interval"])
            for r in self.get_recurring_blacklist()
        }
        confirmed = {
            (r["merchant_key"], r["category"], r["interval"])
            for r in self.get_recurring_patterns()
        }

        staged = set()
        for cand in candidates:
            key = (cand["merchant_key"], cand["category"], cand["interval"])
            if key in blacklisted:
                continue
            staged.add(key)
            if key in confirmed:
                # A confirmed pattern is not re-suggested; it is
                # refreshed, so a new matching charge advances its
                # occurrence count and next-expected date. The rating
                # is never touched here -- exactly as Merchant Memory
                # leaves a rating alone when the counts move.
                self._refresh_confirmed_pattern(cand)
            else:
                self.record_recurring_draft(cand)

        # Drop staged candidates the evidence no longer supports, so
        # the review list always reflects what the detector actually
        # believes right now.
        self._prune_recurring_drafts(staged)
        return candidates

    def _refresh_confirmed_pattern(self, candidate: Dict[str, Any]) -> None:
        """Advance a confirmed pattern's statistics from fresh evidence."""
        conn, cur = self._connect()
        try:
            cur.execute(
                "UPDATE sql_recurring_pattern SET "
                "expected_amount = ?, amount_variance = ?, expected_next_date = ?, "
                "occurrences = ?, interval_regularity = ?, last_seen_at = ?, updated_at = ? "
                "WHERE merchant_key = ? AND category = ? AND interval = ? "
                "AND source = 'auto_detected'",
                (
                    str(candidate["expected_amount"]),
                    str(candidate["amount_variance"]),
                    candidate["expected_next_date"],
                    candidate["occurrences"],
                    candidate["interval_regularity"],
                    datetime.now().isoformat(timespec="seconds"),
                    datetime.now().isoformat(timespec="seconds"),
                    candidate["merchant_key"],
                    candidate["category"],
                    candidate["interval"],
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            conn.close()

    def _prune_recurring_drafts(self, keep: set) -> None:
        """Delete staged candidates that are no longer supported by evidence."""
        conn, cur = self._connect()
        try:
            cur.execute("SELECT merchant_key, category, interval FROM sql_recurring_draft")
            stale = [r for r in cur.fetchall() if (r[0], r[1], r[2]) not in keep]
            for merchant_key, category, interval in stale:
                cur.execute(
                    "DELETE FROM sql_recurring_draft "
                    "WHERE merchant_key = ? AND category = ? AND interval = ?",
                    (merchant_key, category, interval),
                )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            conn.close()

    def record_recurring_draft(self, candidate: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Stage a detected candidate for review.

        Mirrors record_merchant_draft: staging only, zero risk, never
        touches ledger math, and safe to call repeatedly for the same
        triple -- it refreshes the row rather than duplicating it.

        Takes a candidate dict as produced by
        recurring_engine.detect_recurring_candidates().
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT INTO sql_recurring_draft "
                "(merchant_key, merchant_display, category, interval, expected_amount, "
                " amount_variance, expected_next_date, occurrences, interval_regularity, "
                " evidence_dates, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(merchant_key, category, interval) DO UPDATE SET "
                "merchant_display = excluded.merchant_display, "
                "expected_amount = excluded.expected_amount, "
                "amount_variance = excluded.amount_variance, "
                "expected_next_date = excluded.expected_next_date, "
                "occurrences = excluded.occurrences, "
                "interval_regularity = excluded.interval_regularity, "
                "evidence_dates = excluded.evidence_dates, "
                "created_at = excluded.created_at",
                (
                    candidate["merchant_key"],
                    candidate["merchant_display"],
                    candidate["category"],
                    candidate["interval"],
                    str(candidate["expected_amount"]),
                    str(candidate["amount_variance"]),
                    candidate["expected_next_date"],
                    candidate["occurrences"],
                    candidate["interval_regularity"],
                    json.dumps(candidate.get("evidence_dates") or []),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Recurring candidate staged for review."

    def confirm_recurring_draft(self, merchant_key: str, category: str, interval: str) -> Tuple[bool, str]:
        """
        Promote a staged candidate into a confirmed pattern.

        The user act that makes a recurring claim real. Mirrors
        confirm_merchant_draft: the draft row is consumed and the
        pattern row is created -- but, exactly as in Merchant Memory,
        the rating is never touched here. A promotion is a data point,
        not a Green vouch; the user rates the pattern separately.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT merchant_display, expected_amount, amount_variance, expected_next_date, "
                "occurrences, interval_regularity FROM sql_recurring_draft "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (merchant_key, category, interval),
            )
            row = cur.fetchone()
            if not row:
                return False, "No recurring candidate found for this pattern."

            (merchant_display, expected_amount, amount_variance,
             expected_next_date, occurrences, interval_regularity) = row

            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_recurring_pattern "
                "(merchant_key, merchant_display, category, interval, expected_amount, "
                " amount_variance, expected_next_date, occurrences, interval_regularity, "
                " rating, user_declared, source, first_seen_at, last_seen_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'yellow', 0, 'auto_detected', ?, ?, ?, ?) "
                "ON CONFLICT(merchant_key, category, interval) DO UPDATE SET "
                "merchant_display = excluded.merchant_display, "
                "expected_amount = excluded.expected_amount, "
                "amount_variance = excluded.amount_variance, "
                "expected_next_date = excluded.expected_next_date, "
                "occurrences = excluded.occurrences, "
                "interval_regularity = excluded.interval_regularity, "
                "last_seen_at = excluded.last_seen_at, "
                "updated_at = excluded.updated_at",
                (merchant_key, merchant_display, category, interval, expected_amount,
                 amount_variance, expected_next_date, occurrences, interval_regularity,
                 now, now, now, now),
            )
            cur.execute(
                "DELETE FROM sql_recurring_draft "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (merchant_key, category, interval),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Recurring pattern confirmed."

    def rate_recurring_pattern(self, merchant_key: str, category: str, interval: str,
                               rating: str) -> Tuple[bool, str]:
        """
        Apply a Green/Yellow rating. Mirrors rate_pattern: Red is not a
        rating here, it is reject_recurring.
        """
        if rating not in ("green", "yellow"):
            return False, "rating must be 'green' or 'yellow' (use reject_recurring for Red)."

        conn, cur = self._connect()
        try:
            cur.execute(
                "UPDATE sql_recurring_pattern SET rating = ?, updated_at = ? "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (rating, datetime.now().isoformat(timespec="seconds"),
                 merchant_key, category, interval),
            )
            affected = cur.rowcount
            if affected == 0:
                conn.rollback()
                return False, "Recurring pattern not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, f"Rated {affected} pattern(s) '{rating}'."

    def reject_recurring(self, merchant_key: str, category: str, interval: str) -> Tuple[bool, str]:
        """
        Red: 'this is not recurring.' Deletes the pattern row and any
        staged draft, and blacklists the triple so it cannot quietly
        resurface once the evidence piles back up.

        Mirrors reject_pattern, with one addition: a recurring
        candidate can be dismissed before it is ever promoted, so this
        also clears a staged draft. Either way the triple ends up
        blacklisted -- and the blacklist is reversible, so a user who
        dismisses something by mistake can un-blacklist it and let it
        come back.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "DELETE FROM sql_recurring_pattern "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (merchant_key, category, interval),
            )
            cur.execute(
                "DELETE FROM sql_recurring_draft "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (merchant_key, category, interval),
            )
            cur.execute(
                "INSERT OR IGNORE INTO sql_recurring_blacklist "
                "(merchant_key, category, interval, blacklisted_at) VALUES (?, ?, ?, ?)",
                (merchant_key, category, interval, datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Blacklisted recurring pattern."

    def unblacklist_recurring(self, merchant_key: str, category: str, interval: str) -> Tuple[bool, str]:
        """
        Reverse a blacklist entry. Always single-row/granular, and the
        triple becomes eligible for detection again on the next refresh.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "DELETE FROM sql_recurring_blacklist "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (merchant_key, category, interval),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return False, "Blacklist entry not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Un-blacklisted."

    def get_recurring_blacklist(self) -> List[Dict[str, Any]]:
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT merchant_key, category, interval, blacklisted_at "
                "FROM sql_recurring_blacklist ORDER BY blacklisted_at DESC"
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [{"merchant_key": r[0], "category": r[1], "interval": r[2],
                 "blacklisted_at": r[3]} for r in rows]

    def get_recurring_drafts(self) -> List[Dict[str, Any]]:
        """
        Staged candidates awaiting review, most confident first.

        The confidence shown here is computed live from the stored
        evidence, exactly as it is for confirmed patterns -- a stale
        score is never returned to the user.
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT merchant_key, merchant_display, category, interval, expected_amount, "
                "amount_variance, expected_next_date, occurrences, interval_regularity, "
                "evidence_dates, created_at FROM sql_recurring_draft"
            )
            rows = cur.fetchall()
        finally:
            conn.close()

        results = []
        for (merchant_key, merchant_display, category, interval, expected_amount,
             amount_variance, expected_next_date, occurrences, regularity,
             evidence_json, created_at) in rows:
            stability = amount_stability(money(expected_amount), money(amount_variance))
            confidence = compute_confidence(regularity, stability, occurrences, "yellow")
            try:
                evidence = json.loads(evidence_json) if evidence_json else []
            except (TypeError, ValueError):
                evidence = []
            results.append({
                "merchant_key": merchant_key,
                "merchant_display": merchant_display,
                "category": category,
                "interval": interval,
                "expected_amount": money(expected_amount),
                "amount_variance": money(amount_variance),
                "expected_next_date": expected_next_date,
                "occurrences": occurrences,
                "interval_regularity": regularity,
                "amount_stability": round(stability, 4),
                "confidence": round(confidence, 4),
                "evidence_dates": evidence,
                "created_at": created_at,
            })
        results.sort(key=lambda r: r["confidence"], reverse=True)
        return results

    def get_recurring_patterns(self, min_confidence: Optional[float] = None) -> List[Dict[str, Any]]:
        """
        Live-computed view of confirmed recurring patterns -- never a
        cached score, exactly like get_merchant_patterns.

        Blacklisted triples are excluded entirely. Confidence is
        recomputed from the stored evidence (interval regularity, amount
        stability, occurrence count) and the user's rating on every
        call, so a Green vouch or a newly reconciled occurrence shows
        up immediately.
        """
        conn, cur = self._connect()
        try:
            cur.execute("SELECT merchant_key, category, interval FROM sql_recurring_blacklist")
            blacklisted = set(cur.fetchall())

            cur.execute(
                "SELECT merchant_key, merchant_display, category, interval, expected_amount, "
                "amount_variance, expected_next_date, occurrences, interval_regularity, "
                "rating, user_declared, source, first_seen_at, last_seen_at "
                "FROM sql_recurring_pattern"
            )
            raw_rows = cur.fetchall()
        finally:
            conn.close()

        raw_rows = [r for r in raw_rows if (r[0], r[2], r[3]) not in blacklisted]

        results = []
        for (merchant_key, merchant_display, category, interval, expected_amount,
             amount_variance, expected_next_date, occurrences, regularity, rating,
             user_declared, source, first_seen_at, last_seen_at) in raw_rows:
            expected_amount = money(expected_amount)
            amount_variance = money(amount_variance)
            if source == "user_declared":
                # A declared pattern has no transaction evidence to
                # weigh -- the declaration itself is the evidence.
                stability = 1.0
                confidence = compute_declared_confidence(rating)
            else:
                stability = amount_stability(expected_amount, amount_variance)
                confidence = compute_confidence(regularity, stability, occurrences, rating)
            results.append({
                "merchant_key": merchant_key,
                "merchant_display": merchant_display,
                "category": category,
                "interval": interval,
                "expected_amount": expected_amount,
                "amount_variance": amount_variance,
                "expected_next_date": expected_next_date,
                "occurrences": occurrences,
                "interval_regularity": regularity,
                "amount_stability": round(stability, 4),
                "confidence": round(confidence, 4),
                "rating": rating,
                "user_declared": bool(user_declared),
                "source": source,
                "first_seen_at": first_seen_at,
                "last_seen_at": last_seen_at,
                "can_promote": confidence >= PROMOTE_THRESHOLD,
            })

        if min_confidence is not None:
            results = [r for r in results if r["confidence"] >= min_confidence]
        results.sort(key=lambda r: r["confidence"], reverse=True)
        return results

    def declare_recurring_pattern(self, merchant: str, category: str, interval: str,
                                  amount, expected_next_date: Optional[str]) -> Tuple[bool, str]:
        """
        Record a recurring charge the user declares outright.

        The auto-detector needs a cadence to work with, so a
        subscription that started last month -- one or two payments, no
        pattern to find -- is invisible to it. A declaration is how the
        user says "I know this one recurs"; it is stored as a normal
        pattern with user_declared set, so consumers read it exactly
        like a detected one.

        Declared patterns are the user's own record: the detector
        refreshes detected patterns, but never overwrites a declared
        one.
        """
        if interval not in INTERVALS:
            return False, f"interval must be one of: {', '.join(INTERVALS)}"

        amount = money(amount)
        if amount <= 0:
            return False, "Amount must be greater than zero."

        merchant_key, merchant_display = normalize_merchant(merchant or "")
        if not merchant_key:
            return False, "Merchant could not be interpreted."

        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT 1 FROM sql_recurring_blacklist "
                "WHERE merchant_key = ? AND category = ? AND interval = ?",
                (merchant_key, category, interval),
            )
            if cur.fetchone():
                return False, "This pattern is blacklisted. Un-blacklist it first."

            now = datetime.now().isoformat(timespec="seconds")
            cur.execute(
                "INSERT INTO sql_recurring_pattern "
                "(merchant_key, merchant_display, category, interval, expected_amount, "
                " amount_variance, expected_next_date, occurrences, interval_regularity, "
                " rating, user_declared, source, first_seen_at, last_seen_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, '0.00', ?, 0, 1.0, 'green', 1, 'user_declared', ?, ?, ?, ?) "
                "ON CONFLICT(merchant_key, category, interval) DO UPDATE SET "
                "merchant_display = excluded.merchant_display, "
                "expected_amount = excluded.expected_amount, "
                "expected_next_date = excluded.expected_next_date, "
                "rating = excluded.rating, "
                "user_declared = excluded.user_declared, "
                "source = excluded.source, "
                "updated_at = excluded.updated_at",
                (merchant_key, merchant_display, category, interval, str(amount),
                 expected_next_date, now, now, now, now),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Recurring pattern declared."

    @_locked_read
    def business_income_total(self, start_date: str, end_date: str) -> Decimal:
        """Sum total net income/revenue across all Income accounts within the date range."""
        total = ZERO
        for tx in self.transactions:
            if not (start_date <= tx.date <= end_date):
                continue
            for line in tx.lines:
                acc = self.accounts.get(line.account_name)
                if acc and acc.account_type in ("Income", "Revenue"):
                    total += (line.cr - line.dr)
        return money(total)

    def get_business_expense_transactions(
        self, start_date: str, end_date: str, category_map: Dict[str, List[str]]
    ) -> List[Transaction]:
        """Fetch transactions containing at least one eligible business expense account defined in category_map."""
        eligible_accounts = set()
        for accounts in category_map.values():
            if isinstance(accounts, str):
                accounts = [accounts]
            eligible_accounts.update(entry_account(entry) for entry in accounts)

        txs = self.get_transactions(start_date=start_date, end_date=end_date)
        result = []
        for tx in txs:
            for line in tx.lines:
                acc = self.accounts.get(line.account_name)
                if acc and acc.account_type == "Expense" and line.dr > ZERO:
                    if line.account_name in eligible_accounts:
                        result.append(tx)
                        break
        return result

    @_locked_read
    def aggregate_by_category(
        self, start_date: str, end_date: str, category_map: Dict[str, Any]
    ) -> Dict[str, Decimal]:
        """
        Sum net activity for every account in a category map, preserving
        the account's normal-balance sign. Revenue accounts contribute
        credits-minus-debits; Expense accounts contribute debits-minus-
        credits. Both are therefore POSITIVE in the normal case, so a
        category mixing a Revenue account with an Expense account ADDS
        them. To make an account subtract (e.g. realized losses netting
        against realized gains), give its category_map entry as
        {"account": "<name>", "sign": -1}; "sign" defaults to 1 and
        must be 1 or -1.
        """
        if not category_map:
            return {}

        # Build a reverse lookup: account_name -> category_name
        account_to_category = {}
        account_sign = {}
        for cat, accounts in category_map.items():
            if isinstance(accounts, str):
                accounts = [accounts]
            for entry in accounts:
                if isinstance(entry, str):
                    account_to_category[entry] = cat
                elif isinstance(entry, dict):
                    acct = entry.get("account")
                    if acct:
                        account_to_category[acct] = cat
                        sign = entry.get("sign", 1)
                        if isinstance(sign, bool) or sign not in (1, -1):
                            raise ValueError(
                                f"category_map entry for account '{acct}' has sign {sign!r}; "
                                f"it must be 1 or -1."
                            )
                        account_sign[acct] = sign

        totals = {cat: ZERO for cat in category_map.keys()}

        # Get all transactions in the date range
        txs = self.get_transactions(start_date=start_date, end_date=end_date)

        for tx in txs:
            for line in tx.lines:
                if line.account_name not in account_to_category:
                    continue

                acc = self.accounts.get(line.account_name)
                if not acc:
                    continue

                # Determine normal balance sign per the brief:
                # DR normal (Asset, Expense): dr - cr
                # CR normal (Liability, Equity, Revenue): cr - dr
                if acc.NORMAL_BALANCES[acc.account_type] == "DR":
                    net_activity = line.dr - line.cr
                else:
                    net_activity = line.cr - line.dr

                cat = account_to_category[line.account_name]
                totals[cat] += net_activity * account_sign.get(line.account_name, 1)

        return {k: money(v) for k, v in totals.items()}

    def expenses_by_category(
        self, start_date: str, end_date: str, category_map: Dict[str, List[str]]
    ) -> Dict[str, Decimal]:
        """
        Thin wrapper around aggregate_by_category, strictly filtered to
        Expense accounts to preserve legacy behavior for XLSX exports
        and older UI components.
        """
        if not category_map:
            return {}

        # Filter the map to only include actual Expense accounts, keeping each
        # entry's signed shape so a subtract entry still subtracts downstream
        # (aggregate_by_category applies the sign).
        expense_map = {}
        for cat, accounts in category_map.items():
            if isinstance(accounts, str):
                accounts = [accounts]
            exp_accs = []
            for entry in accounts:
                acc_name = entry_account(entry)
                if acc_name in self.accounts and self.accounts[acc_name].account_type == "Expense":
                    # Keep the dict shape even for an explicit +1: downstream
                    # readers apply "later entry wins" over this filtered map,
                    # and a stripped +1 can no longer override an earlier -1.
                    exp_accs.append({"account": acc_name,
                                     "sign": entry_sign(entry)})
            if exp_accs:
                expense_map[cat] = exp_accs

        return self.aggregate_by_category(start_date, end_date, expense_map)

    def medical_expenses_total(
        self, start_date: str, end_date: str, medical_accounts: List[str]
    ) -> Decimal:
        """Net medical spending (debits minus credits), so a voided or
        refunded medical expense no longer counts toward the total."""
        if not medical_accounts:
            return ZERO
        total = ZERO
        txs = self.get_transactions(start_date=start_date, end_date=end_date)
        for tx in txs:
            for line in tx.lines:
                acc = self.accounts.get(line.account_name)
                if acc and acc.account_type == "Expense":
                    if line.account_name in medical_accounts:
                        total += line.dr - line.cr
        return money(total)

    def export_tax_report_xlsx(
        self,
        start_date: str,
        end_date: str,
        path: str,
        category_map: Dict[str, List[str]],
        include_medical: bool = True,
        medical_accounts: Optional[List[str]] = None,
    ):
        import pandas as pd

        if medical_accounts is None:
            medical_accounts = []

        income = self.business_income_total(start_date, end_date)
        expenses_by_cat = self.expenses_by_category(start_date, end_date, category_map)
        total_expenses = sum(expenses_by_cat.values(), ZERO)
        net = income - total_expenses

        df_summary = pd.DataFrame([
            {"Metric": "Period Start", "Value": start_date},
            {"Metric": "Period End", "Value": end_date},
            {"Metric": "Gross Business Income", "Value": income},
            {"Metric": "Total Expenses", "Value": total_expenses},
            {"Metric": "Net Business Income (Loss)", "Value": net},
        ])
        df_exp = pd.DataFrame([
            {"Category": cat, "Amount": amt}
            for cat, amt in expenses_by_cat.items()
            if amt != ZERO
        ])

        biz_rows = []
        eligible_accounts = {
            entry_account(entry)
            for accs in category_map.values()
            for entry in (accs if isinstance(accs, list) else [accs])
        }
        # The Summary sheet's Total Expenses applies each category-map entry's
        # "sign" through aggregate_by_category (default +1, a later dict entry
        # wins); the detail itemisation must apply the same account -> sign map
        # or a subtract entry makes the two disagree by twice its amount.
        account_sign = {}
        for accs in category_map.values():
            if isinstance(accs, str):
                accs = [accs]
            for entry in accs:
                if isinstance(entry, dict) and entry.get("account"):
                    account_sign[entry["account"]] = entry.get("sign", 1)
        # Itemise the same signed net activity the Summary sheet uses: debits
        # minus credits. A voided entry is skipped together with the reversal
        # that cancels it -- the pair nets to zero, so leaving both out keeps
        # the detail total equal to the summary. Listing gross debits would
        # overstate refunded and voided expenses.
        for tx in self.get_transactions(start_date=start_date, end_date=end_date):
            if tx.is_voided or tx.reverses_tx_id is not None:
                continue
            for line in tx.lines:
                acc = self.accounts.get(line.account_name)
                if acc and acc.account_type == "Expense":
                    if line.account_name in eligible_accounts:
                        amount = money(
                            (line.dr - line.cr)
                            * account_sign.get(line.account_name, 1)
                        )
                        if amount != ZERO:
                            biz_rows.append({
                                "Date": tx.date,
                                "Description": tx.description,
                                "Account": line.account_name,
                                "Amount": amount,
                            })
        df_biz = pd.DataFrame(biz_rows)

        df_med = None
        if include_medical and medical_accounts:
            med_rows = []
            med_txs = self.get_transactions(start_date=start_date, end_date=end_date)
            # Same signed netting as medical_expenses_total() and the Summary
            # sheet: debit minus credit, with a voided entry and its cancelling
            # reversal both skipped so the detail total matches the total.
            for tx in med_txs:
                if tx.is_voided or tx.reverses_tx_id is not None:
                    continue
                for line in tx.lines:
                    acc = self.accounts.get(line.account_name)
                    if acc and acc.account_type == "Expense":
                        if line.account_name in medical_accounts:
                            amount = money(line.dr - line.cr)
                            if amount != ZERO:
                                med_rows.append({
                                    "Date": tx.date,
                                    "Description": tx.description,
                                    "Account": line.account_name,
                                    "Amount": amount,
                                })
            df_med = pd.DataFrame(med_rows) if med_rows else None

        for df in [df_summary, df_exp, df_biz, df_med]:
            if df is not None and not df.empty:
                for col in df.columns:
                    # Only apply to string/object columns
                    if df[col].dtype == object:
                        df[col] = df[col].apply(_sanitize_for_excel)


        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df_summary.to_excel(writer, sheet_name="Summary", index=False)
            df_exp.to_excel(writer, sheet_name="Expenses_by_Category", index=False)
            df_biz.to_excel(writer, sheet_name="Business_Transactions", index=False)
            if include_medical and df_med is not None:
                df_med.to_excel(writer, sheet_name="Medical_Expenses", index=False)

    @_locked_read
    def get_account_totals(self, account_name: str, start_date: str, end_date: str) -> Tuple[Decimal, Decimal]:
        """
        Returns (total_debits, total_credits) for a specific account
        within a date range. Used by tax templates to calculate totals.
        """
        total_dr = ZERO
        total_cr = ZERO
        for tx in self.get_transactions(start_date=start_date, end_date=end_date, account=account_name):
            for line in tx.lines:
                if line.account_name == account_name:
                    total_dr += line.dr
                    total_cr += line.cr
        return money(total_dr), money(total_cr)

    # ---------------- Multi-currency ----------------
    #
    # Model: every line's dr/cr is a BASE-currency amount. A line posted to a
    # foreign-currency account additionally carries an FxInfo (native amount,
    # rate, rate date, rate source). Rates are looked up ONCE, at posting
    # time, and stored on the line -- historical entries never re-price.

    def get_base_currency(self) -> str:
        return self.base_currency

    def set_base_currency(self, code: str) -> Tuple[bool, str]:
        """Only allowed while the ledger has no transactions (first-run setup)."""
        try:
            code = normalize_currency(code)
        except ValueError as e:
            return False, str(e)
        if code == self.base_currency:
            return True, f"Base currency is already {code}."
        if self.transactions:
            return False, "The base currency can't be changed once transactions exist."
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT INTO sql_ledger_meta (key, value) VALUES ('base_currency', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (code,),
            )
            # Accounts that were explicitly in the new base now simply follow it.
            cur.execute("UPDATE sql_accounts SET currency = NULL WHERE currency = ?", (code,))
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        self._load_from_db()
        return True, f"Base currency set to {code}."

    def get_account_currency(self, account_name: str) -> str:
        if account_name not in self.accounts:
            raise ValueError(f"Account '{account_name}' does not exist.")
        return self.accounts[account_name].currency

    def set_account_currency(self, name: str, currency: str,
                             actor: str = "local user",
                             surface: str = "unknown") -> Tuple[bool, str]:
        if name not in self.accounts:
            return False, "Account does not exist."
        try:
            code = normalize_currency(currency)
        except ValueError as e:
            return False, str(e)
        acc = self.accounts[name]
        if code == acc.currency:
            return True, "No changes made."
        if acc.entries:
            return False, "Can't change the currency of an account that already has transactions."
        if code != self.base_currency and acc.account_type not in ("Asset", "Liability"):
            return False, "Only Asset and Liability accounts can hold a foreign currency."
        conn, cur = self._connect()
        try:
            _begin_write(cur)
            cur.execute("UPDATE sql_accounts SET currency = ? WHERE name = ?",
                        (None if code == self.base_currency else code, name))
            _append_account_event(cur, acc.id, name, "currency", "currency",
                                  acc.currency, code, self._event_time(),
                                  actor, surface, None)
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return False, str(e)
        finally:
            conn.close()
        acc.currency = code
        return True, f"Account '{name}' is now in {code}."

    def _is_foreign_account(self, account_name: str) -> bool:
        return self.accounts[account_name].currency != self.base_currency

    # --- rate table ---

    def set_fx_rate(self, rate_date: str, from_currency: str, to_currency: str, rate: Any,
                    source: str = "manual") -> Tuple[bool, str]:
        """Record (or replace) the rate for one day. rate = to_currency units per 1 from_currency."""
        try:
            datetime.strptime(rate_date, "%Y-%m-%d")
            f, tcode = normalize_currency(from_currency), normalize_currency(to_currency)
            if f == tcode:
                return False, "From and to currencies must differ."
            r = quantize_rate(parse_decimal(rate, "rate"))
            if r <= 0:
                return False, "Rate must be greater than zero."
        except (ValueError, TypeError) as e:
            return False, str(e) if str(e) else "Invalid date. Use YYYY-MM-DD."
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT INTO sql_fx_rates (rate_date, from_currency, to_currency, rate, source, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(rate_date, from_currency, to_currency) DO UPDATE SET "
                "rate = excluded.rate, source = excluded.source, recorded_at = excluded.recorded_at",
                (rate_date, f, tcode, format(r, "f"), source or "manual", datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, f"Rate saved: 1 {f} = {format(r, 'f')} {tcode} on {rate_date}."

    def delete_fx_rate(self, rate_date: str, from_currency: str, to_currency: str) -> Tuple[bool, str]:
        """Safe for history: posted lines keep their own copy of the rate they used."""
        conn, cur = self._connect()
        try:
            cur.execute(
                "DELETE FROM sql_fx_rates WHERE rate_date = ? AND from_currency = ? AND to_currency = ?",
                (rate_date, from_currency.strip().upper(), to_currency.strip().upper()),
            )
            if cur.rowcount == 0:
                return False, "Rate not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Rate deleted."

    def list_fx_rates(self, from_currency: Optional[str] = None, to_currency: Optional[str] = None) -> List[Dict[str, Any]]:
        sql = "SELECT rate_date, from_currency, to_currency, rate, source FROM sql_fx_rates"
        where, params = [], []
        if from_currency:
            where.append("from_currency = ?")
            params.append(from_currency.strip().upper())
        if to_currency:
            where.append("to_currency = ?")
            params.append(to_currency.strip().upper())
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY rate_date DESC, from_currency, to_currency"
        conn, cur = self._connect()
        try:
            cur.execute(sql, params)
            rows = cur.fetchall()
        finally:
            conn.close()
        return [{"rate_date": r[0], "from_currency": r[1], "to_currency": r[2],
                 "rate": Decimal(r[3]), "source": r[4]} for r in rows]

    def get_fx_rate(self, from_currency: str, to_currency: str, on_date: str) -> Optional[FxRate]:
        """
        Nearest rate on or before on_date. Uses the direct pair if present,
        else the inverse pair (1/rate), preferring whichever is more recent.
        Returns None when nothing on or before that date exists.
        """
        f, tcode = normalize_currency(from_currency), normalize_currency(to_currency)
        if f == tcode:
            return FxRate(Decimal(1), on_date, "identity")
        sql = ("SELECT rate_date, rate, source FROM sql_fx_rates "
               "WHERE from_currency = ? AND to_currency = ? AND rate_date <= ? "
               "ORDER BY rate_date DESC LIMIT 1")
        conn, cur = self._connect()
        try:
            cur.execute(sql, (f, tcode, on_date))
            direct = cur.fetchone()
            cur.execute(sql, (tcode, f, on_date))
            inverse = cur.fetchone()
        finally:
            conn.close()
        if direct and (not inverse or direct[0] >= inverse[0]):
            return FxRate(Decimal(direct[1]), direct[0], direct[2], False)
        if inverse:
            return FxRate(quantize_rate(Decimal(1) / Decimal(inverse[1])), inverse[0], inverse[2], True)
        return None

    # --- conversion ---

    @staticmethod
    def _check_date(on_date: str) -> None:
        try:
            datetime.strptime(on_date, "%Y-%m-%d")
        except (ValueError, TypeError):
            raise ValueError("Invalid date format. Use YYYY-MM-DD.")

    def _lookup_rate(self, currency: str, on_date: str, rate: Any = None,
                     rate_source: Optional[str] = None) -> Tuple[Decimal, str, str]:
        """(rate, rate_date, source) for currency -> base. An explicit rate wins over the table."""
        if rate is not None:
            r = quantize_rate(parse_decimal(rate, "rate"))
            if r <= 0:
                raise ValueError("Rate must be greater than zero.")
            return r, on_date, rate_source or "manual"
        found = self.get_fx_rate(currency, self.base_currency, on_date)
        if found is None:
            raise ValueError(
                f"No {currency}->{self.base_currency} rate on or before {on_date}. "
                "Add one with set_fx_rate() or pass rate=."
            )
        return found.rate, found.rate_date, found.source + (" (inverse)" if found.inverted else "")

    def convert_to_base(self, account_name: str, native_amount: Any, on_date: str, rate: Any = None,
                        rate_source: Optional[str] = None) -> Tuple[Decimal, FxInfo]:
        """
        Convert an amount in a foreign-currency account's own currency into base.
        Returns (base_amount, FxInfo) ready to use as a line in record_transaction().
        Raises ValueError (no rate, bad amount, base-currency account, ...).
        """
        if account_name not in self.accounts:
            raise ValueError(f"Account '{account_name}' does not exist.")
        acc = self.accounts[account_name]
        if acc.currency == self.base_currency:
            raise ValueError(f"Account '{account_name}' is in the base currency ({self.base_currency}).")
        self._check_date(on_date)
        native = quantize_native(parse_decimal(native_amount, "amount"), acc.currency)
        if native <= 0:
            raise ValueError("Amount must be greater than zero.")
        r, r_date, src = self._lookup_rate(acc.currency, on_date, rate, rate_source)
        return to_base(native, r), FxInfo(acc.currency, native, r, r_date, src)

    def _validate_fx_line(self, line: TransactionLine) -> Optional[str]:
        """
        Enforce the FX invariants for one line (account must already exist).
        Returns an error message, or None. May normalise line.fx in place
        (quantised native amount and rate).
        """
        acc = self.accounts[line.account_name]
        foreign = acc.currency != self.base_currency
        fx = line.fx
        if not foreign:
            if fx is not None:
                return (f"Account '{line.account_name}' is in the base currency ({self.base_currency}); "
                        "its lines must not carry FX information.")
            return None
        if fx is None:
            return (f"Account '{line.account_name}' is in {acc.currency}. Supply the native amount and rate "
                    "(see convert_to_base() / transfer_funds()).")
        try:
            code = normalize_currency(fx.currency)
            if code != acc.currency:
                return f"Line currency {code} doesn't match account '{line.account_name}' ({acc.currency})."
            native = quantize_native(parse_decimal(fx.native, "native amount"), code)
            rate = quantize_rate(parse_decimal(fx.rate, "rate"))
            datetime.strptime(fx.rate_date, "%Y-%m-%d")
        except (ValueError, TypeError) as e:
            return f"Invalid FX information on '{line.account_name}': {e}"
        if native <= 0 or rate <= 0:
            return f"Native amount and rate must be greater than zero on '{line.account_name}'."
        base_amt = line.dr if line.dr > ZERO else line.cr
        expected = to_base(native, rate)
        if abs(expected - base_amt) > fx_tolerance(native, rate, code):
            return (f"On '{line.account_name}': {native} {code} x {rate} = {expected} {self.base_currency}, "
                    f"but the line's base amount is {base_amt}.")
        line.fx = FxInfo(code, native, rate, fx.rate_date, fx.rate_source or "manual")
        return None

    # --- posting ---

    def post_simple_transaction(self, date: str, description: str, credit_account: str, debit_account: str,
                                amount: Any, rate: Any = None, rate_source: Optional[str] = None) -> Tuple[bool, str]:
        """
        Two-line posting. For base-currency accounts `amount` is in base, exactly as before.
        If ONE of the two accounts is foreign, `amount` is in THAT account's currency and is
        converted at `rate` (or the rate table's nearest-prior rate for `date`).
        If both are foreign, use transfer_funds().
        """
        if credit_account not in self.accounts or debit_account not in self.accounts:
            return False, "One or both accounts do not exist."

        if debit_account == credit_account:
            return False, "Debit and credit accounts must be different."

        cr_foreign = self._is_foreign_account(credit_account)
        dr_foreign = self._is_foreign_account(debit_account)

        if cr_foreign and dr_foreign:
            return False, "Both accounts are in foreign currencies; use transfer_funds()."

        if cr_foreign or dr_foreign:
            fx_account = credit_account if cr_foreign else debit_account
            try:
                base_amt, fx = self.convert_to_base(fx_account, amount, date, rate, rate_source)
            except ValueError as e:
                return False, str(e)
            return self.record_transaction(
                date,
                description,
                [
                    (credit_account, ZERO, base_amt, fx if cr_foreign else None),
                    (debit_account, base_amt, ZERO, fx if dr_foreign else None),
                ],
                surface="simple",
                persist=True
            )

        m_amount = money(amount)
        return self.record_transaction(
            date,
            description,
            [
                (credit_account, ZERO, m_amount),
                (debit_account, m_amount, ZERO)
            ],
            surface="simple",
            persist=True
        )

    def transfer_funds(self, date: str, description: str, from_account: str, to_account: str, amount: Any,
                       to_amount: Any = None, rate: Any = None, rate_source: Optional[str] = None,
                       to_rate: Any = None) -> Tuple[bool, str]:
        """
        Move money between accounts. Two base-currency accounts behave exactly as before.

        Otherwise `amount` is in the FROM account's currency and the entry always balances in base:
          * The sending leg is valued in base at `rate` (or the rate table). For a foreign->base
            transfer you may instead pass `to_amount` = the base amount actually received; the
            sending leg's rate is then implied (don't also pass `rate`).
          * The receiving leg takes that same base value. If the receiving account is foreign,
            pass `to_amount` = what actually landed in its currency (rate implied), or leave it
            out to derive it from `to_rate` / the rate table.
        Any gap between the implied rate and a market rate is an FX gain/loss, handled in a later phase.
        """
        if from_account not in self.accounts or to_account not in self.accounts:
            return False, "One or both accounts do not exist."
        if from_account == to_account:
            return False, "Debit and credit accounts must be different."

        from_foreign = self._is_foreign_account(from_account)
        to_foreign = self._is_foreign_account(to_account)
        if not from_foreign and not to_foreign:
            return self.post_simple_transaction(
                date=date,
                description=description,
                credit_account=from_account,
                debit_account=to_account,
                amount=amount
            )

        try:
            self._check_date(date)
            cur_from = self.accounts[from_account].currency
            cur_to = self.accounts[to_account].currency

            # 1. What leaves the sending account, valued in base.
            if from_foreign:
                if to_amount is not None and not to_foreign:
                    if rate is not None:
                        raise ValueError("Give either rate or to_amount for a transfer into a base-currency "
                                         "account, not both.")
                    base_value = money(parse_decimal(to_amount, "to_amount"))
                    native_out = quantize_native(parse_decimal(amount, "amount"), cur_from)
                    if base_value <= 0 or native_out <= 0:
                        raise ValueError("Amounts must be greater than zero.")
                    fx_from = FxInfo(cur_from, native_out, derive_rate(base_value, native_out), date,
                                     "implied by transfer")
                else:
                    base_value, fx_from = self.convert_to_base(from_account, amount, date, rate, rate_source)
            else:
                base_value = money(parse_decimal(amount, "amount"))
                if base_value <= 0:
                    raise ValueError("Amount must be greater than zero.")
                fx_from = None

            # 2. What arrives, in the receiving account's own currency.
            fx_to = None
            if to_foreign:
                if to_amount is not None:
                    native_in = quantize_native(parse_decimal(to_amount, "to_amount"), cur_to)
                    if native_in <= 0:
                        raise ValueError("Amounts must be greater than zero.")
                    fx_to = FxInfo(cur_to, native_in, derive_rate(base_value, native_in), date,
                                   "implied by transfer")
                elif from_foreign and cur_from == cur_to and to_rate is None:
                    # Same-currency move between two foreign accounts: nothing converts.
                    fx_to = FxInfo(cur_to, fx_from.native, fx_from.rate, fx_from.rate_date, fx_from.rate_source)
                else:
                    r, r_date, src = self._lookup_rate(cur_to, date, to_rate, rate_source)
                    native_in = quantize_native(base_value / r, cur_to)
                    if native_in <= 0:
                        raise ValueError("Amounts must be greater than zero.")
                    fx_to = FxInfo(cur_to, native_in, r, r_date, src)
        except ValueError as e:
            return False, str(e)

        return self.record_transaction(
            date,
            description,
            [
                (from_account, ZERO, base_value, fx_from),
                (to_account, base_value, ZERO, fx_to),
            ],
            persist=True
        )

    def _investment_crypto_lock_message(self, tx_id: int) -> Optional[str]:
        """Investment/crypto modules keep their own per-holding lot
        tables (quantity, cost basis) in sync with specific ledger
        transactions -- see investment_engine.py / crypto_engine.py.
        Editing or voiding one of those transactions through these
        generic methods would silently desync quantity/cost-basis
        tracking from the dollar amounts posted here, with no error to
        signal it happened. If either module's log table exists and
        references this tx_id, redirect the caller to that module's
        own void_last_transaction() instead, which reverses both sides
        together. Fully decoupled from those modules: if investment/
        crypto features have never been used, their log tables don't
        exist and this is a no-op (caught, not raised).
        """
        conn, cur = self._connect()
        try:
            for table in ("sql_investment_tx_log", "sql_crypto_tx_log"):
                try:
                    cur.execute(f"SELECT 1 FROM {table} WHERE tx_id = ? LIMIT 1", (tx_id,))
                    if cur.fetchone():
                        return (
                            "This transaction was created by the Investments/Crypto module. "
                            "Editing or voiding it here would desync it from quantity/cost-basis "
                            "tracking. Use 'Void Most Recent Transaction' on the holding in the "
                            "Investments & Crypto tab instead."
                        )
                except Exception:
                    continue  # table doesn't exist yet -- feature unused, nothing to guard
            return None
        finally:
            conn.close()

    def void_transaction(self, tx_id: int) -> Tuple[bool, str]:
        """
        APPEND-ONLY DELETE: Voids the original transaction by creating a
        perfect reversal (flipping DR/CR) and marking the original as voided.

        Foreign-currency lines are reversed with the SAME native amount and
        the SAME rate as the original, so the reversal cancels it exactly
        in both base and native terms regardless of where rates have moved.
        """
        # A foreign thread must not open a second connection mid-batch: it
        # would block on the batch's write lock or reload memory with the
        # batch's rows still uncommitted. Refuse before touching anything.
        owner_msg = self._batch_owner_violation()
        if owner_msg:
            return False, owner_msg

        guard_msg = self._investment_crypto_lock_message(tx_id)
        if guard_msg:
            return False, guard_msg
        conn, cur = self._connect()
        try:
            # 1. Fetch original state. A row carrying reverses_tx_id is the
            # machine-generated reversal for another transaction. Voiding it
            # would post a reversal-of-reversal that cancels the offset and
            # resurrects the original amount -- while get_transactions_for_account()
            # and the reconciliation matcher hide reversal-tagged rows, so the
            # resurrected balance would be invisible there. A reversal is a
            # closed correction pair and is never voidable or editable.
            cur.execute(
                "SELECT date, description, reconciled, is_voided, reverses_tx_id "
                "FROM sql_transactions WHERE id = ?", (tx_id,))
            row = cur.fetchone()
            if not row:
                return False, "Transaction not found or already voided."
            old_date, old_desc, reconciled, is_voided, reverses_tx_id = row
            if reverses_tx_id is not None:
                return False, (
                    "Cannot void a reversal transaction. Reversals are "
                    "system-generated corrections for an already-voided entry; "
                    "voiding one would resurrect the original amount.")
            if is_voided:
                return False, "Transaction not found or already voided."

            cur.execute("SELECT DISTINCT account_name FROM sql_transaction_lines WHERE tx_id = ?", (tx_id,))
            lock_msg = self.period_lock_violation(old_date, [r[0] for r in cur.fetchall()])
            if lock_msg:
                return False, lock_msg

            if reconciled:
                return False, "Cannot void a reconciled transaction. Unreconcile it first."

            cur.execute(self._LINE_SELECT_SQL, (tx_id,))
            old_lines = [self._line_from_row(r) for r in cur.fetchall()]

            # 2. Create the reversal transaction (flip DR and CR)
            reversal_lines = [TransactionLine(l.account_name, l.cr, l.dr, fx=l.fx) for l in old_lines]
            reversal_desc = f"VOID: {old_desc}"

            cur.execute(
                "INSERT INTO sql_transactions (date, description, imported_id, reconciled, is_voided, reverses_tx_id) "
                "VALUES (?, ?, NULL, 0, 0, ?)",
                (old_date, reversal_desc, tx_id)
            )
            new_tx_id = cur.lastrowid

            for line in reversal_lines:
                cur.execute(self._LINE_INSERT_SQL, self._line_params(new_tx_id, line))

            # 3. Mark original as voided
            cur.execute("UPDATE sql_transactions SET is_voided = 1, reversed_by_tx_id = ? WHERE id = ?", (new_tx_id, tx_id))

            # 4. Log to history (The chain remains unbroken)
            self._log_history(cur, tx_id, "voided", old_date, old_desc, old_lines)
            self._log_history(cur, new_tx_id, "created", old_date, reversal_desc, reversal_lines)

            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

        self._load_from_db()
        return True, "Transaction voided and reversed."

    def edit_transaction(self, tx_id: int, new_date: str, new_description: str, new_lines: List[tuple], reason: Optional[str] = None, imported_id: Optional[str] = None) -> Tuple[bool, str, Optional[int]]:
        """
        APPEND-ONLY EDIT: Voids the original transaction and creates a brand new
        one with the updated details. Preserves the immutable audit trail.

        Returns (ok, msg, new_tx_id); new_tx_id is None on failure.

        new_lines items are (line_id, account, dr, cr) or, for a line on a
        foreign-currency account, (line_id, account, dr, cr, FxInfo).

        imported_id: the statement id (fitid) the corrected row should carry.
        None keeps the original row's id. An import merge passes the incoming
        statement's id so re-parsing that same statement dedupes against the
        merged row instead of importing it again.
        """
        # Same batch-owner rule as void_transaction: refuse a foreign thread
        # before it opens a connection or reloads memory mid-batch.
        owner_msg = self._batch_owner_violation()
        if owner_msg:
            return False, owner_msg, None

        guard_msg = self._investment_crypto_lock_message(tx_id)
        if guard_msg:
            return False, guard_msg, None

        # 1. Validate new lines (same logic as before)
        if len(new_lines) < 2:
            return False, "A transaction must contain at least two lines.", None

        parsed: List[TransactionLine] = []
        try:
            for line_id, acc, dr, cr, *_rest in new_lines:
                dr_val, cr_val = money(dr), money(cr)
                if not dr_val.is_finite() or not cr_val.is_finite():
                    raise ValueError(f"non-finite amount on account '{acc}'")
                # We strip line_id for the new insert
                parsed.append(TransactionLine(acc, dr_val, cr_val, fx=_rest[0] if _rest else None))
        except (InvalidOperation, ValueError, TypeError) as e:
            return False, f"Invalid amount: {e}", None

        for line in parsed:
            if line.dr < ZERO or line.cr < ZERO:
                return False, "Negative amounts not allowed.", None
            if line.dr > ZERO and line.cr > ZERO:
                return False, "Line cannot have both DR and CR.", None
            if line.dr == ZERO and line.cr == ZERO:
                return False, "Line must have DR or CR.", None
            if line.account_name not in self.accounts:
                return False, f"Account '{line.account_name}' does not exist.", None
            fx_msg = self._validate_fx_line(line)
            if fx_msg:
                return False, fx_msg, None

        total_dr = sum((l.dr for l in parsed), ZERO)
        total_cr = sum((l.cr for l in parsed), ZERO)
        if total_dr != total_cr:
            return False, "Transaction out of balance.", None

        lock_msg = self.period_lock_violation(new_date, [l.account_name for l in parsed])
        if lock_msg:
            return False, lock_msg, None

        # The corrected row keeps (or adopts) this imported statement id; it is
        # reported if the unique index refuses it.
        corrected_imp_id: Optional[str] = imported_id
        conn, cur = self._connect()
        try:
            # 2. Fetch original state. A reversal row is a closed correction
            # pair with the transaction it reverses: editing it would break
            # the pair and double-post the difference. Refuse it, like a void.
            cur.execute(
                "SELECT date, description, reconciled, imported_id, is_voided, reverses_tx_id "
                "FROM sql_transactions WHERE id = ?", (tx_id,))
            row = cur.fetchone()
            if not row:
                return False, "Transaction not found or already voided.", None
            old_date, old_desc, reconciled, old_imp_id, is_voided, reverses_tx_id = row
            if reverses_tx_id is not None:
                msg = (
                    "Cannot edit a reversal transaction. Reversals are "
                    "system-generated corrections for an already-voided entry; "
                    "editing one would corrupt the voided pair.")
                return False, msg, None
            if is_voided:
                return False, "Transaction not found or already voided.", None

            cur.execute("SELECT DISTINCT account_name FROM sql_transaction_lines WHERE tx_id = ?", (tx_id,))
            lock_msg = self.period_lock_violation(old_date, [r[0] for r in cur.fetchall()])
            if lock_msg:
                return False, lock_msg, None

            if reconciled:
                return False, "Cannot edit a reconciled transaction. Unreconcile it first.", None

            cur.execute(self._LINE_SELECT_SQL, (tx_id,))
            old_lines = [self._line_from_row(r) for r in cur.fetchall()]

            # 3. Reverse the original with an explicit, fully-counted
            # entry -- the ledger never excludes a posted transaction
            # from balances (see _load_from_db()). is_voided=1 is set
            # on the original purely as a display/audit marker now, not
            # a balance gate -- without this explicit reversal, the
            # original's dollar effect would stay fully counted AND the
            # new corrected transaction below would also count,
            # double-posting the change. Foreign lines reverse at their
            # original native amount and rate.
            reversal_lines = [TransactionLine(l.account_name, l.cr, l.dr, fx=l.fx) for l in old_lines]
            cur.execute(
                "INSERT INTO sql_transactions (date, description, imported_id, reconciled, is_voided, reverses_tx_id, change_reason) "
                "VALUES (?, ?, NULL, 0, 0, ?, ?)",
                (old_date, f"Reversal (edited): {old_desc}", tx_id, reason)
            )
            reversal_tx_id = cur.lastrowid
            for line in reversal_lines:
                cur.execute(self._LINE_INSERT_SQL, self._line_params(reversal_tx_id, line))
            cur.execute("UPDATE sql_transactions SET is_voided = 1, reversed_by_tx_id = ? WHERE id = ?", (reversal_tx_id, tx_id))

            # 4. Insert new transaction (the corrected version). It is NOT
            # a reversal: reverses_tx_id stays NULL so the Home/Money/matcher
            # consumers (which hide reversal-tagged rows) keep showing it.
            # Only the offsetting reversal row above carries that tag.
            # The caller may supply the incoming statement's fitid; otherwise
            # the corrected row keeps the original row's id.
            corrected_imp_id = imported_id if imported_id is not None else old_imp_id
            cur.execute(
                "INSERT INTO sql_transactions (date, description, imported_id, reconciled, is_voided, reverses_tx_id, change_reason) "
                "VALUES (?, ?, ?, 0, 0, NULL, ?)",
                (new_date, new_description, corrected_imp_id, reason)
            )
            new_tx_id = cur.lastrowid

            for line in parsed:
                cur.execute(self._LINE_INSERT_SQL, self._line_params(new_tx_id, line))

            # 5. Log to history
            self._log_history(cur, tx_id, "voided", old_date, old_desc, old_lines)
            self._log_history(cur, reversal_tx_id, "created", old_date, f"Reversal (edited): {old_desc}", reversal_lines)
            self._log_history(cur, new_tx_id, "created", new_date, new_description, parsed, change_reason=reason)

            conn.commit()
        except Exception as e:
            conn.rollback()
            if corrected_imp_id and self._is_imported_id_conflict(e):
                return (False,
                        f"Duplicate imported transaction ID: {corrected_imp_id}",
                        None)
            return False, str(e), None
        finally:
            conn.close()

        self._load_from_db()
        return True, "Transaction edited (original voided, new created).", new_tx_id

    def verify_audit_chain_integrity(self) -> Tuple[bool, str]:
        """
        Verifies the cryptographic hash chain of the audit trail.
        Returns (is_valid, error_message).
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT id, tx_id, change_type, changed_at, date, description, lines_json, change_reason, prev_hash, row_hash, actor, surface, hash_version, row_mac "
                "FROM sql_transaction_history ORDER BY id ASC"
            )
            rows = cur.fetchall()

            chain_key = self._history_chain_key()
            expected_prev_hash = HISTORY_CHAIN_GENESIS
            expected_anchor = HISTORY_CHAIN_ANCHOR_GENESIS
            for row in rows:
                (hid, tx_id, change_type, changed_at, date, description, lines_json,
                 change_reason, stored_prev_hash, stored_row_hash, actor, surface,
                 hash_version, stored_row_mac) = row

                if stored_prev_hash != expected_prev_hash:
                    return False, f"Chain broken at history ID {hid}: expected prev_hash {expected_prev_hash[:16]}..., got {stored_prev_hash[:16]}..."

                version = int(hash_version or 1)
                if version == 1:
                    payload = f"{tx_id}{change_type}{changed_at}{date}{description}{lines_json}{change_reason or ''}{stored_prev_hash}"
                elif version == 2:
                    payload = _history_payload_v2(
                        tx_id, change_type, changed_at, date, description, lines_json,
                        change_reason, actor or "", surface or "", stored_prev_hash)
                else:
                    return False, f"Unknown history version at ID {hid}."
                computed_hash = hashlib.sha256(payload.encode('utf-8')).hexdigest()

                if computed_hash != stored_row_hash:
                    return False, f"Tampering detected at history ID {hid}: row hash mismatch."

                # The row MAC pins the row's id, version and public hash under
                # the DEK. A rewrite that flips hash_version cannot produce it.
                if not stored_row_mac:
                    return False, (f"Tampering detected at history ID {hid}: "
                                   f"the keyed row MAC is missing.")
                expected_mac = _history_row_mac(chain_key, hid, version,
                                               stored_row_hash)
                if not hmac.compare_digest(str(stored_row_mac), expected_mac):
                    return False, (f"Tampering detected at history ID {hid}: "
                                   f"row MAC mismatch.")

                expected_anchor = _history_chain_anchor(
                    chain_key, expected_anchor, hid, version, stored_row_hash)
                expected_prev_hash = stored_row_hash

            cur.execute("SELECT key, value FROM sql_ledger_meta "
                        "WHERE key LIKE 'history_head_%' OR key = ?",
                        (HISTORY_CHAIN_ANCHOR_META_KEY,))
            head = dict(cur.fetchall())
            if not head:
                return False, "The transaction history head is missing."
            stored_anchor = head.get(HISTORY_CHAIN_ANCHOR_META_KEY)
            if not stored_anchor:
                return False, "The transaction history chain anchor is missing."
            if not hmac.compare_digest(str(stored_anchor), expected_anchor):
                return False, ("The transaction history chain anchor does not "
                               "match the rows (the version sequence was rewritten).")
            if int(head.get("history_head_count", "-1")) != len(rows):
                return False, "The transaction history is missing rows (head count mismatch)."
            expected_head = rows[-1][9] if rows else HISTORY_CHAIN_GENESIS
            if head.get("history_head_hash") != expected_head:
                return False, "The transaction history head does not match."

            ok, account_message = self._verify_account_events(cur)
            if not ok:
                return False, account_message
            return True, (f"Audit chain verified. {len(rows)} entries intact. "
                          f"{account_message}")
        finally:
            conn.close()

    def record_chain_verification(self, ok: bool, message: str) -> str:
        """Persist the last chain-verification result where the audit tab reads it.

        The audit reader has always read this key; until now nothing wrote it.
        Returns the stored text so the caller can show exactly what was saved.
        """
        status = (f"{datetime.now().strftime('%Y-%m-%d %H:%M')} — "
                  f"{'passed' if ok else 'FAILED'} — {message}")
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT OR REPLACE INTO sql_ledger_meta (key, value) VALUES (?, ?)",
                (ACCOUNT_VERIFY_META_KEY, status))
            # Sign the verdict with the DEK-derived key: the value alone is
            # unprotected, so an editor could otherwise rewrite "passed".
            cur.execute(
                "INSERT OR REPLACE INTO sql_ledger_meta (key, value) VALUES (?, ?)",
                (ACCOUNT_VERIFY_MAC_KEY, verdict_mac(self.dek_hex, status)))
            conn.commit()
        finally:
            conn.close()
        return status

    def _verify_account_events(self, cur) -> Tuple[bool, str]:
        """Walk the account-event chain and compare it with the stored head."""
        try:
            cur.execute(
                "SELECT id, account_id, stored_name, event, field, old_value, "
                "new_value, changed_at, actor, surface, reason, prev_hash, row_hash "
                "FROM sql_account_events ORDER BY id ASC")
            rows = cur.fetchall()
        except Exception:
            return False, "The account event log is missing."
        expected_prev = ACCOUNT_CHAIN_GENESIS
        for row in rows:
            (event_id, account_id, stored_name, event, field, old_value,
             new_value, changed_at, actor, surface, reason, stored_prev,
             stored_hash) = row
            if stored_prev != expected_prev:
                return False, f"Account chain broken at event ID {event_id}."
            payload = _account_event_payload(
                account_id, stored_name, event, field, old_value, new_value,
                changed_at, actor, surface, reason, stored_prev)
            if hashlib.sha256(payload.encode("utf-8")).hexdigest() != stored_hash:
                return False, (
                    f"Tampering detected in the account log at event ID {event_id}.")
            expected_prev = stored_hash
        cur.execute("SELECT key, value FROM sql_ledger_meta "
                    "WHERE key LIKE 'account_head_%'")
        head = dict(cur.fetchall())
        if not head:
            return False, "The account chain head is missing."
        if int(head.get("account_head_count", "-1")) != len(rows):
            return False, "The account event log is missing rows (head count mismatch)."
        expected_head = rows[-1][12] if rows else ACCOUNT_CHAIN_GENESIS
        if head.get("account_head_hash") != expected_head:
            return False, "The account chain head does not match."
        return True, f"Account chain verified. {len(rows)} entries intact."

    def reassign_account(
        self,
        old_account: str,
        new_account: str,
        imported_only: bool = True,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """
        Bulk-move every transaction LINE currently posted to `old_account`
        over to `new_account`. Relabels the account only -- debit/credit
        values are left exactly as they were.

        Built for the "QFX import landed everything in the wrong account"
        case: editing hundreds of misfiled transactions one at a time via
        update_transaction() is impractical, and there was previously no
        way to fix a bad import short of deleting it entirely.

        IMPORTANT -- this does NOT and should NOT try to "fix" debit/credit
        direction. An earlier version of this method had a flip_dr_cr
        option; it's been removed after testing showed it corrupts the
        ledger. Flipping one line's dr/cr without symmetrically adjusting
        the transaction's OTHER line breaks the balance invariant outright
        (total dr must equal total cr WITHIN each transaction, not just
        across the whole ledger). Beyond that bug, whether a line's
        direction is even "wrong" depends on whether that specific
        transaction was a deposit or a withdrawal -- a blanket batch-level
        flip can't know that, and would get roughly half of any mixed
        batch backwards.

        If some of the misfiled transactions also have the wrong
        debit/credit direction (check this against the real statement --
        an account should be debited when money entered it and credited
        when money left, regardless of the account's type label), fix
        those specific transactions individually with update_transaction(),
        which validates balance on every call. Use THIS method only to
        correct the account label in bulk; use that one for anything
        needing a direction correction.

        imported_only=True (the default) restricts this to lines whose
        parent transaction has a non-null imported_id, so a bad import
        can be corrected without also touching manually-entered
        transactions that happen to share the same (correct) account
        name. Pass False to widen it if you actually want everything.

        date_from/date_to (inclusive, "YYYY-MM-DD") let you scope to a
        specific statement's date range if imported_only alone isn't
        precise enough.

        Every affected transaction gets a normal "updated" history entry
        (old state logged before the change), exactly like a manual edit
        through update_transaction() would -- this is a bulk *edit*, not
        a special bypass of the audit trail.
        """
        # A foreign thread must not open a second connection mid-batch (the
        # bulk rewrite and its reload would race the batch's uncommitted rows).
        owner_msg = self._batch_owner_violation()
        if owner_msg:
            return False, owner_msg

        if new_account not in self.accounts:
            return False, f"Account '{new_account}' does not exist."
        if old_account == new_account:
            return False, "Old and new account are the same; nothing to do."
        _old_acc = self.accounts.get(old_account)
        if _old_acc is not None and _old_acc.currency != self.accounts[new_account].currency:
            return False, (
                f"'{old_account}' is in {_old_acc.currency} but '{new_account}' is in "
                f"{self.accounts[new_account].currency}. Lines can't be relabelled across currencies; "
                "void and re-post them instead."
            )

        conn, cur = self._connect()
        try:
            query = (
                "SELECT DISTINCT stl.tx_id FROM sql_transaction_lines stl "
                "JOIN sql_transactions st ON st.id = stl.tx_id "
                "WHERE stl.account_name = ?"
            )
            params: list = [old_account]
            if imported_only:
                query += " AND st.imported_id IS NOT NULL"
            if date_from:
                query += " AND st.date >= ?"
                params.append(date_from)
            if date_to:
                query += " AND st.date <= ?"
                params.append(date_to)

            cur.execute(query, params)
            tx_ids = [row[0] for row in cur.fetchall()]

            if not tx_ids:
                return True, f"No matching transactions found on '{old_account}'; nothing changed."

            # Locked periods: bulk relabelling is all-or-nothing, so check
            # every affected transaction (old accounts AND the new one)
            # before logging or changing anything.
            blocked = 0
            for tx_id in tx_ids:
                snap = self._fetch_transaction_snapshot(cur, tx_id)
                if snap is None:
                    continue
                snap_date, _, snap_lines = snap
                accs = {l.account_name for l in snap_lines} | {new_account}
                if self.period_lock_violation(snap_date, accs):
                    blocked += 1
            if blocked:
                return False, (
                    f"{blocked} of the {len(tx_ids)} matching transaction(s) fall in a locked "
                    "period; nothing was changed. Narrow the date range or reopen the period."
                )

            for tx_id in tx_ids:
                snapshot = self._fetch_transaction_snapshot(cur, tx_id)
                if snapshot is None:
                    continue  # shouldn't happen given the JOIN above, but stay defensive
                old_date, old_description, old_lines = snapshot
                self._log_history(cur, tx_id, "updated", old_date, old_description, old_lines)

            id_placeholders = ",".join("?" for _ in tx_ids)
            cur.execute(
                "UPDATE sql_transaction_lines SET account_name = ? "
                "WHERE account_name = ? AND tx_id IN ({})".format(id_placeholders),
                [new_account, old_account] + tx_ids,
            )
            affected_lines = cur.rowcount
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

        self._load_from_db()
        return True, (
            f"Reassigned {affected_lines} line(s) across {len(tx_ids)} transaction(s) "
            f"from '{old_account}' to '{new_account}'."
        )

    @_locked_read
    def income_statement_data(self, start_date: str, end_date: str) -> Dict[str, Any]:
        """
        Raw account activity grouped for the income statement builder.

        Each group is a list of (account_name, signed_amount). Revenue is
        positive (credit-normal), expenses are stored as negative values
        (their debit balance, negated) so the builder's arithmetic is
        plain addition.

        Account grouping derives from the account's `report_line` and its
        subcategory via REPORT_LINE_TO_SUBCATEGORY. Accounts with no
        report line land in "other_unclassified" for expenses and
        "other_revenue" for revenue.
        """
        # Validate dates
        try:
            datetime.strptime(start_date, "%Y-%m-%d")
            datetime.strptime(end_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Invalid date format (use YYYY-MM-DD).")

        # Initialize all groups
        groups: Dict[str, List[Tuple[str, Decimal]]] = {
            "operating_revenue": [],
            "non_operating_revenue": [],
            "other_revenue": [],
            "cogs": [],
            "operating_expenses": [],
            "depreciation": [],
            "interest_and_bank": [],
            "income_tax": [],
            "other_unclassified": [],
            "investment_income": [],
            "investment_losses": [],
        }

        # Accumulate per account
        account_totals: Dict[str, Decimal] = {}

        txs = self.get_transactions(start_date=start_date, end_date=end_date)
        for tx in txs:
            for line in tx.lines:
                acc = self.accounts.get(line.account_name)
                if acc is None:
                    continue
                if acc.account_type == "Revenue":
                    amt = line.cr - line.dr
                elif acc.account_type == "Expense":
                    # Store as negative (expense reduces net income)
                    amt = -(line.dr - line.cr)
                else:
                    continue
                account_totals[line.account_name] = account_totals.get(
                    line.account_name, ZERO
                ) + amt

        # Assign each account to a group
        for name, amt in account_totals.items():
            if amt == ZERO:
                continue
            acc = self.accounts[name]
            sub = acc.subcategory  # None if no report_line set

            if acc.account_type == "Revenue":
                if sub == "Operating Revenue":
                    groups["operating_revenue"].append((name, money(amt)))
                elif sub == "Non-Operating Revenue":
                    groups["non_operating_revenue"].append((name, money(amt)))
                elif sub in ("Investment Income", "Crypto Income"):
                    groups["investment_income"].append((name, money(amt)))
                else:
                    # Includes "Other Income" subcategory AND unclassified
                    # revenue accounts -- both belong under Other Income on
                    # the statement.
                    groups["other_revenue"].append((name, money(amt)))
            else:  # Expense
                if sub == "Cost of Goods Sold":
                    groups["cogs"].append((name, money(amt)))
                elif sub == "Operating Expenses":
                    groups["operating_expenses"].append((name, money(amt)))
                elif sub == "Depreciation & Amortization":
                    groups["depreciation"].append((name, money(amt)))
                elif sub == "Interest & Bank Charges":
                    groups["interest_and_bank"].append((name, money(amt)))
                elif sub == "Income Tax":
                    groups["income_tax"].append((name, money(amt)))
                elif sub in ("Investment Losses", "Crypto Losses"):
                    groups["investment_losses"].append((name, money(amt)))
                else:
                    # No report line, or one that isn't a specific P&L
                    # subcategory -- visibly flagged as unclassified so the
                    # user knows to classify the account.
                    groups["other_unclassified"].append((name, money(amt)))

        # Sort each group alphabetically
        for key in groups:
            groups[key].sort(key=lambda t: t[0])

        # Compute totals
        def group_total(key: str) -> Decimal:
            return money(sum((amt for _, amt in groups[key]), ZERO))

        total_revenue = (
            group_total("operating_revenue")
            + group_total("non_operating_revenue")
            + group_total("other_revenue")
        )
        total_cogs = group_total("cogs")
        gross_profit = money(total_revenue + total_cogs)
        total_opex = group_total("operating_expenses")
        operating_income = money(gross_profit + total_opex)
        total_other = (
            group_total("depreciation")
            + group_total("interest_and_bank")
            + group_total("income_tax")
            + group_total("other_unclassified")
            + group_total("investment_income")
            + group_total("investment_losses")
        )
        net_income = money(operating_income + total_other)

        totals = {
            "total_revenue": total_revenue,
            "total_cogs": total_cogs,
            "gross_profit": gross_profit,
            "total_operating_expenses": total_opex,
            "operating_income": operating_income,
            "total_other": total_other,
            "net_income": net_income,
        }

        return {"groups": groups, "totals": totals}

    @_locked_read
    def monthly_income_expense_report(self, year: int, month: int) -> Dict[str, Any]:
        """Income and expenses for a month, netted the way each account type
        normally balances: Revenue credits minus debits, Expense debits minus
        credits. A refund, a void and the reversal an edit posts therefore all
        reduce the figure they belong to, and nothing is counted twice.
        Accounts that net to exactly zero are left out of the by-account maps.
        """
        start = f"{year:04d}-{month:02d}-01"
        last_day = monthrange(year, month)[1]
        end = f"{year:04d}-{month:02d}-{last_day:02d}"
        income_by_account: Dict[str, Decimal] = {}
        expense_by_account: Dict[str, Decimal] = {}
        txs = self.get_transactions(start_date=start, end_date=end)
        for tx in txs:
            for line in tx.lines:
                acc = self.accounts[line.account_name]
                if acc.account_type == "Revenue":
                    income_by_account[line.account_name] = income_by_account.get(line.account_name, ZERO) + line.cr - line.dr
                elif acc.account_type == "Expense":
                    expense_by_account[line.account_name] = expense_by_account.get(line.account_name, ZERO) + line.dr - line.cr
        income_total = sum(income_by_account.values(), ZERO)
        expense_total = sum(expense_by_account.values(), ZERO)
        return {
            "income_total": money(income_total),
            "expense_total": money(expense_total),
            "net": money(income_total - expense_total),
            "income_by_account": {k: money(v) for k, v in income_by_account.items() if money(v) != ZERO},
            "expense_by_account": {k: money(v) for k, v in expense_by_account.items() if money(v) != ZERO}
        }

    def export_monthly_income_expense_xlsx(self, year: int, month: int, path: str):
        import pandas as pd
        data = self.monthly_income_expense_report(year, month)
        df_summary = pd.DataFrame([
            {"Metric": "Year", "Value": year},
            {"Metric": "Month", "Value": month},
            {"Metric": "Total Income", "Value": data["income_total"]},
            {"Metric": "Total Expenses", "Value": data["expense_total"]},
            {"Metric": "Net (Income − Expenses)", "Value": data["net"]},
        ])
        df_inc = pd.DataFrame([{"Account": acc, "Amount": amt} for acc, amt in data["income_by_account"].items()])
        df_exp = pd.DataFrame([{"Account": acc, "Amount": amt} for acc, amt in data["expense_by_account"].items()])
        start = f"{year:04d}-{month:02d}-01"
        last_day = monthrange(year, month)[1]
        end = f"{year:04d}-{month:02d}-{last_day:02d}"
        txs = self.get_transactions(start_date=start, end_date=end)
        tx_rows = []
        for tx in txs:
            for line in tx.lines:
                acc = self.accounts[line.account_name]
                if acc.account_type not in ("Revenue", "Expense"):
                    continue
                amount = line.cr - line.dr if acc.account_type == "Revenue" else line.dr - line.cr
                tx_rows.append({"Date": tx.date, "Description": tx.description, "Account": line.account_name, "Type": acc.account_type, "Amount": amount})
        df_tx = pd.DataFrame(tx_rows)
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df_summary.to_excel(writer, sheet_name="Summary", index=False)
            df_inc.to_excel(writer, sheet_name="Income_by_Account", index=False)
            df_exp.to_excel(writer, sheet_name="Expenses_by_Account", index=False)
            df_tx.to_excel(writer, sheet_name="Transactions", index=False)

    def close(self) -> None:
        """
        Explicit "I'm done with this ledger" hook for callers (main.py's
        first-run setup, ui_main.py's closeEvent).

        GeneralLedger opens a short-lived connection per operation via
        _connect() rather than holding one open for the object's
        lifetime, so there's no persistent connection to release here.
        What still matters on shutdown is durability: flush the WAL into
        the main .db file so the data on disk is fully up to date (and,
        as a safety net, roll back any sync batch left dangling by an
        unclean previous exit) -- both of which checkpoint() already
        does.
        """
        try:
            self.checkpoint()
        except Exception as e:
            logger.warning(f"GeneralLedger.close(): checkpoint failed: {e}")

    def checkpoint(self) -> None:
        """
        Force SQLite to flush the WAL (Write-Ahead Log) into the main
        database file. This guarantees the main .db file is 100%
        up-to-date before operations like backups that read the file
        directly.
        """
        # Safety net: If a sync batch is somehow dangling (e.g. the app
        # was closed mid-sync), roll it back so it doesn't block the
        # checkpoint or cause locking issues.
        if self._active_transaction_conn is not None:
            try:
                self.rollback_transaction()
            except Exception:
                pass

        conn, cur = self._connect()
        try:
            # Check if the database is actually in WAL mode
            cur.execute("PRAGMA journal_mode")
            mode = cur.fetchone()[0]

            if mode.lower() == "wal":
                # TRUNCATE forces a full checkpoint and then truncates
                # the WAL file to 0 bytes, ensuring the main DB file
                # is completely self-contained.
                cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()

    def create_encrypted_backup(self, backup_path: Optional[str] = None) -> Tuple[bool, str]:

        if backup_path is None:
            default_dir = str(BACKUP_DIR)
            os.makedirs(default_dir, exist_ok=True)
            backup_path = os.path.join(default_dir, "ledger_storage_backup.db")

        backup_dir = os.path.dirname(os.path.abspath(backup_path))
        os.makedirs(backup_dir, exist_ok=True)

        if os.path.abspath(backup_path) == os.path.abspath(self.db_path):
            return False, "Backup path cannot be the same as the main data"


        # Export to a sibling scratch file first: the destination is only
        # replaced once a complete, hardened export exists. A failed export
        # therefore leaves the previous backup untouched instead of deleting
        # it and stranding a partial file in its place.
        tmp_path = backup_path + ".tmp"
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            escaped_path = tmp_path.replace("'", "''")
            conn, cur = self._connect()
            try:
                cur.execute(f"ATTACH DATABASE '{escaped_path}' AS backup KEY \"x'{self.dek_hex}'\"")
                cur.execute("SELECT sqlcipher_export('backup')")
                cur.execute("DETACH DATABASE backup")
                conn.commit()
            finally:
                conn.close()
            self._harden_file_permissions(tmp_path)
            os.replace(tmp_path, backup_path)
            return True, f"Encrypted backup created at {backup_path}"
        except Exception as e:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError as cleanup_error:
                logger.warning(
                    "create_encrypted_backup(): could not remove partial backup "
                    f"{tmp_path}: {cleanup_error}"
                )
            return False, str(e)

    # ---------------- Transaction History ----------------

    @staticmethod
    def _history_row_to_dict(row) -> Dict[str, Any]:
        hid, tx_id, change_type, changed_at, date, description, lines_json = row
        return {
            "id": hid,
            "tx_id": tx_id,
            "change_type": change_type,
            "changed_at": changed_at,
            "date": date,
            "description": description,
            "lines": json.loads(lines_json) if lines_json else [],
        }

    def get_transaction_history(self, tx_id: int) -> List[Dict[str, Any]]:
        """
        Return the full change history for a single transaction, oldest
        first: one entry for its creation, and one per subsequent edit
        (or a final one if it was deleted). Each entry is a snapshot of
        what the transaction looked like *before* that change was made
        (or, for "created", how it was first entered).
        """
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT id, tx_id, change_type, changed_at, date, description, lines_json "
                "FROM sql_transaction_history WHERE tx_id = ? ORDER BY id",
                (tx_id,),
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [self._history_row_to_dict(r) for r in rows]

    def get_recent_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Return the most recent transaction changes across the whole ledger (audit-log view)."""
        conn, cur = self._connect()
        try:
            cur.execute(
                "SELECT id, tx_id, change_type, changed_at, date, description, lines_json "
                "FROM sql_transaction_history ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [self._history_row_to_dict(r) for r in rows]

    @_locked_read
    def cleared_balance_as_of(self, account_name: str, as_of_date: str, in_base: bool = False) -> Decimal:
        """
        The ledger's balance for an account considering ONLY transactions
        the user has marked reconciled, dated on or before as_of_date.
        Used for the live 'cleared so far' figure during an interactive
        reconciliation session -- distinct from running_balance_as_of(),
        which includes every transaction regardless of reconciled status
        and backs the separate, automated reconciliation_report() check.

        Returned in the ACCOUNT'S OWN currency by default (that is what a
        statement shows); pass in_base=True for the base-currency value.
        Identical for base-currency accounts.
        """
        if account_name not in self.accounts:
            raise ValueError(f"Account '{account_name}' does not exist.")
        acc = self.accounts[account_name]
        total_dr = ZERO
        total_cr = ZERO
        for tx in self.transactions:
            if not tx.reconciled or tx.date > as_of_date:
                continue
            for line in tx.lines:
                if line.account_name == account_name:
                    total_dr += line.dr if in_base else line.native_dr
                    total_cr += line.cr if in_base else line.native_cr
        bal = total_dr - total_cr if acc.NORMAL_BALANCES[acc.account_type] == "DR" else total_cr - total_dr
        if not in_base and acc.currency != self.base_currency:
            return quantize_native(bal, acc.currency)
        return money(bal)

    def get_transactions_for_account(self, account_name: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> List[Transaction]:
        """
        All non-voided transactions touching a given account, optionally
        bounded by date range, regardless of reconciled state -- used by
        the reconciliation tab to show a full statement window rather than
        only never-reconciled items.

        A voided original and the reversal that cancels it are a closed pair;
        both are left out together. Showing the stale original let it be
        ticked in the reconciliation table and corrupt the cleared balance.
        """
        if account_name not in self.accounts:
            raise ValueError(f"Account '{account_name}' does not exist.")
        results = []
        with _state_guard(self):
            transactions = list(self.transactions)
        for tx in transactions:
            if tx.is_voided or tx.reverses_tx_id:
                continue
            if start_date and tx.date < start_date:
                continue
            if end_date and tx.date > end_date:
                continue
            if any(line.account_name == account_name for line in tx.lines):
                results.append(tx)
        return sorted(results, key=lambda t: t.date)

    def _persist_period_lock(self, account_name: str, new_through: Optional[str], action: str) -> None:
        """Write a lock change and its audit-log row in one DB transaction.
        new_through=None removes the lock. Raises on failure (the mixin only
        updates memory after this returns)."""
        previous = self.period_locks.locked_through(account_name)
        now = datetime.now().isoformat(timespec="seconds")
        conn, cur = self._connect()
        try:
            if new_through is None:
                cur.execute("DELETE FROM sql_period_locks WHERE account_name = ?", (account_name,))
            else:
                cur.execute(
                    "INSERT INTO sql_period_locks (account_name, locked_through, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(account_name) DO UPDATE SET locked_through = excluded.locked_through, "
                    "updated_at = excluded.updated_at",
                    (account_name, new_through, now),
                )
            cur.execute(
                "INSERT INTO sql_period_lock_log (account_name, action, previous_through, new_through, logged_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (account_name, action, previous, new_through, now),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------------- Reconciliation ----------------

    def record_statement_balance(self, account_name: str, date: str, balance: Any, source: Optional[str] = None) -> Tuple[bool, str]:
        """
        Record a bank/card-reported running balance as of a specific
        date for an account -- a "checkpoint" the ledger's own computed
        balance can later be reconciled against. Typically called once
        per imported statement line that includes a balance column.
        """
        if account_name not in self.accounts:
            return False, f"Account '{account_name}' does not exist."
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except (ValueError, TypeError):
            return False, "Invalid date format. Use YYYY-MM-DD."
        if balance is None:
            return False, "No balance provided."

        # A statement balance is in the account's own currency.
        try:
            acc_currency = self.accounts[account_name].currency
            if acc_currency == self.base_currency:
                m_balance = money(balance)
            else:
                m_balance = quantize_native(parse_decimal(balance, "balance"), acc_currency)
        except (ValueError, InvalidOperation) as e:
            return False, f"Invalid balance: {e}"
        conn, cur = self._connect()
        try:
            cur.execute(
                "INSERT INTO sql_statement_balances (account_name, date, balance, source, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (account_name, date, str(m_balance), source, datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Statement balance recorded."

    def get_statement_balances(self, account_name: Optional[str] = None) -> List[Dict[str, Any]]:
        conn, cur = self._connect()
        try:
            if account_name:
                cur.execute(
                    "SELECT id, account_name, date, balance, source, recorded_at FROM sql_statement_balances "
                    "WHERE account_name = ? ORDER BY date, id",
                    (account_name,),
                )
            else:
                cur.execute(
                    "SELECT id, account_name, date, balance, source, recorded_at FROM sql_statement_balances "
                    "ORDER BY account_name, date, id"
                )
            rows = cur.fetchall()
        finally:
            conn.close()
        return [
            {"id": r[0], "account_name": r[1], "date": r[2], "balance": Decimal(r[3]), "source": r[4], "recorded_at": r[5]}
            for r in rows
        ]

    def delete_statement_balance(self, checkpoint_id: int) -> Tuple[bool, str]:
        conn, cur = self._connect()
        try:
            cur.execute("DELETE FROM sql_statement_balances WHERE id = ?", (checkpoint_id,))
            if cur.rowcount == 0:
                return False, "Checkpoint not found."
            conn.commit()
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()
        return True, "Checkpoint deleted."

    @_locked_read
    def running_balance_as_of(self, account_name: str, as_of_date: str, native: bool = False) -> Decimal:
        """
        The ledger's own computed balance for an account, using only
        entries dated on or before as_of_date. Assumes dates are stored
        as normalized YYYY-MM-DD strings (enforced by record_transaction),
        so lexicographic comparison is chronological.

        Base-currency amounts by default (balance sheet, trial balance and
        equity statement rely on that). native=True returns the balance in
        the account's own currency, for comparing to statements.
        """
        if account_name not in self.accounts:
            raise ValueError(f"Account '{account_name}' does not exist.")
        acc = self.accounts[account_name]
        dr_key, cr_key = ("ndr", "ncr") if native else ("dr", "cr")
        total_dr = ZERO
        total_cr = ZERO
        for entry in acc.entries:
            if entry["date"] <= as_of_date:
                total_dr += entry[dr_key]
                total_cr += entry[cr_key]
        bal = total_dr - total_cr if acc.NORMAL_BALANCES[acc.account_type] == "DR" else total_cr - total_dr
        if native and acc.currency != self.base_currency:
            return quantize_native(bal, acc.currency)
        return money(bal)

    @_locked_read
    def reconciliation_report(self, account_name: Optional[str] = None, tolerance: Optional[Decimal] = None) -> List[Dict[str, Any]]:
        """
        Compare each recorded statement-balance checkpoint against the
        ledger's own running balance for that account as of the same
        date. One row per checkpoint; "matched" is True when the two
        balances agree within `tolerance`.

        Checkpoints are stored the way the statement shows them (bank sign:
        a liability's negative ending balance means money is owed), while the
        ledger's running balance is normal-balance signed (a liability is
        positive when owed). Both sides are compared in the ledger's sign
        through ``statement_balance_in_ledger_sign``, the same rule the
        reconciliation tab uses -- without it every liability checkpoint is
        off by twice the balance and can never match.

        Comparison happens in the ACCOUNT'S OWN currency (statements are in
        that currency), so exchange-rate movement never causes a false
        mismatch. Default tolerance is one minor unit of that currency
        (one cent for base-currency accounts), from the shared
        ``reconciliation_tolerance`` helper.
        """
        results = []
        for cp in self.get_statement_balances(account_name):
            acc = self.accounts.get(cp["account_name"])
            if acc is None:
                continue
            ledger_balance = self.running_balance_as_of(cp["account_name"], cp["date"], native=True)
            tol = tolerance
            if tol is None:
                tol = reconciliation_tolerance(acc, self.base_currency)
            statement_balance = statement_balance_in_ledger_sign(acc, cp["balance"])
            raw_diff = ledger_balance - statement_balance
            difference = quantize_native(raw_diff, acc.currency) if acc.currency != self.base_currency else money(raw_diff)
            results.append(
                {
                    "account_name": cp["account_name"],
                    "currency": acc.currency,
                    "date": cp["date"],
                    "statement_balance": cp["balance"],
                    "statement_balance_ledger_sign": statement_balance,
                    "ledger_balance": ledger_balance,
                    "difference": difference,
                    "matched": abs(difference) <= tol,
                    "source": cp["source"],
                }
            )
        return results
