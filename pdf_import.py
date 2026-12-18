import os
import hashlib
import logging
from datetime import datetime
from decimal import Decimal

from PyQt6.QtCore import QThread, pyqtSignal

from parser_integration import parse_statement_to_transactions
from reconciliation_matcher import extract_suggested_matches
from ofx_import import record_merchant_learning_for_last_transaction, category_leg_index

logger = logging.getLogger(__name__)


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
    * Base-currency entries are returned untouched.

    Raises ValueError (no rate on file, or a shape we can't convert safely)
    for the caller to record against that one transaction.
    """
    lines = tx["lines"]
    fx_map = tx.get("fx") or {}
    if fx_map:
        return [(acc, dr, cr, fx_map.get(acc)) for acc, dr, cr in lines]

    foreign = [i for i, (acc, _dr, _cr) in enumerate(lines)
               if acc in ledger.accounts and ledger.accounts[acc].currency != ledger.base_currency]
    if not foreign:
        return lines
    if len(lines) != 2 or len(foreign) != 1:
        raise ValueError(
            "Only simple two-line statement entries can post to a foreign-currency account; "
            "enter this one manually."
        )
    idx = foreign[0]
    acc, dr, cr = lines[idx]
    stmt_ccy = tx.get("statement_currency")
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


def _attach_statement_ids(txs: list[dict], file_key: str, occurrence_counts: dict) -> None:
    """Give every parsed row the stable statement-fingerprint id it posts under.

    This has to happen BEFORE the duplicate matcher runs, not only while
    posting. A confirmed suggestion merges the parsed row into an existing
    ledger row, and the merge copies ``parsed_tx['imported_id']`` onto that row
    (ImportManager._process_confirmed_matches -> edit_transaction). Computing
    the id only inside the posting loop left the merged row carrying the
    pending row's old id, so re-importing the same PDF saw an unknown id and
    posted the same money a second time.
    """
    for tx in txs:
        date_str = normalize_statement_date(tx.get("date"))
        if not date_str:
            date_str = datetime.now().strftime("%Y-%m-%d")
        desc = tx["description"]
        amount = tx["amount"]
        base_key = (file_key, date_str, desc[:40], f"{amount:.2f}")
        occurrence = occurrence_counts.get(base_key, 0)
        occurrence_counts[base_key] = occurrence + 1
        tx["imported_id"] = f"{file_key}::{date_str}::{desc[:40]}::{amount:.2f}::{occurrence}"
        # The statement fingerprint rides on the parsed row too: the
        # rejected-match re-post's fallback id (ImportManager.
        # _process_rejected_matches) must include the file key so the same row
        # rejected from two different statements does not share one id.
        tx["file_key"] = file_key


class PDFImportThread(QThread):
    progress_signal = pyqtSignal(int, str)
    finished_signal = pyqtSignal(int, dict)
    error_signal = pyqtSignal(str)

    def __init__(
        self,
        files,
        ledger,
        bank=None,
        statement_type: str = "auto",
        parent=None,
        check_duplicates: bool = True,
        auto_skip_green: bool = True,
        auto_skip_yellow: bool = False
    ):
        super().__init__(parent)
        self.files = files or []
        self.gl = ledger
        self.bank = bank
        self.statement_type = statement_type
        self.check_duplicates = check_duplicates
        self.auto_skip_green = auto_skip_green
        self.auto_skip_yellow = auto_skip_yellow
        self._cancelled = False

    def request_cancel(self):
        """Ask the worker to stop between rows (checked in run())."""
        self._cancelled = True

    def run(self):
        review = {
            "skipped_lines": [],
            "balance_mismatches": [],
            "unverified_count": 0,
            "suggested_matches": [],  # NEW: Track duplicates
            "rejected_by_ledger": [],  # transactions the ledger refused (e.g. no exchange rate)
            "skipped_duplicates": 0,
        }
        imported = 0
        skipped_duplicates = 0
        occurrence_counts: dict[tuple[str, str, str, str], int] = {}
        current_file = ""
        try:
            total_files = len(self.files)

            if total_files == 0:
                self.progress_signal.emit(100, "No files selected.")
                self.finished_signal.emit(0, review)
                return

            for i, pdf_path in enumerate(self.files):
                if self._cancelled:
                    break
                file_name = current_file = os.path.basename(pdf_path)
                with open(pdf_path, "rb") as handle:
                    file_key = hashlib.sha256(handle.read()).hexdigest()[:16]
                base_pct = int((i / total_files) * 100)

                self.progress_signal.emit(base_pct, f"Parsing {file_name}...")

                txs, diagnostics = parse_statement_to_transactions(
                    pdf_path,
                    self.gl,
                    bank=self.bank,
                    statement_type=self.statement_type,
                )

                for skipped in diagnostics.get("skipped_lines", []):
                    review["skipped_lines"].append({"file": file_name, **skipped})
                for mismatch in diagnostics.get("balance_mismatches", []):
                    review["balance_mismatches"].append({"file": file_name, **mismatch})

                if not txs:
                    continue

                # Attach the fingerprint id before matching so a confirmed
                # suggestion's merge can record the statement's own id.
                _attach_statement_ids(txs, file_key, occurrence_counts)

                unique_txs, suggested_matches = extract_suggested_matches(txs, self.gl)
                for match in suggested_matches:
                    review["suggested_matches"].append({
                        "file": file_name,
                        **match
                    })
                txs = unique_txs

                if not txs:
                    continue

                total_txs = len(txs)

                for j, tx in enumerate(txs):
                    if self._cancelled:
                        break
                    sub_pct = base_pct + int(((j + 1) / total_txs) * (100 / total_files))

                    self.progress_signal.emit(
                        min(sub_pct, 99),
                        f"Recording transaction {j + 1}/{total_txs} - {file_name}",
                    )

                    raw_date = tx.get("date")
                    date_str = normalize_statement_date(raw_date)
                    if not date_str:
                        date_str = datetime.now().strftime("%Y-%m-%d")

                    desc = tx["description"]
                    amount = tx["amount"]

                    if tx.get("balance_check") == "unverified":
                        review["unverified_count"] += 1

                    # Computed (and attached) before matching, so a confirmed
                    # merge and this posting run agree on the row's identity.
                    imp_id = tx["imported_id"]

                    if self.gl._imported_id_exists(imp_id):
                        skipped_duplicates += 1
                        continue

                    try:
                        lines = lines_for_posting(tx, self.gl, date_str)
                        ok, msg = self.gl.record_transaction(
                            date_str, desc, lines, imported_id=imp_id,
                            surface="import", persist=True
                        )
                    except ValueError as e:
                        ok, msg = False, str(e)
                    if not ok:
                        logger.warning(f"PDF Import: ledger rejected '{desc}' ({date_str}): {msg}")
                        review["rejected_by_ledger"].append(
                            {"file": file_name, "date": date_str, "description": desc, "reason": msg}
                        )

                    if ok:
                        imported += 1
                        record_merchant_learning_for_last_transaction(
                            self.gl, desc, category_line_index=category_leg_index(tx))
                        statement_balance = tx.get("statement_balance")
                        contra_account = tx.get("contra_account")
                        if statement_balance is not None and contra_account:
                            self.gl.record_statement_balance(
                                contra_account, date_str, statement_balance, source=file_name
                            )
                        elif statement_balance is not None:
                            logger.warning(
                                f"PDF Import: '{desc}' ({date_str}) has a statement balance "
                                "but no contra account; the balance was not recorded.")

            if self._cancelled:
                self.progress_signal.emit(100, "Import cancelled.")
                review["cancelled"] = True
                review["skipped_duplicates"] = skipped_duplicates
                self.finished_signal.emit(imported, review)
                return

            self.progress_signal.emit(100, "Import complete.")
            review["skipped_duplicates"] = skipped_duplicates
            self.finished_signal.emit(imported, review)

        except Exception as e:
            logger.exception(
                "PDF Import: aborted after %d transaction(s) were posted", imported)
            # Rows already committed stay committed: report them plus the
            # reason the run stopped instead of reporting a total failure.
            review["error"] = str(e)
            review["skipped_duplicates"] = skipped_duplicates
            review["rejected_by_ledger"].append({
                "file": current_file,
                "date": "",
                "description": "import stopped",
                "reason": str(e),
            })
            if imported:
                self.progress_signal.emit(100, "Import stopped after an error.")
                self.finished_signal.emit(imported, review)
            else:
                self.error_signal.emit(str(e))
