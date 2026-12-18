import os
import logging
from decimal import Decimal
from typing import List, Tuple, Dict, Any, Optional
from ofxparse import OfxParser, AccountType
from reconciliation_matcher import extract_suggested_matches
from merchant_normalization import normalize_merchant
from PyQt6.QtCore import QThread, pyqtSignal
from currency import normalize_currency
from reconciliation_rules import reconciliation_tolerance, statement_balance_in_ledger_sign

logger = logging.getLogger(__name__)

# ofxparse's AccountType.Investment (3). Investment statements expose their
# activity as InvestmentTransactions (tradeDate/total, no bank date/amount),
# so they cannot be posted as bank or credit-card statement rows.
INVESTMENT_ACCOUNT_TYPE = getattr(AccountType, "Investment", 3)


def _is_investment_account(account) -> bool:
    """True for a brokerage/investment statement account (ofxparse type 3)."""
    return (account.__class__.__name__ == "InvestmentAccount"
            or getattr(account, "type", None) == INVESTMENT_ACCOUNT_TYPE)

# OFX TRNTYPE values (ofxparse lowercases them). Sign stays primary; these
# sets only disambiguate a positive amount on a liability account.
PAYMENT_TYPES = frozenset({"payment", "repeatpmt", "xfer", "transfer"})
REFUND_TYPES = frozenset({"credit", "refund", "dep", "directdep"})
CHARGE_TYPES = frozenset({"debit", "pos", "check", "atm", "directdebit", "fee", "srvchg"})


def inspect_ofx_account(file_path: str) -> Dict[str, Any]:
    """Reads OFX metadata without importing transactions."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"OFX file not found: {file_path}")

    with open(file_path, 'rb') as f:
        ofx = OfxParser.parse(f)

    account = ofx.account
    if not account:
        raise ValueError("No account data found in the OFX file.")

    account_type_code = getattr(account, 'type', None)
    is_investment = _is_investment_account(account)
    is_cc = (account.__class__.__name__ == 'CreditCardAccount'
             or account_type_code == 2)          # ofxparse AccountType.CreditCard
    # ofxparse keeps the OFX file's raw ACCTTYPE text separately from the
    # numeric AccountType: a line of credit in BANKMSGSRSV1 is AccountType.Bank
    # (1) but ACCTTYPE CREDITLINE. Checking only the numeric code called it an
    # Asset and inverted every payment direction. Use both.
    type_code_text = str(account_type_code or '').strip().upper()
    accttype_text = str(getattr(account, 'account_type', '') or '').strip().upper()
    raw_type = f"{type_code_text} {accttype_text}".strip()

    liability_keywords = ("CREDIT", "CC", "CREDITLINE", "LOAN", "MORTGAGE", "LIABILITY")

    if is_cc or any(kw in raw_type for kw in liability_keywords):
        is_asset = False
    else:
        asset_types = ("0", "1", "CHECKING", "SAVINGS", "MONEYMRKT", "BANK", "ASSET")
        is_asset = (type_code_text in ("0", "1")
                    or accttype_text in asset_types
                    or raw_type in asset_types)

    statement = getattr(account, 'statement', None)
    # The statement's currency (OFX CURDEF). None when the file doesn't say.
    raw_ccy = str(getattr(account, 'curdef', '') or getattr(statement, 'currency', '') or '').strip()
    try:
        currency = normalize_currency(raw_ccy) if raw_ccy else None
    except ValueError:
        currency = None
    bank_name = getattr(statement, 'institution', None) or "Unknown Bank"
    raw_acc_id = str(getattr(account, 'account_id', '0000') or "0000")
    clean_acc_id = raw_acc_id.strip()
    suffix = clean_acc_id[-4:] if len(clean_acc_id) >= 4 else clean_acc_id.zfill(4)

    suggested_name = f"{bank_name} {suffix}"

    return {
        "raw_account_id": clean_acc_id,
        "bank_name": bank_name,
        "suggested_name": suggested_name,
        "is_asset": is_asset,
        "is_investment": is_investment,
        "detected_type": ("Investment" if is_investment
                          else ("Asset" if is_asset else "Liability")),
        "currency": currency,
    }

def _require_fx_rates(file_path: str, ledger, currency: str, target_account_name: str) -> None:
    """Fail (before any account exists) when a needed currency->base rate is missing.

    The import converts each statement amount at its own date's rate, so one
    missing rate aborts the whole file. Preflighting it here keeps that abort
    from leaving the accounts created for the same file behind.
    """
    with open(file_path, 'rb') as f:
        ofx = OfxParser.parse(f)
    statement = getattr(getattr(ofx, 'account', None), 'statement', None)
    if statement is None:
        return
    missing: Dict[str, str] = {}
    for txn in getattr(statement, 'transactions', []) or []:
        date_str = txn.date.strftime("%Y-%m-%d")
        try:
            ledger._lookup_rate(currency, date_str)
        except ValueError as e:
            missing.setdefault(date_str, str(e))
    if missing:
        first = sorted(missing)[0]
        raise ValueError(
            f"Can't import '{target_account_name}': {len(missing)} date(s) have no exchange rate "
            f"(first: {first}). {missing[first]} Nothing was imported."
        )


def parse_ofx_to_ledger_transactions(
    file_path: str,
    ledger,
    invert_signs: bool = False,
    check_duplicates: bool = True,
    auto_skip_green: bool = True,
    auto_skip_yellow: bool = False,
    stats: Optional[Dict[str, int]] = None
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str]], Dict[str, Any]]:
    """
    Parse OFX file and return transactions ready for import.

    Returns:
        Tuple of (transactions_to_import, new_accounts_created, duplicate_details)
    """
    account_info = inspect_ofx_account(file_path)
    if account_info.get("is_investment"):
        # Refuse BEFORE any account or default account is created: the parser
        # exposes investment activity with tradeDate/total instead of the bank
        # statement's date/amount, so importing it here would leave a bogus
        # Liability account behind and then fail on the first row.
        raise ValueError(
            f"'{os.path.basename(file_path)}' is an investment/brokerage statement. "
            "Investment statements cannot be imported as a bank or credit-card "
            "statement; import them from the Investments tab. Nothing was imported "
            "and no account was created."
        )
    target_account_name = account_info["suggested_name"]
    is_asset = account_info["is_asset"]

    new_accounts = []
    ofx_currency = account_info.get("currency")
    resolved, candidates = ledger.resolve_account_name(target_account_name)
    if resolved is not None:
        target_account_name = resolved
    elif candidates:
        raise ValueError(
            f"'{os.path.basename(file_path)}' names account '{target_account_name}', "
            f"which is ambiguous: {', '.join(candidates)}. Rename one of them first.")
    if target_account_name in ledger.accounts:
        if ofx_currency and ofx_currency != ledger.accounts[target_account_name].currency:
            raise ValueError(
                f"'{os.path.basename(file_path)}' is a {ofx_currency} statement, but account "
                f"'{target_account_name}' is in {ledger.accounts[target_account_name].currency}. "
                "Importing would post the wrong currency; rename or recreate the account."
            )
        target_currency = ledger.accounts[target_account_name].currency
    else:
        target_currency = ofx_currency or ledger.base_currency
    # Validate every FX rate this statement needs BEFORE the first
    # create_account(): a missing rate aborts the whole file, and the abort used
    # to leave the target and default "Uncategorized ..." accounts behind.
    if target_currency and target_currency != ledger.base_currency:
        _require_fx_rates(file_path, ledger, target_currency, target_account_name)
    if target_account_name not in ledger.accounts:
        # A statement in a non-base currency creates a foreign-currency account.
        ok, message = ledger.create_account(
            target_account_name, account_info["detected_type"], currency=ofx_currency)
        if not ok:
            raise ValueError(message)
        new_accounts.append((target_account_name, account_info["detected_type"]))

    txns = import_ofx_transactions(
        file_path=file_path,
        ledger=ledger,
        target_account_name=target_account_name,
        is_asset=is_asset,
        invert_signs=invert_signs,
        stats=stats
    )


    unique_txns, suggested_matches = extract_suggested_matches(txns, ledger)

    return unique_txns, new_accounts, suggested_matches

def import_ofx_transactions(
    file_path: str,
    ledger,
    target_account_name: str,
    is_asset: bool,
    invert_signs: bool = False,
    stats: Optional[Dict[str, int]] = None
) -> List[Dict[str, Any]]:
    with open(file_path, 'rb') as f:
        ofx = OfxParser.parse(f)

    account = getattr(ofx, 'account', None)
    if not account:
        raise ValueError("No account data found in the OFX file.")

    statement = getattr(account, 'statement', None)
    if not statement:
        raise ValueError("No statement data found in the OFX account.")

    uncategorized_expense = "Uncategorized Expense"
    uncategorized_income = "Uncategorized Income"
    uncategorized_transfer = "Uncategorized Transfer"

    defaults = [
        (uncategorized_expense, "Expense"),
        (uncategorized_income, "Revenue"),
        (uncategorized_transfer, "Asset")
    ]

    transactions_to_import = []

    if stats is None:
        stats = {}
    stats.setdefault("skipped_duplicates", 0)

    # Statement amounts are in the account's own currency. For a foreign
    # account each one is converted to base at its transaction date's rate,
    # and the native amount + rate ride along in tx["fx"] (see lines_with_fx).
    target_acc = ledger.accounts.get(target_account_name)
    foreign = target_acc is not None and target_acc.currency != ledger.base_currency
    rate_errors: Dict[str, str] = {}

    ending_bal = getattr(statement, 'balance', None)
    statement_end = getattr(statement, 'end_date', None)
    statement_meta = {
        "account": target_account_name,
        "ending_balance": str(ending_bal) if ending_bal is not None else None,
        "end_date": statement_end.strftime("%Y-%m-%d") if statement_end else None,
    }

    for txn in statement.transactions:
        date_str = txn.date.strftime("%Y-%m-%d")

        payee = str(getattr(txn, 'payee', '') or '').strip()
        memo = str(getattr(txn, 'memo', '') or '').strip()

        if payee and memo and payee.lower() != memo.lower():
            description = f"{payee} ({memo})"
        else:
            description = payee or memo or "OFX Transaction"

        raw_fitid = getattr(txn, 'id', None)
        # A FITID is unique inside one account's feed only: two accounts (even
        # at the same bank) can legitimately reuse the same value. Recording it
        # verbatim made the second account's rows look already imported and
        # they were skipped silently. Namespace it with the ledger account the
        # row posts to -- re-imports of the same account stay idempotent, while
        # another account's colliding id no longer matches.
        fitid = f"{target_account_name}::{raw_fitid}" if raw_fitid else None

        if fitid and ledger._imported_id_exists(fitid):
            stats["skipped_duplicates"] += 1
            continue

        raw_amount = Decimal(str(txn.amount))
        if raw_amount == 0:
            continue

        if invert_signs:
            raw_amount = -raw_amount

        abs_amount = abs(raw_amount)
        fx_map: Dict[str, Any] = {}
        if foreign:
            try:
                abs_amount, target_fx = ledger.convert_to_base(target_account_name, abs_amount, date_str)
            except ValueError as e:
                rate_errors.setdefault(date_str, str(e))
                continue
            fx_map[target_account_name] = target_fx
        rule_category = ledger.apply_category_rules(description)
        lines_data = []
        review_reason = ""

        if is_asset:
            if raw_amount > 0:
                category = rule_category or uncategorized_income
                lines_data.append((target_account_name, abs_amount, Decimal("0.00")))
                lines_data.append((category, Decimal("0.00"), abs_amount))
            else:
                category = rule_category or uncategorized_expense
                lines_data.append((category, abs_amount, Decimal("0.00")))
                lines_data.append((target_account_name, Decimal("0.00"), abs_amount))
        else:
            if raw_amount < 0:
                category = rule_category or uncategorized_expense
                lines_data.append((category, abs_amount, Decimal("0.00")))
                lines_data.append((target_account_name, Decimal("0.00"), abs_amount))
            else:
                txn_type = str(getattr(txn, "type", "") or "").strip().lower()
                if txn_type in PAYMENT_TYPES:
                    category = rule_category or uncategorized_transfer
                elif txn_type in REFUND_TYPES:
                    category = rule_category or uncategorized_expense
                elif txn_type in CHARGE_TYPES:
                    category = rule_category or uncategorized_expense
                    review_reason = f"Positive {txn_type.upper()} amount treated as a refund"
                else:
                    category = rule_category or uncategorized_transfer
                    review_reason = (
                        f"Unknown transaction type '{txn_type.upper() or 'empty'}' "
                        f"treated as a transfer")
                # A payment or refund reduces the liability: debit the card.
                lines_data.append((target_account_name, abs_amount, Decimal("0.00")))
                lines_data.append((category, Decimal("0.00"), abs_amount))

        merchant_key, merchant_display = normalize_merchant(description)
        category_suggested = None
        if merchant_key:
            suggestion = ledger.get_best_suggestion_for_merchant(merchant_key)
            if suggestion:
                category_suggested = suggestion["category"]

        transactions_to_import.append({
            "date": date_str,
            "description": description,
            "lines": lines_data,
            "fx": fx_map,
            "imported_id": fitid,
            "merchant_key": merchant_key,
            "merchant_display": merchant_display,
            "category_suggested": category_suggested,
            "category_account": category,
            "review_reason": review_reason,
            "statement_meta": statement_meta,
        })

    if rate_errors:
        first = sorted(rate_errors)[0]
        raise ValueError(
            f"Can't import '{target_account_name}': {len(rate_errors)} date(s) have no exchange rate "
            f"(first: {first}). {rate_errors[first]} Nothing was imported."
        )

    # Create the fallback categories only once every rate the file needs is
    # known to exist, so a no-rate abort cannot leave them behind. They must
    # exist before the caller records the transactions parsed above.
    for acc_name, acc_type in defaults:
        if acc_name not in ledger.accounts:
            ok, message = ledger.create_account(acc_name, acc_type)
            if not ok:
                raise ValueError(f"Could not create '{acc_name}': {message}")

    return transactions_to_import

def lines_with_fx(tx: Dict[str, Any]) -> list:
    """The ledger-ready lines for a parsed import dict. Lines stay plain
    (account, dr, cr) base-currency tuples in tx["lines"] -- so existing
    consumers such as reconciliation_matcher are unaffected -- and any
    foreign-currency detail sits in tx["fx"] ({account_name: FxInfo}).
    This attaches it for posting. A dict with no "fx" returns its lines as-is."""
    lines = tx.get("lines") or []
    fx_map = tx.get("fx") or {}
    if not fx_map:
        return lines
    return [(acc, dr, cr, fx_map.get(acc)) for acc, dr, cr in lines]


def category_leg_index(tx: Dict[str, Any]) -> int:
    """Index of the category leg in a parsed import dict's ``lines``.

    The importers do not keep one line order: a purchase/withdrawal debits the
    category first (index 0), but a liability payment/refund and a deposit put
    the card/bank account first and the category second (index 1). The parsed
    dict names its category leg in ``category_account``, so find that line
    instead of assuming index 0 -- otherwise merchant learning stages its draft
    against the card/bank account and the learned category becomes the account
    name. Falls back to 0 when the dict has no category account (an
    already-shaped caller), preserving the old convention.
    """
    lines = tx.get("lines") or []
    category_account = tx.get("category_account")
    if category_account:
        for index, line in enumerate(lines):
            if line and line[0] == category_account:
                return index
    return 0


def record_merchant_learning_for_last_transaction(ledger, description: str, merchant_key: str = None,
                                                   merchant_display: str = None, category_suggested=None,
                                                   category_line_index: int = 0) -> None:
    """
    Best-effort: stage a merchant_draft for the category leg of the
    transaction that was JUST posted via ledger.record_transaction().
    Must be called immediately after a successful, non-batched post --
    see GeneralLedger.get_last_transaction() for why.

    merchant_key/merchant_display/category_suggested are optional: if not
    supplied (e.g. by a caller that doesn't have them precomputed, such
    as a rejected-match repost whose dict shape isn't guaranteed to carry
    them), they're derived here from `description` alone -- normalize_merchant
    is a pure function of the description string, so recomputing it is
    always safe and always gives the same answer.

    category_line_index selects the category leg. Parsed import dicts do not
    all use one line order (a deposit or a liability payment puts the bank/card
    leg first), so callers holding a parsed dict should pass
    ``category_leg_index(tx)``; the default 0 is the category-first
    purchase/withdrawal convention.

    Never raises: merchant learning is a passive side channel and must
    never be able to fail an import that otherwise succeeded.
    """
    try:
        tx = ledger.get_last_transaction()
        if tx is None or not tx.lines or category_line_index >= len(tx.lines):
            return
        line = tx.lines[category_line_index]
        if line.id is None:
            return

        if merchant_key is None:
            merchant_key, merchant_display = normalize_merchant(description)
        if not merchant_key:
            return

        if category_suggested is None:
            suggestion = ledger.get_best_suggestion_for_merchant(merchant_key)
            category_suggested = suggestion["category"] if suggestion else None

        ledger.record_merchant_draft(
            tx_id=tx.id,
            line_id=line.id,
            raw_string=description,
            merchant_key=merchant_key,
            merchant_display=merchant_display,
            category_suggested=category_suggested,
        )
    except Exception:
        logger.exception("Merchant learning: failed to stage draft (non-fatal)")


def _balance_warning(ledger, meta) -> Optional[Dict[str, Any]]:
    """Compare a statement's ending balance with the ledger in native currency.

    Only runs when the statement ends at the account's latest activity, so a
    historical import does not keep firing the same warning.
    """
    if not meta:
        return None
    account_name = meta.get("account")
    ending = meta.get("ending_balance")
    end_date = meta.get("end_date")
    if not account_name or ending is None or not end_date:
        return None
    account = ledger.accounts.get(account_name)
    if account is None:
        return None
    dates = [tx.date for tx in ledger.transactions
             if any(line.account_name == account_name for line in tx.lines)]
    if dates and max(dates) > end_date:
        return None
    expected = statement_balance_in_ledger_sign(account, ending)
    actual = account.get_native_balance()
    if abs(expected - actual) <= reconciliation_tolerance(account, ledger.base_currency):
        return None
    return {
        "account": account_name,
        "statement_balance": str(ending),
        "ledger_balance": str(actual),
        "end_date": end_date,
    }


class OFXImportThread(QThread):
    """Runs the heavy OFX parsing and DB insertion in a background thread."""
    progress_signal = pyqtSignal(int, str)
    finished_signal = pyqtSignal(int, dict)  # (imported_count, review_dict)
    error_signal = pyqtSignal(str)

    def __init__(self, files, ledger, parent=None):
        super().__init__(parent)
        self.files = files or []
        self.gl = ledger
        self._cancelled = False

    def request_cancel(self):
        """Ask the worker to stop between rows (checked in run())."""
        self._cancelled = True

    def run(self):
        total_imported = 0
        total_skipped = 0
        total_skipped_duplicates = 0
        total_clearing_transfers = 0
        all_suggested_matches = []
        all_new_accounts = []
        all_review_reasons = []
        all_balance_warnings = []

        def _review(error=None):
            review = {
                "suggested_matches": all_suggested_matches,
                "skipped_count": total_skipped,
                "skipped_duplicates": total_skipped_duplicates,
                "new_accounts": all_new_accounts,
                "needs_review": all_review_reasons,
                "balance_warnings": all_balance_warnings,
                "clearing_account_transfers": total_clearing_transfers,
            }
            if error is not None:
                review["error"] = error
            return review

        try:
            total_files = len(self.files)
            if total_files == 0:
                self.progress_signal.emit(100, "No files selected.")
                self.finished_signal.emit(0, {"suggested_matches": [], "skipped_count": 0,
                                              "skipped_duplicates": 0, "new_accounts": []})
                return

            for i, file_path in enumerate(self.files):
                if self._cancelled:
                    break
                file_name = os.path.basename(file_path)
                base_pct = int((i / total_files) * 100)
                self.progress_signal.emit(base_pct, f"Parsing {file_name}...")

                try:
                    file_stats: Dict[str, int] = {}
                    txns, new_accounts, suggested_matches = parse_ofx_to_ledger_transactions(
                        file_path, self.gl, stats=file_stats)
                    total_skipped_duplicates += file_stats.get("skipped_duplicates", 0)
                    all_suggested_matches.extend(suggested_matches)
                    if new_accounts:
                        all_new_accounts.extend(new_accounts)

                    if not txns:
                        continue

                    total_txs = len(txns)
                    for j, tx in enumerate(txns):
                        if self._cancelled:
                            break
                        sub_pct = base_pct + int(((j + 1) / total_txs) * (100 / total_files))
                        self.progress_signal.emit(min(sub_pct, 99), f"Recording {j + 1}/{total_txs} - {file_name}")

                        ok, msg = self.gl.record_transaction(
                            date=tx["date"],
                            description=tx["description"],
                            lines_data=lines_with_fx(tx),
                            imported_id=tx["imported_id"],
                            surface="import",
                            persist=True
                        )
                        if ok:
                            total_imported += 1
                            if tx.get("category_account") == "Uncategorized Transfer":
                                total_clearing_transfers += 1
                            record_merchant_learning_for_last_transaction(
                                self.gl,
                                tx["description"],
                                merchant_key=tx.get("merchant_key"),
                                merchant_display=tx.get("merchant_display"),
                                category_suggested=tx.get("category_suggested"),
                                category_line_index=category_leg_index(tx),
                            )
                            if tx.get("review_reason"):
                                all_review_reasons.append({
                                    "date": tx["date"],
                                    "description": tx["description"],
                                    "reason": tx["review_reason"],
                                })
                        else:
                            logger.warning(f"OFX Import: Ledger rejected '{tx['description']}': {msg}")
                            total_skipped += 1

                    warning = _balance_warning(
                        self.gl, txns[0].get("statement_meta") if txns else None)
                    if warning:
                        all_balance_warnings.append(warning)
                except Exception as e:
                    logger.exception(f"OFX Import failed for {file_name}")
                    # Rows already committed stay committed: report them with
                    # the reason the run stopped instead of a total failure.
                    if total_imported:
                        self.progress_signal.emit(100, "Import stopped after an error.")
                        self.finished_signal.emit(
                            total_imported, _review(f"Error processing {file_name}:\n{e}"))
                    else:
                        self.error_signal.emit(f"Error processing {file_name}:\n{e}")
                    return

            if self._cancelled:
                self.progress_signal.emit(100, "Import cancelled.")
                review = _review()
                review["cancelled"] = True
                self.finished_signal.emit(total_imported, review)
                return

            self.progress_signal.emit(100, "Import complete.")
            self.finished_signal.emit(total_imported, _review())
        except Exception as e:
            logger.exception(
                "OFX Import: aborted after %d transaction(s) were posted", total_imported)
            if total_imported:
                self.progress_signal.emit(100, "Import stopped after an error.")
                self.finished_signal.emit(total_imported, _review(str(e)))
            else:
                self.error_signal.emit(str(e))
