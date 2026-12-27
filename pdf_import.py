"""
pdf_import.py ver 0.3
For CogniFinance ver 0.9.73

PDF statement import workers for the pre-write import worksheet (Local AI
Slice 1).

The application path is two workers around the modal worksheet:

  PdfWorksheetThread  -- parses the selected PDFs into an in-memory
                         WorksheetData; writes nothing;
  ImportWorksheetDialog -- the user accepts, edits or drops the staged rows;
  PdfPostThread       -- posts the accepted rows (or the declined Possible
                         match rows) through worksheet.post_worksheet_rows.

``PDFImportThread`` remains only as a compatibility composition for existing
direct callers and tests: it prepares, accepts every postable row
(Ready, Unverified, Needs a check), posts through the same writer and returns
the legacy review dict. It writes no run log and shows no dialog.

``normalize_statement_date`` and ``lines_for_posting`` are re-exported from
``import_rules`` for existing imports.
"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import QThread, Signal

from import_rules import lines_for_posting, normalize_statement_date
from ofx_import import (
    category_leg_index,
    record_merchant_learning_for_last_transaction,
)
from parser_integration import parse_statement_to_transactions
from positional_extract import AutoRowSource
from row_source import (
    DeterministicRowSource,
    RowSource,
    build_model_row_source,
)
from worksheet import (
    POSSIBLE_MATCH,
    build_review_dict,
    post_worksheet_rows,
    postable_keys,
    prepare_worksheet,
)

logger = logging.getLogger(__name__)

__all__ = [
    "PDFImportThread",
    "PdfPostThread",
    "PdfWorksheetThread",
    "lines_for_posting",
    "normalize_statement_date",
]


def _merchant_learning(ledger, tx, row) -> None:
    """Stage merchant learning for the row that was just posted.

    Looks up ``record_merchant_learning_for_last_transaction`` and
    ``category_leg_index`` in the module globals at call time, so tests that
    monkeypatch ``pdf_import`` keep their seam. The declined ``Possible match``
    path passes ``merchant_key``, ``merchant_display`` and
    ``category_suggested``; ``category_line_index`` is always passed.
    """
    kwargs = {"category_line_index": category_leg_index(tx)}
    if getattr(row, "state", None) == POSSIBLE_MATCH:
        kwargs["merchant_key"] = tx.get("merchant_key")
        kwargs["merchant_display"] = tx.get("merchant_display")
        kwargs["category_suggested"] = tx.get("category_suggested")
    record_merchant_learning_for_last_transaction(
        ledger, tx.get("description", ""), **kwargs)


def _default_row_source():
    """A late-bound deterministic source: the parser name is looked up when the
    worker runs, preserving the ``pdf_import.parse_statement_to_transactions``
    monkeypatch seam."""
    return DeterministicRowSource(
        parser=lambda path, ledger, bank=None, statement_type="auto":
            parse_statement_to_transactions(
                path, ledger, bank=bank, statement_type=statement_type)
    )


class PdfWorksheetThread(QThread):
    """Parse the selected PDFs into a ``WorksheetData``; writes nothing."""

    progress_signal = Signal(int, str)
    finished_signal = Signal(object)
    error_signal = Signal(str)

    def __init__(self, files, ledger, bank=None, statement_type="auto",
                 row_source: RowSource | None = None, parent=None):
        super().__init__(parent)
        self.files = files or []
        self.gl = ledger
        self.bank = bank
        self.statement_type = statement_type
        self._cancelled = False
        #: The per-file fraction last reported by ``prepare_worksheet``; the
        #: model stage messages reuse it so the percentage is frozen during a
        #: model read (Local AI Slice 3b, D17).
        self._last_fraction = 0.0
        if row_source is None:
            # Local AI Slice 3b: the automatic chain's last step is the local
            # model.  ``build_model_row_source`` returns ``None`` when the
            # config is absent/invalid/disabled or in-repo, and the chain then
            # behaves exactly as it did in Slice 2b-2 (never a spawn).  The
            # model source reads the worker's cancel flag and reports its stage
            # messages on the existing progress signal.
            model_source = build_model_row_source(
                cancel=lambda: self._cancelled, notify=self._activity)
            row_source = AutoRowSource(
                parser=lambda path, ledger, bank=None, statement_type="auto":
                    parse_statement_to_transactions(
                        path, ledger, bank=bank,
                        statement_type=statement_type),
                model_source=model_source)
        elif not callable(getattr(row_source, "parse", None)):
            raise TypeError(
                "row_source must provide a callable parse(...) method")
        self.row_source = row_source

    def request_cancel(self):
        """Ask the worker to stop before the next file."""
        self._cancelled = True

    def _progress(self, fraction, message):
        self._last_fraction = fraction
        self.progress_signal.emit(int(fraction * 100), message)

    def _activity(self, message):
        """Emit a local-model stage message at the current per-file fraction.

        Passed to ``build_model_row_source(notify=...)``; the three stage
        messages are emitted at their pinned points (``Checking local model…``
        in ``ModelRowSource.parse``, ``Loading local model…`` in
        ``ModelRuntime.start``, ``Reading <file> with the local model…`` in
        ``extract_with_model``) and arrive on the existing progress signal.
        """
        self.progress_signal.emit(int(self._last_fraction * 100), message)

    def run(self):
        try:
            data = prepare_worksheet(
                self.files,
                self.gl,
                self.row_source,
                bank=self.bank,
                statement_type=self.statement_type,
                progress=self._progress,
                cancel=lambda: self._cancelled,
            )
            self.finished_signal.emit(data)
        except Exception as error:
            logger.exception("PDF Import: worksheet preparation failed")
            self.error_signal.emit(str(error))
        finally:
            # A live model child is killed when the run ends (D9): the row
            # source's close() forwards to the model source, whose close()
            # kills the child and resets the runtime; a no-op for the plain
            # deterministic/AutoRowSource without a model.
            close = getattr(self.row_source, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    logger.exception(
                        "PDF Import: closing the row source failed")


class PdfPostThread(QThread):
    """Post accepted staged rows (or declined Possible matches) through the
    single writer ``worksheet.post_worksheet_rows``."""

    progress_signal = Signal(int, str)
    finished_signal = Signal(object)
    error_signal = Signal(str)

    def __init__(self, data, accepted_keys, ledger,
                 allow_possible_match: bool = False, parent=None):
        super().__init__(parent)
        self.data = data
        self.accepted_keys = list(accepted_keys or [])
        self.gl = ledger
        self.allow_possible_match = allow_possible_match
        self._cancelled = False

    def request_cancel(self):
        """Ask the worker to stop between rows."""
        self._cancelled = True

    def _progress(self, fraction, message):
        self.progress_signal.emit(int(fraction * 100), message)

    def run(self):
        try:
            summary = post_worksheet_rows(
                self.data,
                self.accepted_keys,
                self.gl,
                progress=self._progress,
                cancel=lambda: self._cancelled,
                merchant_learning=_merchant_learning,
                allow_possible_match=self.allow_possible_match,
            )
            self.finished_signal.emit(summary)
        except Exception as error:
            logger.exception("PDF Import: posting failed")
            self.error_signal.emit(str(error))


class PDFImportThread(QThread):
    """Compatibility composition for existing direct callers and tests.

    No posting loop of its own and no dialog: it prepares the worksheet,
    accepts every postable row (Ready, Unverified and Needs a check -- what the
    old worker posted), posts them through ``post_worksheet_rows`` with the
    ``pdf_import`` merchant-learning callback and returns the legacy review
    dict (``not_posted`` folded into ``rejected_by_ledger``, suggestions tagged
    with ``"file"``). The application path is ``PdfWorksheetThread`` ->
    ``ImportWorksheetDialog`` -> ``PdfPostThread``. It never writes the run log.
    """

    progress_signal = Signal(int, str)
    finished_signal = Signal(int, dict)
    error_signal = Signal(str)

    def __init__(
        self,
        files,
        ledger,
        bank=None,
        statement_type: str = "auto",
        parent=None,
        check_duplicates: bool = True,
        auto_skip_green: bool = True,
        auto_skip_yellow: bool = False,
        row_source: RowSource | None = None,
    ):
        super().__init__(parent)
        self.files = files or []
        self.gl = ledger
        self.bank = bank
        self.statement_type = statement_type
        self.check_duplicates = check_duplicates
        self.auto_skip_green = auto_skip_green
        self.auto_skip_yellow = auto_skip_yellow
        if row_source is None:
            row_source = _default_row_source()
        elif not callable(getattr(row_source, "parse", None)):
            raise TypeError(
                "row_source must provide a callable parse(...) method")
        self.row_source = row_source
        self._cancelled = False

    def request_cancel(self):
        """Ask the worker to stop before the next file or between rows."""
        self._cancelled = True

    def _progress(self, fraction, message):
        self.progress_signal.emit(int(fraction * 100), message)

    def run(self):
        imported = 0
        review = None
        data = None
        try:
            data = prepare_worksheet(
                self.files,
                self.gl,
                self.row_source,
                bank=self.bank,
                statement_type=self.statement_type,
                progress=self._progress,
                cancel=lambda: self._cancelled,
            )
            keys = postable_keys(data)
            post = post_worksheet_rows(
                data,
                keys,
                self.gl,
                progress=self._progress,
                cancel=lambda: self._cancelled,
                merchant_learning=_merchant_learning,
            )
            imported = post.imported
            review = build_review_dict(data, post, legacy=True)
            first_error = review.get("error")
            if imported == 0 and first_error:
                # A run with no committed rows and at least one file error is a
                # total failure for a direct caller: report the first error on
                # the error channel, as the old worker did.
                self.progress_signal.emit(100, "Import stopped after an error.")
                self.error_signal.emit(first_error)
                return
            if post.cancelled:
                self.progress_signal.emit(100, "Import cancelled.")
            else:
                self.progress_signal.emit(100, "Import complete.")
            self.finished_signal.emit(imported, review)
        except Exception as error:
            logger.exception(
                "PDF Import: aborted after %d transaction(s) were posted",
                imported)
            # Rows already committed stay committed: report them plus the
            # reason the run stopped instead of reporting a total failure.
            if review is None:
                review = {
                    "skipped_lines": [],
                    "balance_mismatches": [],
                    "unverified_count": 0,
                    "suggested_matches": [],
                    "skipped_duplicates": 0,
                    "accepted": 0,
                    "cancelled": False,
                    "rejected_by_ledger": [],
                }
            review["error"] = str(error)
            if data is not None and data.files:
                failed_file = data.files[-1].file_name
            elif self.files:
                failed_file = os.path.basename(str(self.files[-1]))
            else:
                failed_file = ""
            review["rejected_by_ledger"].append({
                "file": failed_file,
                "date": "",
                "description": "import stopped",
                "reason": str(error),
            })
            if imported:
                self.progress_signal.emit(100, "Import stopped after an error.")
                self.finished_signal.emit(imported, review)
            else:
                self.error_signal.emit(str(error))
