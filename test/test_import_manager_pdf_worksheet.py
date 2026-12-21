"""Local AI Slice 1: the PDF workers, the compatibility wrapper and the
application path through ``ImportManager``.

Section 1 covers the two workers and the legacy ``PDFImportThread`` composition
(including the cancel callback, the merchant-learning callback and the legacy
review dict). Section 2 drives the application flow
``PdfWorksheetThread -> ImportWorksheetDialog -> PdfPostThread`` through
``ImportManager`` with the workers, the worksheet dialog and the suggested
matches dialog replaced by fakes, asserting the run-log line, the summary copy,
the outcome ordering, the declined-match second worker and the session
lifecycle.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QDialog, QWidget

import config
import import_manager
import import_run_log
import pdf_import
import worksheet
from ledger import GeneralLedger
from worksheet import (
    ALREADY_IMPORTED,
    NEEDS_CHECK,
    POSSIBLE_MATCH,
    READY,
    REJECTED,
    UNVERIFIED,
    FileRecord,
    PostSummary,
    StagedRow,
    WorksheetData,
    prepare_worksheet,
)

DIAG = {"skipped_lines": [], "balance_mismatches": []}


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------

def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _file(tmp_path, name, content=None):
    path = tmp_path / name
    path.write_bytes(content if content is not None else f"bytes of {name}".encode())
    return str(path)


def _key(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:16]


def _outflow(description="Shop", amount="20.00", date="2026-01-05",
             category="Groceries", contra="Checking Account", **extra):
    value = abs(D(str(amount)))
    tx = {
        "date": date,
        "description": description,
        "amount": -value,
        "lines": [(category, value, D("0.00")), (contra, D("0.00"), value)],
        "contra_account": contra,
        "direction": "outflow",
    }
    tx.update(extra)
    return tx


def _inflow(description="Payroll", amount="100.00", date="2026-01-05",
            contra="Checking Account", income="Uncategorized Income", **extra):
    value = abs(D(str(amount)))
    tx = {
        "date": date,
        "description": description,
        "amount": value,
        "lines": [(contra, value, D("0.00")), (income, D("0.00"), value)],
        "contra_account": contra,
        "direction": "inflow",
    }
    tx.update(extra)
    return tx


class _Source:
    """Fake row source keyed by basename; entries are (rows, diagnostics) or an
    Exception."""

    def __init__(self, entries):
        self.entries = entries
        self.calls = []

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        name = os.path.basename(str(path))
        self.calls.append(name)
        entry = self.entries[name]
        if isinstance(entry, Exception):
            raise entry
        rows, diagnostics = entry
        if callable(rows):
            rows = rows()
        return [dict(row) if isinstance(row, dict) else row for row in rows], dict(diagnostics)


def _pre_post(gl, date, description, amount, imported_id=None, reconcile=False,
              category="Groceries", contra="Checking Account"):
    value = abs(D(str(amount)))
    ok, message = gl.record_transaction(
        date, description,
        [(category, value, "0"), (contra, "0", value)],
        imported_id=imported_id)
    assert ok, message
    tx = gl.transactions[-1]
    if reconcile:
        gl.mark_reconciled(tx.id, True)
    return tx


def _run_thread(thread):
    """Run a fakeable worker synchronously and collect its signals."""
    out = {"progress": [], "finished": [], "errors": []}
    thread.progress_signal.connect(
        lambda percent, message: out["progress"].append((percent, message)))
    thread.finished_signal.connect(lambda payload: out["finished"].append(payload))
    thread.error_signal.connect(lambda message: out["errors"].append(message))
    thread.run()
    return out


# ===========================================================================
# Section 1: PdfWorksheetThread, PdfPostThread and the legacy wrapper
# ===========================================================================

def test_pdf_worksheet_thread_prepares_without_writing(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "ws_thread.db")
    path = _file(tmp_path, "statement.pdf", b"clean statement")
    rows = [
        _outflow("Ready row", "5.00", date="2026-01-06", balance_check="ok"),
        _outflow("Unverified row", "6.00", date="2026-01-07"),
    ]
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (
            [dict(row) for row in rows],
            {"rows_on_document": 2, "oracle": "balance_chain"}))

    thread = pdf_import.PdfWorksheetThread([path], gl)
    out = _run_thread(thread)

    assert out["errors"] == []
    assert len(out["finished"]) == 1
    data = out["finished"][0]
    assert isinstance(data, WorksheetData)
    assert [row.state for row in data.rows] == [READY, UNVERIFIED]
    assert gl.transactions == [], "the worksheet worker wrote to the ledger"
    assert out["progress"], "no progress was emitted"
    assert out["progress"][-1][0] == 100
    assert out["progress"][0][1] == "Parsing statement.pdf..."


def test_pdf_worksheet_thread_default_source_is_late_bound(tmp_path, monkeypatch):
    """The parser name is looked up when run() executes, not at construction."""
    gl = _fresh(tmp_path / "ws_late.db")
    path = _file(tmp_path, "statement.pdf", b"late bound")
    thread = pdf_import.PdfWorksheetThread([path], gl)

    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (
            [_outflow("Late row", "5.00", balance_check="ok")],
            {"rows_on_document": 1, "oracle": "balance_chain"}))

    out = _run_thread(thread)
    assert out["errors"] == []
    data = out["finished"][0]
    assert [row.tx["description"] for row in data.rows] == ["Late row"]
    assert data.rows[0].state == READY


def test_pdf_worksheet_thread_rejects_a_source_without_parse(tmp_path):
    gl = _fresh(tmp_path / "ws_type.db")
    with pytest.raises(TypeError):
        pdf_import.PdfWorksheetThread([], gl, row_source=object())


def test_pdf_worksheet_thread_emits_error_signal_when_prepare_raises(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "ws_error.db")
    path = _file(tmp_path, "statement.pdf", b"error")
    thread = pdf_import.PdfWorksheetThread([path], gl)

    def explode(*args, **kwargs):
        raise RuntimeError("prepare exploded")

    monkeypatch.setattr(pdf_import, "prepare_worksheet", explode)
    out = _run_thread(thread)

    assert out["finished"] == []
    assert out["errors"] == ["prepare exploded"]


def test_pdf_worksheet_thread_respects_cancel_between_files(tmp_path):
    gl = _fresh(tmp_path / "ws_cancel.db")
    files = [
        _file(tmp_path, "one.pdf", b"one statement"),
        _file(tmp_path, "two.pdf", b"two statement"),
    ]

    thread = pdf_import.PdfWorksheetThread(
        files, gl,
        row_source=_Source({
            "one.pdf": ([_outflow("One", "1.00")], {}),
            "two.pdf": ([_outflow("Two", "2.00")], {}),
        }))

    # Cancel after the first file via a request_cancel that lands before the
    # next file check: simulate a user cancel while the first file is parsed.
    original_parse = thread.row_source.parse

    def parse_and_cancel(path, ledger, **kwargs):
        result = original_parse(path, ledger, **kwargs)
        thread.request_cancel()
        return result

    thread.row_source.parse = parse_and_cancel
    out = _run_thread(thread)

    assert out["errors"] == []
    data = out["finished"][0]
    assert data.cancelled is True
    assert [record.file_name for record in data.files] == ["one.pdf"]
    assert [row.tx["description"] for row in data.rows] == ["One"]


def test_pdf_post_thread_posts_a_declined_match_and_passes_merchant_kwargs(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "post_thread.db")
    path = _file(tmp_path, "statement.pdf", b"declined match")
    _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20")
    row = _inflow(
        "Coffee Shop", "45.20", date="2026-01-05",
        category_account="Uncategorized Income",
        merchant_key="coffee shop", merchant_display="Coffee Shop",
        category_suggested="Dining")
    source = _Source({"statement.pdf": (
        [row], {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    staged = data.rows[0]
    assert staged.state == POSSIBLE_MATCH

    learning = []
    monkeypatch.setattr(
        pdf_import, "record_merchant_learning_for_last_transaction",
        lambda *args, **kwargs: learning.append((args, kwargs)))

    thread = pdf_import.PdfPostThread(
        data, [staged.row_key], gl, allow_possible_match=True)
    out = _run_thread(thread)

    assert out["errors"] == []
    summary = out["finished"][0]
    assert isinstance(summary, PostSummary)
    assert summary.accepted == 1
    assert summary.imported == 1
    assert summary.rejected_match_posts == 1
    assert summary.cancelled is False
    assert summary.run_id == data.run_id

    # The declined-match post is a new statement row with the staged id.
    posted = [tx for tx in gl.transactions
              if tx.imported_id == staged.imported_id]
    assert len(posted) == 1
    assert posted[0].description == "Coffee Shop"

    # The callback passes merchant_key/merchant_display/category_suggested for
    # a declined Possible match and category_line_index always.
    assert len(learning) == 1
    args, kwargs = learning[0]
    assert args == (gl, "Coffee Shop")
    assert kwargs == {
        "merchant_key": "coffee shop",
        "merchant_display": "Coffee Shop",
        "category_suggested": "Dining",
        "category_line_index": 1,
    }


def test_pdf_post_thread_normal_row_passes_only_the_category_index(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "post_thread_normal.db")
    path = _file(tmp_path, "statement.pdf", b"normal row")
    source = _Source({"statement.pdf": (
        [_outflow("Shop", "20.00", date="2026-01-05", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    assert data.rows[0].state == READY

    learning = []
    monkeypatch.setattr(
        pdf_import, "record_merchant_learning_for_last_transaction",
        lambda *args, **kwargs: learning.append((args, kwargs)))
    monkeypatch.setattr(pdf_import, "category_leg_index", lambda tx: 3)

    thread = pdf_import.PdfPostThread(data, [data.rows[0].row_key], gl)
    out = _run_thread(thread)

    assert out["errors"] == []
    summary = out["finished"][0]
    assert summary.imported == 1
    assert summary.rejected_match_posts == 0
    assert len(learning) == 1
    args, kwargs = learning[0]
    assert args == (gl, "Shop")
    assert kwargs == {"category_line_index": 3}


def test_pdf_post_thread_emits_error_signal_when_posting_raises(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "post_thread_error.db")
    path = _file(tmp_path, "statement.pdf", b"post error")
    source = _Source({"statement.pdf": (
        [_outflow("Shop", "20.00", date="2026-01-05", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"})})
    data = prepare_worksheet([path], gl, source)
    thread = pdf_import.PdfPostThread(data, [data.rows[0].row_key], gl)

    def explode(*args, **kwargs):
        raise RuntimeError("post exploded")

    monkeypatch.setattr(pdf_import, "post_worksheet_rows", explode)
    out = _run_thread(thread)

    assert out["finished"] == []
    assert out["errors"] == ["post exploded"]
    assert gl.transactions == []


# ---------------------------------------------------------------------------
# PDFImportThread compatibility composition
# ---------------------------------------------------------------------------

def test_wrapper_returns_the_legacy_review_dict(tmp_path, monkeypatch):
    """Fold not_posted into rejected_by_ledger, tag suggestions with file, and
    keep the legacy keys so the pinned suites pass unchanged."""
    gl = _fresh(tmp_path / "wrapper_legacy.db")
    path = _file(tmp_path, "statement.pdf", b"legacy wrapper statement")
    existing = _pre_post(gl, "2026-01-05", "Coffee Shop", "45.20")
    rows = [
        _outflow("Ready row", "5.00", date="2026-01-06", balance_check="ok"),
        _outflow("Missing row", "8.00", date="2026-01-09", contra="Not An Account"),
        _outflow("Coffee Shop", "45.20", date="2026-01-05", balance_check="ok"),
    ]
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (
            [dict(row) for row in rows],
            {"rows_on_document": 3, "oracle": "balance_chain"}))
    monkeypatch.setattr(
        pdf_import, "record_merchant_learning_for_last_transaction",
        lambda *args, **kwargs: None)

    out = {}
    thread = pdf_import.PDFImportThread([path], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()

    assert "error" not in out, out
    assert out["n"] == 1
    review = out["review"]
    assert "not_posted" not in review
    # rejected_by_ledger folds the Cannot post rows (post.refused is empty
    # here, so it is the not_posted entries).
    assert any("Missing account: Not An Account" in item["reason"]
               for item in review["rejected_by_ledger"]), review["rejected_by_ledger"]
    assert all("row_key" not in item for item in review["rejected_by_ledger"])
    # Suggestions carry the six matcher keys plus the legacy "file" key.
    assert len(review["suggested_matches"]) == 1
    match = review["suggested_matches"][0]
    assert match["file"] == "statement.pdf"
    assert match["pending_id"] == existing.id
    assert set(match) == {
        "parsed_tx", "pending_id", "tier", "date_diff_days",
        "merchant_similarity", "match_type", "file",
    }
    assert review["accepted"] == 1  # only the Ready row is postable
    assert review["skipped_duplicates"] == 0
    assert review["unverified_count"] == 0
    assert review["error"] is None
    assert review["cancelled"] is False


def test_wrapper_file_error_with_no_imported_rows_emits_error_signal(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "wrapper_error.db")
    path = _file(tmp_path, "bad.pdf", b"bad statement")
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (_ for _ in ()).throw(
            RuntimeError("statement parser exploded")))

    out = {"finished": [], "errors": []}
    thread = pdf_import.PDFImportThread([path], gl)
    thread.finished_signal.connect(lambda n, r: out["finished"].append((n, r)))
    thread.error_signal.connect(lambda m: out["errors"].append(m))
    thread.run()

    assert out["finished"] == []
    assert out["errors"] == ["statement parser exploded"]
    assert gl.transactions == []


def test_wrapper_partial_failure_reports_committed_rows_and_file_error(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "wrapper_partial.db")
    good = _file(tmp_path, "good.pdf", b"good statement")
    bad = _file(tmp_path, "bad.pdf", b"bad statement")

    def fake_parse(path, ledger, **kwargs):
        if os.path.basename(str(path)) == "bad.pdf":
            raise RuntimeError("statement parser exploded")
        return ([_outflow("Ready row", "5.00", date="2026-01-06",
                          balance_check="ok")],
                {"rows_on_document": 1, "oracle": "balance_chain"})

    monkeypatch.setattr(pdf_import, "parse_statement_to_transactions", fake_parse)
    monkeypatch.setattr(
        pdf_import, "record_merchant_learning_for_last_transaction",
        lambda *args, **kwargs: None)

    out = {}
    thread = pdf_import.PDFImportThread([good, bad], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()

    assert "error" not in out, out
    assert out["n"] == 1
    review = out["review"]
    assert review["error"] == "statement parser exploded"
    # The file error is folded into the legacy rejected_by_ledger channel.
    assert any("statement parser exploded" in item["reason"]
               for item in review["rejected_by_ledger"]), review["rejected_by_ledger"]
    assert len(gl.transactions) == 1


def test_wrapper_cancel_before_posting_marks_the_run_cancelled(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "wrapper_cancel.db")
    path = _file(tmp_path, "statement.pdf", b"cancel statement")
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (
            [_outflow("Row", "5.00", balance_check="ok")],
            {"rows_on_document": 1, "oracle": "balance_chain"}))

    thread = pdf_import.PDFImportThread([path], gl)
    thread._cancelled = True  # as if the progress dialog's Cancel fired first
    out = {}
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()

    assert "error" not in out, out
    assert out["n"] == 0
    assert out["review"]["cancelled"] is True
    assert gl.transactions == []


def test_wrapper_merchant_callback_looks_up_module_globals_at_call_time(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "wrapper_learning.db")
    path = _file(tmp_path, "statement.pdf", b"learning statement")
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (
            [_outflow("Shop", "20.00", balance_check="ok")],
            {"rows_on_document": 1, "oracle": "balance_chain"}))
    learning = []
    monkeypatch.setattr(
        pdf_import, "record_merchant_learning_for_last_transaction",
        lambda *args, **kwargs: learning.append((args, kwargs)))
    monkeypatch.setattr(pdf_import, "category_leg_index", lambda tx: 4)

    out = {}
    thread = pdf_import.PDFImportThread([path], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()

    assert out.get("n") == 1, out
    assert len(learning) == 1
    args, kwargs = learning[0]
    assert args == (gl, "Shop")
    assert kwargs == {"category_line_index": 4}


def test_wrapper_unexpected_prepare_error_emits_error_signal(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "wrapper_prepare_error.db")
    path = _file(tmp_path, "statement.pdf", b"prepare error")
    thread = pdf_import.PDFImportThread([path], gl)
    monkeypatch.setattr(
        pdf_import, "prepare_worksheet",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("prepare exploded")))

    out = {"finished": [], "errors": []}
    thread.finished_signal.connect(lambda n, r: out["finished"].append((n, r)))
    thread.error_signal.connect(lambda m: out["errors"].append(m))
    thread.run()

    assert out["finished"] == []
    assert out["errors"] == ["prepare exploded"]


def test_wrapper_unexpected_error_after_posting_reports_committed_rows(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "wrapper_after_post.db")
    path = _file(tmp_path, "statement.pdf", b"after post error")
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: (
            [_outflow("Shop", "20.00", balance_check="ok")],
            {"rows_on_document": 1, "oracle": "balance_chain"}))
    monkeypatch.setattr(
        pdf_import, "record_merchant_learning_for_last_transaction",
        lambda *args, **kwargs: None)
    monkeypatch.setattr(
        pdf_import, "build_review_dict",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("review exploded")))

    out = {}
    thread = pdf_import.PDFImportThread([path], gl)
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()

    assert "error" not in out, out
    assert out["n"] == 1
    review = out["review"]
    assert review["error"] == "review exploded"
    assert review["rejected_by_ledger"][-1] == {
        "file": "statement.pdf", "date": "", "description": "import stopped",
        "reason": "review exploded",
    }
    assert len(gl.transactions) == 1


# ===========================================================================
# Section 2: the application path through ImportManager
# ===========================================================================

ACCEPTED = QDialog.DialogCode.Accepted
REJECTED_DIALOG = QDialog.DialogCode.Rejected
EVENTS: list[str] = []


def _m_row(file_index=0, row_index=0, state=READY, dropped=False, description=None,
           amount="20.00", date="2026-01-05", balance_check=None, reasons=(),
           match=None, imported_id=None, file_name=None):
    desc = description if description is not None else f"Row {file_index}-{row_index}"
    tx = _outflow(desc, amount, date=date)
    if balance_check is not None:
        tx["balance_check"] = balance_check
    imp = imported_id if imported_id is not None else f"id-{file_index}-{row_index}"
    tx["imported_id"] = imp
    tx["file_key"] = "filekey"
    name = file_name or ("a.pdf" if file_index == 0 else f"file{file_index}.pdf")
    return StagedRow(
        row_key=f"{file_index}:{row_index}", file_index=file_index,
        file_name=name, tx=tx, parsed_tx=dict(tx), imported_id=imp,
        state=state, reasons=tuple(reasons), dropped=dropped, match=match)


def _m_match(row, pending_id):
    return {
        "parsed_tx": row.parsed_tx,
        "pending_id": pending_id,
        "tier": "green",
        "date_diff_days": 0,
        "merchant_similarity": 1.0,
        "match_type": "bank_to_bank",
    }


def _m_file(file_index=0, name=None, rows_parsed=0, rows_on_document=0,
            lines_skipped=0, shortfall=None, oracle="balance_chain",
            error=None, sha256="a" * 64):
    name = name or ("a.pdf" if file_index == 0 else f"file{file_index}.pdf")
    if shortfall is None and rows_on_document is not None:
        shortfall = max(0, rows_on_document - rows_parsed)
    return FileRecord(
        file_index=file_index, file_name=name, sha256=sha256, error=error,
        rows_parsed=rows_parsed, rows_on_document=rows_on_document,
        lines_skipped=lines_skipped, shortfall=shortfall, oracle=oracle)


def _m_data(rows, files=None, run_id="run-1", skipped=None, mismatches=None):
    if files is None:
        indices = sorted({row.file_index for row in rows}) or [0]
        files = []
        for index in indices:
            file_rows = [row for row in rows if row.file_index == index]
            files.append(_m_file(
                file_index=index, rows_parsed=len(file_rows),
                rows_on_document=len(file_rows), shortfall=0))
    return WorksheetData(
        run_id=run_id, files=files, rows=rows,
        skipped_lines=skipped if skipped is not None else [],
        balance_mismatches=mismatches if mismatches is not None else [],
        prepare_ms=4)


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _Button:
    def __init__(self):
        self.enabled = None

    def setEnabled(self, value):
        self.enabled = bool(value)


class _Parent(QWidget):
    def __init__(self):
        super().__init__()
        self.btn_import_pdf = _Button()
        self.is_dark_mode = True


class FakeWorksheetThread:
    instances = []
    next_data = None
    next_error = None

    def __init__(self, files, ledger, bank=None, statement_type="auto",
                 row_source=None, parent=None):
        self.files = list(files)
        self.ledger = ledger
        self.bank = bank
        self.statement_type = statement_type
        self.row_source = row_source
        self.progress_signal = _Signal()
        self.finished_signal = _Signal()
        self.error_signal = _Signal()
        self.started = False
        self.running = False
        self.cancel_requested = False
        self.waited_ms = None
        type(self).instances.append(self)

    def start(self):
        self.started = True
        self.running = True
        EVENTS.append("parse")
        if type(self).next_error:
            self.running = False
            self.error_signal.emit(type(self).next_error)
            return
        data = type(self).next_data
        if callable(data):
            data = data(self)
        if data is not None:
            self.running = False
            self.finished_signal.emit(data)

    def request_cancel(self):
        self.cancel_requested = True

    def isRunning(self):
        return self.running

    def wait(self, timeout_ms):
        self.waited_ms = timeout_ms
        self.running = False
        return True

    def terminate(self):
        self.running = False


class FakePostThread:
    instances = []
    next_summary = None
    next_error = None
    run_real = False

    def __init__(self, data, accepted_keys, ledger, allow_possible_match=False,
                 parent=None):
        self.data = data
        self.accepted_keys = list(accepted_keys)
        self.ledger = ledger
        self.allow_possible_match = allow_possible_match
        self.progress_signal = _Signal()
        self.finished_signal = _Signal()
        self.error_signal = _Signal()
        self.started = False
        self.running = False
        self.cancel_requested = False
        self.waited_ms = None
        type(self).instances.append(self)

    def start(self):
        self.started = True
        self.running = True
        EVENTS.append("post")
        if type(self).run_real:
            summary = worksheet.post_worksheet_rows(
                self.data, self.accepted_keys, self.ledger,
                allow_possible_match=self.allow_possible_match)
            self.running = False
            self.finished_signal.emit(summary)
            return
        if type(self).next_error:
            self.running = False
            self.error_signal.emit(type(self).next_error)
            return
        summary = type(self).next_summary
        if callable(summary):
            summary = summary(self)
        if summary is not None:
            self.running = False
            self.finished_signal.emit(summary)

    def request_cancel(self):
        self.cancel_requested = True

    def isRunning(self):
        return self.running

    def wait(self, timeout_ms):
        self.waited_ms = timeout_ms
        self.running = False
        return True

    def terminate(self):
        self.running = False


class FakeWorksheetDialog:
    instances = []
    next_exec = ACCEPTED
    next_action = ("post", [])
    on_exec = None

    def __init__(self, data, ledger, parent=None, is_dark=False):
        self.data = data
        self.ledger = ledger
        self.parent = parent
        self.is_dark = is_dark
        self._result = type(self).next_exec
        self._action = type(self).next_action
        self.reject_calls = 0
        type(self).instances.append(self)
        EVENTS.append("dialog")

    def exec(self):
        if type(self).on_exec is not None:
            type(self).on_exec(self)
        return self._result

    def action(self):
        return self._action

    def accepted_keys(self):
        if self._action and self._action[0] == "post":
            return list(self._action[1])
        return []

    def reject(self):
        self.reject_calls += 1
        self._result = REJECTED_DIALOG


class FakeSuggestedMatchesDialog:
    instances = []
    next_exec = ACCEPTED
    next_confirmations = []
    next_rejections = []

    def __init__(self, matches, ledger, parent=None):
        self.matches = list(matches)
        self.ledger = ledger
        self.parent = parent
        type(self).instances.append(self)

    def exec(self):
        return type(self).next_exec

    def get_confirmations(self):
        return list(type(self).next_confirmations)

    def get_rejections(self):
        return list(type(self).next_rejections)


class _MessageBoxCapture:
    Icon = import_manager.QMessageBox.Icon
    StandardButton = import_manager.QMessageBox.StandardButton
    last = None
    information_calls = []
    critical_calls = []

    def __init__(self, parent=None):
        self.parent = parent
        self.window_title = ""
        self.text = ""
        self.detail_text = None
        self.icon = None
        self.buttons = None
        type(self).last = self

    def setIcon(self, icon):
        self.icon = icon

    def setWindowTitle(self, title):
        self.window_title = title

    def setText(self, text):
        self.text = text

    def setDetailedText(self, text):
        self.detail_text = text

    def setStandardButtons(self, buttons):
        self.buttons = buttons

    def exec(self):
        EVENTS.append("summary")
        return 0

    @classmethod
    def information(cls, parent, title, text, *args, **kwargs):
        EVENTS.append("summary")
        cls.information_calls.append({"parent": parent, "title": title, "text": text})
        return 0

    @classmethod
    def critical(cls, parent, title, text, *args, **kwargs):
        EVENTS.append("error")
        cls.critical_calls.append({"parent": parent, "title": title, "text": text})
        return 0


def _reset_flow():
    EVENTS.clear()
    FakeWorksheetThread.instances = []
    FakeWorksheetThread.next_data = None
    FakeWorksheetThread.next_error = None
    FakePostThread.instances = []
    FakePostThread.next_summary = None
    FakePostThread.next_error = None
    FakePostThread.run_real = False
    FakeWorksheetDialog.instances = []
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", [])
    FakeWorksheetDialog.on_exec = None
    FakeSuggestedMatchesDialog.instances = []
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = []
    FakeSuggestedMatchesDialog.next_rejections = []
    _MessageBoxCapture.last = None
    _MessageBoxCapture.information_calls = []
    _MessageBoxCapture.critical_calls = []


def _setup_flow(monkeypatch, files):
    _reset_flow()
    monkeypatch.setattr(import_manager, "PdfWorksheetThread", FakeWorksheetThread)
    monkeypatch.setattr(import_manager, "PdfPostThread", FakePostThread)
    monkeypatch.setattr(import_manager, "ImportWorksheetDialog", FakeWorksheetDialog)
    monkeypatch.setattr(import_manager, "SuggestedMatchesDialog",
                        FakeSuggestedMatchesDialog)
    monkeypatch.setattr(import_manager, "QMessageBox", _MessageBoxCapture)
    monkeypatch.setattr(
        import_manager.QFileDialog, "getOpenFileNames",
        staticmethod(lambda *args, **kwargs: ([str(path) for path in files], "")))


def _logs():
    path = config.IMPORT_RUN_LOG_PATH
    if not path.exists():
        return []
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _shown():
    """The most recent summary box: instance branch or static information."""
    if _MessageBoxCapture.last is not None:
        box = _MessageBoxCapture.last
        return {"kind": "instance", "title": box.window_title, "text": box.text,
                "detail": box.detail_text or "", "icon": box.icon}
    call = _MessageBoxCapture.information_calls[-1]
    return {"kind": "information", "title": call["title"], "text": call["text"],
            "detail": "", "icon": None}


def _post_summary_for(thread):
    """A clean post summary matching the keys the manager was asked to post."""
    count = len(thread.accepted_keys)
    return PostSummary(
        run_id=thread.data.run_id, accepted=count, imported=count,
        refused=[], rejected_match_posts=0, cancelled=False, post_ms=2)


# ---------------------------------------------------------------------------
# clean flow, order, log and summary
# ---------------------------------------------------------------------------

def test_app_path_runs_prepare_dialog_post_in_order_and_logs_posted(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_clean.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"clean statement")
    data = _m_data(
        [_m_row(0, 0, READY, description="Row A", balance_check="ok"),
         _m_row(0, 1, READY, description="Row B", balance_check="ok")],
        files=[_m_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0", "0:1"])
    FakePostThread.next_summary = _post_summary_for
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert EVENTS == ["parse", "dialog", "post", "summary"]
    assert len(FakeWorksheetThread.instances) == 1
    assert len(FakeWorksheetDialog.instances) == 1
    assert FakeWorksheetDialog.instances[0].is_dark is True
    assert len(FakePostThread.instances) == 1
    posted_thread = FakePostThread.instances[0]
    assert posted_thread.accepted_keys == ["0:0", "0:1"]
    assert posted_thread.allow_possible_match is False
    assert posted_thread.data is data

    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "posted"
    assert record["run_id"] == "run-1"
    assert record["files"] == [{"name": "a.pdf", "sha256": "a" * 64}]
    assert record["rows_parsed"] == 2
    assert record["rows_on_document"] == 2
    assert record["accepted"] == 2
    assert record["posted"] == 2
    assert record["rejected"] == 0
    assert record["already_imported"] == 0
    assert record["suggested_matches"] == 0
    assert record["rejected_match_posts"] == 0
    assert record["merged"] == 0
    assert record["prepare_ms"] == 4
    assert record["post_ms"] == 2

    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Success"
    assert shown["text"] == "Imported 2 transactions successfully."
    assert imported == [True]
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True
    assert manager.import_thread is None


def test_close_writes_nothing_and_logs_cancelled_at_dialog(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_close.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"close statement")
    data = _m_data(
        [_m_row(0, 0, READY, description="Row A", balance_check="ok"),
         _m_row(0, 1, READY, description="Row B", balance_check="ok")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = REJECTED_DIALOG
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert FakePostThread.instances == [], "Close must not start a post worker"
    assert gl.transactions == []
    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "cancelled_at_dialog"
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert record["rows_parsed"] == 2
    assert record["rows_on_document"] == 2
    assert record["files"] == [{"name": "a.pdf", "sha256": "a" * 64}]
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert _MessageBoxCapture.critical_calls == []
    assert imported == []
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True


def test_none_action_on_an_accepted_dialog_is_treated_as_rejected(
        tmp_path, monkeypatch):
    """A dialog that reports Accepted but returns no action posts nothing and
    is logged as cancelled_at_dialog (never as a post or summary)."""
    gl = _fresh(tmp_path / "app_none_action.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"none action statement")
    data = _m_data([_m_row(0, 0, READY, description="Row A", balance_check="ok")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = (None, [])
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert FakePostThread.instances == []
    record = _logs()[0]
    assert record["outcome"] == "cancelled_at_dialog"
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert imported == []
    assert manager._pdf_session is None


def test_parse_cancel_opens_no_dialog_and_logs_cancelled_during_parse(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_parse_cancel.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"cancel statement")
    data = _m_data([], files=[_m_file(0, "a.pdf", rows_parsed=0,
                                      rows_on_document=0, shortfall=0)])
    data.cancelled = True
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert FakeWorksheetDialog.instances == [], "a parse cancel opens no worksheet"
    assert FakePostThread.instances == []
    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "cancelled_during_parse"
    assert record["rows_parsed"] == 0
    assert record["rows_on_document"] is None
    assert record["accepted"] == 0
    assert record["posted"] == 0
    # data=None at this site: the file names come from the selected paths.
    assert record["files"] == [{"name": "a.pdf", "sha256": None}]
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert imported == []
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True


# ---------------------------------------------------------------------------
# all-Possible-match re-import and the declined-match second worker
# ---------------------------------------------------------------------------

def _all_possible_match_data(gl, descriptions=("Coffee Shop",)):
    rows = []
    for index, description in enumerate(descriptions):
        existing = _pre_post(
            gl, f"2026-01-0{index + 1}", description, "20.00")
        row = _m_row(
            0, index, POSSIBLE_MATCH, description=description,
            amount="20.00", date=f"2026-01-0{index + 1}")
        row.match = _m_match(row, existing.id)
        rows.append(row)
    files = [_m_file(0, "a.pdf", rows_parsed=len(rows),
                     rows_on_document=len(rows), shortfall=0)]
    return _m_data(rows, files=files), rows


def test_all_possible_match_opens_merge_dialog_with_nothing_posted_before(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_all_match.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"match statement")
    data, rows = _all_possible_match_data(gl, ("Coffee Shop", "Grocery Store",
                                               "Book Shop"))
    assert len(gl.transactions) == 3
    before = [tx.id for tx in gl.transactions]
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("review", [])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = [row.match for row in rows]
    FakeSuggestedMatchesDialog.next_rejections = []
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    # Nothing was posted before the merge dialog: no post worker was created
    # (no "post" action and no declined keys).
    assert FakePostThread.instances == []
    assert len(FakeSuggestedMatchesDialog.instances) == 1
    assert len(FakeSuggestedMatchesDialog.instances[0].matches) == 3
    # The suggested matches carry the staged rows' own statement ids.
    suggested = FakeSuggestedMatchesDialog.instances[0].matches
    assert suggested[0]["parsed_tx"]["imported_id"] == rows[0].imported_id

    # Confirmed merges are edits only (the ledger's edit path voids the pending
    # row and posts the merged row): still exactly three live money rows, now
    # reconciled and carrying the statement ids -- no new statement row.
    live = [tx for tx in gl.transactions
            if not tx.is_voided and tx.reverses_tx_id is None]
    assert len(live) == 3
    assert sorted(tx.imported_id for tx in live) == sorted(
        row.imported_id for row in rows)
    assert all(tx.reconciled for tx in live)

    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "duplicates_only"
    assert record["posted"] == 0
    assert record["accepted"] == 0
    assert record["merged"] == 3
    assert record["already_imported"] == 0
    assert record["suggested_matches"] == 3
    assert record["rejected_match_posts"] == 0

    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Import Complete"
    assert shown["text"] == (
        "Nothing was posted. 3 possible duplicates were merged into existing rows.")
    assert imported == [True]
    assert manager._pdf_session is None


def test_confirming_merges_counts_only_successful_merges_and_reports_errors(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_merge_error.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"merge error statement")
    data, rows = _all_possible_match_data(gl, ("Coffee Shop", "Grocery Store"))
    assert len(gl.transactions) == 2
    before = [tx.id for tx in gl.transactions]
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("review", [])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    # First confirmation merges; second targets a pending id that no longer
    # exists, so it fails and is not counted in merged.
    missing_pending = dict(rows[1].match)
    missing_pending["pending_id"] = 999999
    FakeSuggestedMatchesDialog.next_confirmations = [rows[0].match, missing_pending]
    FakeSuggestedMatchesDialog.next_rejections = []

    manager.start_pdf_import(None, "auto")

    assert FakePostThread.instances == []
    live = [tx for tx in gl.transactions
            if not tx.is_voided and tx.reverses_tx_id is None]
    assert len(live) == 2
    first = next(tx for tx in live if tx.imported_id == rows[0].imported_id)
    assert first.reconciled is True
    second = next(tx for tx in live if tx.description == "Grocery Store")
    assert second.reconciled is False and second.imported_id is None

    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    # merged is successful merges only: 2 confirmations - 1 failed merge.
    assert record["outcome"] == "duplicates_only"
    assert record["merged"] == 1
    assert record["posted"] == 0
    assert record["accepted"] == 0
    assert "merge_errors" not in record

    shown = _shown()
    assert shown["kind"] == "instance"
    assert shown["title"] == "Import Complete - Review Needed"
    assert shown["text"].startswith(
        "Nothing was posted. 1 possible duplicate was merged into existing rows.")
    assert "However, 1 suggested merge(s) could not be applied. Please review before trusting this import." in shown["text"]
    assert "=== Suggested merges that could not be applied ===" in shown["detail"]
    assert "Merge skipped: pending transaction 999999 no longer exists." in shown["detail"]


def test_declining_a_match_starts_the_second_worker_and_counts_totals(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_declined.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"declined statement")
    # One worksheet row + one Possible match: the batch posts 1, the declined
    # match posts 1 more in the second worker; accepted is the total (2).
    existing = _pre_post(gl, "2026-01-05", "Coffee Shop", "20.00")
    ready = _m_row(0, 0, READY, description="Ready row", amount="5.00",
                   date="2026-01-06", balance_check="ok")
    possible = _m_row(0, 1, POSSIBLE_MATCH, description="Coffee Shop",
                      amount="20.00", date="2026-01-05")
    possible.match = _m_match(possible, existing.id)
    data = _m_data([ready, possible], files=[_m_file(
        0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0"])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = []      # confirm nothing
    FakeSuggestedMatchesDialog.next_rejections = [possible.parsed_tx]  # decline it
    FakePostThread.next_summary = _post_summary_for
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    # Two workers: the worksheet batch, then the declined match.
    assert len(FakePostThread.instances) == 2
    batch, declined = FakePostThread.instances
    assert batch.accepted_keys == ["0:0"]
    assert batch.allow_possible_match is False
    assert declined.accepted_keys == ["0:1"]
    assert declined.allow_possible_match is True
    assert declined.data is data

    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "posted"
    assert record["accepted"] == 2          # 1 worksheet + 1 declined key
    assert record["posted"] == 2            # includes the declined-match post
    assert record["rejected_match_posts"] == 1
    assert record["merged"] == 0
    assert record["suggested_matches"] == 1

    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Success"
    assert shown["text"] == "Imported 2 transactions successfully."
    assert imported == [True]
    assert manager._pdf_session is None


def test_declined_post_cancel_logs_cancelled_during_post_and_summary_copy(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_declined_cancel.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"declined cancel statement")
    data, rows = _all_possible_match_data(
        gl, ("Coffee Shop", "Grocery Store", "Book Shop"))
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("review", [])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = []
    FakeSuggestedMatchesDialog.next_rejections = [row.parsed_tx for row in rows]

    def cancelled_declined(thread):
        return PostSummary(
            run_id=thread.data.run_id, accepted=3, imported=1, refused=[],
            rejected_match_posts=1, cancelled=True, post_ms=2)

    FakePostThread.next_summary = cancelled_declined
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert len(FakePostThread.instances) == 1
    assert FakePostThread.instances[0].allow_possible_match is True
    assert FakePostThread.instances[0].accepted_keys == ["0:0", "0:1", "0:2"]

    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "cancelled_during_post"
    assert record["posted"] == 1
    assert record["accepted"] == 3          # total intended: declined keys
    assert record["rejected_match_posts"] == 1
    assert record["merged"] == 0
    assert record["suggested_matches"] == 3

    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Import Complete"       # never Success when cancelled
    assert shown["text"] == "Posted 1 of 3 rows before cancelling."
    assert "Success" not in shown["title"]
    assert imported == [True]
    assert manager._pdf_session is None


def test_declined_post_cancel_with_two_keys_reads_one_of_two(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_declined_cancel2.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"declined cancel two")
    data, rows = _all_possible_match_data(gl, ("Coffee Shop", "Grocery Store"))
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("review", [])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = []
    FakeSuggestedMatchesDialog.next_rejections = [row.parsed_tx for row in rows]
    FakePostThread.next_summary = lambda thread: PostSummary(
        run_id=thread.data.run_id, accepted=2, imported=1, refused=[],
        rejected_match_posts=1, cancelled=True, post_ms=2)

    manager.start_pdf_import(None, "auto")

    record = _logs()[0]
    assert record["outcome"] == "cancelled_during_post"
    assert record["posted"] == 1
    assert record["accepted"] == 2
    assert record["rejected_match_posts"] == 1
    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["text"] == "Posted 1 of 2 rows before cancelling."
    assert shown["title"] == "Import Complete"


def test_declined_match_refusal_appears_in_rejected_by_ledger_and_post_failed(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_declined_refusal.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"declined refusal statement")
    data, rows = _all_possible_match_data(gl, ("Coffee Shop",))
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("review", [])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = []
    FakeSuggestedMatchesDialog.next_rejections = [rows[0].parsed_tx]
    refusal = {
        "file": "a.pdf", "row_key": "0:0", "date": "2026-01-05",
        "description": "Coffee Shop", "reason": "ledger said no",
    }
    FakePostThread.next_summary = lambda thread: PostSummary(
        run_id=thread.data.run_id, accepted=1, imported=0, refused=[refusal],
        rejected_match_posts=0, cancelled=False, post_ms=2)

    manager.start_pdf_import(None, "auto")

    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    # accepted > 0, all refused, D > 0, not cancelled -> post_failed.
    assert record["outcome"] == "post_failed"
    assert record["accepted"] == 1
    assert record["posted"] == 0
    assert record["rejected_match_posts"] == 0
    assert record["suggested_matches"] == 1

    shown = _shown()
    assert shown["kind"] == "instance"
    assert shown["title"] == "Import Complete - Review Needed"
    assert shown["text"].startswith("Nothing was posted.")
    assert "However, 1 transaction(s) were rejected by the ledger. Please review before trusting this import." in shown["text"]
    assert "Imported 0 transactions successfully." not in shown["text"]
    assert "=== Transactions rejected by the ledger ===" in shown["detail"]
    assert "[a.pdf] 2026-01-05 - Coffee Shop: ledger said no" in shown["detail"]
    assert shown["icon"] == _MessageBoxCapture.Icon.Information


def test_batch_all_refused_with_a_possible_match_logs_post_failed_when_merge_rejected(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_batch_refused.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"batch refused statement")
    existing = _pre_post(gl, "2026-01-05", "Coffee Shop", "20.00")
    ready = _m_row(0, 0, READY, description="Ready row", amount="5.00",
                   date="2026-01-06", balance_check="ok")
    possible = _m_row(0, 1, POSSIBLE_MATCH, description="Coffee Shop",
                      amount="20.00", date="2026-01-05")
    possible.match = _m_match(possible, existing.id)
    data = _m_data([ready, possible], files=[_m_file(
        0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)])
    refusal = {
        "file": "a.pdf", "row_key": "0:0", "date": "2026-01-06",
        "description": "Ready row", "reason": "ledger said no",
    }
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0"])
    FakeSuggestedMatchesDialog.next_exec = REJECTED_DIALOG  # user declines review
    FakePostThread.next_summary = lambda thread: PostSummary(
        run_id=thread.data.run_id, accepted=1, imported=0, refused=[refusal],
        rejected_match_posts=0, cancelled=False, post_ms=2)

    manager.start_pdf_import(None, "auto")

    assert len(FakeSuggestedMatchesDialog.instances) == 1
    assert FakePostThread.instances[0].allow_possible_match is False
    record = _logs()[0]
    assert record["outcome"] == "post_failed"
    assert record["accepted"] == 1
    assert record["posted"] == 0
    assert record["suggested_matches"] == 1
    assert record["merged"] == 0
    shown = _shown()
    assert shown["kind"] == "instance"
    assert shown["title"] == "Import Complete - Review Needed"
    assert "However, 1 transaction(s) were rejected by the ledger." in shown["text"]
    assert "Imported 0 transactions successfully." not in shown["text"]


# ---------------------------------------------------------------------------
# Done, Already imported, Needs a check, not_posted/unverified detail
# ---------------------------------------------------------------------------

def test_all_already_imported_reaches_summary_through_done(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_already.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"already statement")
    data = _m_data(
        [_m_row(0, 0, ALREADY_IMPORTED, description="Old A"),
         _m_row(0, 1, ALREADY_IMPORTED, description="Old B")],
        files=[_m_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("done", [])
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert FakePostThread.instances == [], "Done must not start a post worker"
    record = _logs()[0]
    assert record["outcome"] == "nothing_to_post"
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert record["already_imported"] == 2
    assert record["suggested_matches"] == 0
    assert record["merged"] == 0
    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Import Complete"
    assert shown["text"] == (
        "Nothing new was posted. Skipped 2 line(s) already imported from this "
        "statement (duplicate statement id).")
    assert "Imported 0 transactions successfully." not in shown["text"]
    assert imported == [True]
    assert manager._pdf_session is None


def test_all_needs_a_check_gives_done_and_nothing_to_post(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_needs.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"needs statement")
    data = _m_data(
        [_m_row(0, 0, NEEDS_CHECK, description="Check A", amount="7.00"),
         _m_row(0, 1, NEEDS_CHECK, description="Check B", amount="8.00")],
        files=[_m_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("done", [])

    manager.start_pdf_import(None, "auto")

    assert FakePostThread.instances == []
    record = _logs()[0]
    assert record["outcome"] == "nothing_to_post"
    assert record["accepted"] == 0
    assert record["posted"] == 0
    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Import Complete"
    assert shown["text"] == "Nothing was posted."
    assert "However" not in shown["text"]


def test_not_posted_detail_unverified_count_and_bad_date_summary(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_detail.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"detail statement")
    bad = _m_row(0, 0, REJECTED, description="Bad date row", amount="9.00",
                 date="05/01/2026",
                 reasons=("Date could not be read: '05/01/2026'",))
    unverified = _m_row(0, 1, UNVERIFIED, description="Unverified row",
                        amount="6.00")
    ready = _m_row(0, 2, READY, description="Ready row", amount="5.00",
                   balance_check="ok")
    data = _m_data([bad, unverified, ready], files=[_m_file(
        0, "a.pdf", rows_parsed=3, rows_on_document=3, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:2"])
    FakePostThread.next_summary = _post_summary_for

    manager.start_pdf_import(None, "auto")

    record = _logs()[0]
    assert record["outcome"] == "posted"
    assert record["accepted"] == 1
    assert record["posted"] == 1
    assert record["rejected"] == 1      # the bad-date Cannot post row
    assert record["already_imported"] == 0
    assert record["rows_parsed"] == 3
    assert record["rows_on_document"] == 3

    shown = _shown()
    assert shown["kind"] == "instance"
    assert shown["title"] == "Import Complete - Review Needed"
    assert shown["text"].startswith("Imported 1 transactions successfully.")
    assert "However, 1 transaction(s) could not be balance-checked; 1 row(s) were not posted. Please review before trusting this import." in shown["text"]
    assert "=== Rows not posted ===" in shown["detail"]
    assert "[a.pdf] 05/01/2026 - Bad date row: Date could not be read: '05/01/2026'" in shown["detail"]
    assert shown["icon"] == _MessageBoxCapture.Icon.Information


# ---------------------------------------------------------------------------
# zero rows, post cancelled, errors, shutdown, second import, CUJ 9
# ---------------------------------------------------------------------------

def test_zero_row_close_logs_no_rows(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_no_rows.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "empty.pdf", b"empty statement")
    data = _m_data([], files=[_m_file(
        0, "empty.pdf", rows_parsed=0, rows_on_document=0, shortfall=0,
        oracle="none")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = REJECTED_DIALOG
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert FakePostThread.instances == []
    record = _logs()[0]
    assert record["outcome"] == "no_rows"
    assert record["rows_parsed"] == 0
    assert record["rows_on_document"] == 0
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert record["files"] == [{"name": "empty.pdf", "sha256": "a" * 64}]
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert imported == []
    assert manager._pdf_session is None


def test_zero_row_run_with_a_file_error_logs_parse_failed(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_scan.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "scan.pdf", b"scan statement")
    data = _m_data([], files=[_m_file(
        0, "scan.pdf", sha256=None,
        error="Unable to detect bank. Please choose the bank manually.",
        rows_parsed=0, rows_on_document=None, shortfall=None, oracle="none")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = REJECTED_DIALOG
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    record = _logs()[0]
    assert record["outcome"] == "parse_failed"
    assert record["rows_parsed"] == 0
    assert record["rows_on_document"] is None
    assert record["files"] == [{"name": "scan.pdf", "sha256": None}]
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert imported == []
    assert manager._pdf_session is None


def test_post_cancelled_with_a_possible_match_skips_merge_dialog(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_post_cancel.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"post cancel statement")
    existing = _pre_post(gl, "2026-01-05", "Coffee Shop", "20.00")
    ready_a = _m_row(0, 0, READY, description="Ready A", amount="5.00",
                     date="2026-01-06", balance_check="ok")
    ready_b = _m_row(0, 1, READY, description="Ready B", amount="6.00",
                     date="2026-01-07", balance_check="ok")
    possible = _m_row(0, 2, POSSIBLE_MATCH, description="Coffee Shop",
                      amount="20.00", date="2026-01-05")
    possible.match = _m_match(possible, existing.id)
    data = _m_data([ready_a, ready_b, possible], files=[_m_file(
        0, "a.pdf", rows_parsed=3, rows_on_document=3, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0", "0:1"])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = [possible.match]
    FakeSuggestedMatchesDialog.next_rejections = [possible.parsed_tx]
    FakePostThread.next_summary = lambda thread: PostSummary(
        run_id=thread.data.run_id, accepted=2, imported=1, refused=[],
        rejected_match_posts=0, cancelled=True, post_ms=2)
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    # The merge dialog and the declined worker are skipped after a cancelled post.
    assert FakeSuggestedMatchesDialog.instances == []
    assert len(FakePostThread.instances) == 1
    record = _logs()[0]
    assert record["outcome"] == "cancelled_during_post"
    assert record["posted"] == 1
    assert record["accepted"] == 2
    assert record["rejected_match_posts"] == 0
    assert record["suggested_matches"] == 1
    assert record["merged"] == 0
    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Import Complete"
    assert shown["text"] == "Posted 1 of 2 rows before cancelling."
    assert imported == [True]


def test_on_pdf_error_parse_failure_clears_session_and_does_not_block_later_import(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_parse_error.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"parse error statement")
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_error = "parser exploded"
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert FakeWorksheetDialog.instances == []
    logs = _logs()
    assert len(logs) == 1
    record = logs[0]
    assert record["outcome"] == "parse_failed"
    assert record["rows_parsed"] == 0
    assert record["rows_on_document"] is None
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert record["prepare_ms"] is None
    assert record["post_ms"] is None
    # data=None at this site: file names come from the selected session paths.
    assert record["files"] == [{"name": "a.pdf", "sha256": None}]
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert len(_MessageBoxCapture.critical_calls) == 1
    assert _MessageBoxCapture.critical_calls[0]["title"] == "Import Error"
    assert _MessageBoxCapture.critical_calls[0]["text"] == "parser exploded"
    assert imported == []
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True

    # A later import is not blocked: the session was cleared.
    FakeWorksheetThread.next_error = None
    FakeWorksheetThread.next_data = _m_data(
        [_m_row(0, 0, ALREADY_IMPORTED, description="Old")],
        files=[_m_file(0, "a.pdf", rows_parsed=1, rows_on_document=1, shortfall=0)])
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("done", [])
    manager.start_pdf_import(None, "auto")

    logs = _logs()
    assert len(logs) == 2
    assert logs[1]["outcome"] == "nothing_to_post"
    assert manager._pdf_session is None


def test_on_pdf_error_post_failure_logs_post_failed(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_post_error.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"post error statement")
    data = _m_data(
        [_m_row(0, 0, READY, description="Row A", balance_check="ok"),
         _m_row(0, 1, READY, description="Row B", balance_check="ok")],
        files=[_m_file(0, "a.pdf", rows_parsed=2, rows_on_document=2, shortfall=0)])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0", "0:1"])
    FakePostThread.next_error = "post exploded"
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    record = _logs()[0]
    # The phase is "post" when the post worker fails.
    assert record["outcome"] == "post_failed"
    assert record["files"] == [{"name": "a.pdf", "sha256": "a" * 64}]
    assert record["rows_parsed"] == 2
    assert record["rows_on_document"] == 2
    assert record["rejected"] == 0
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert record["post_ms"] is None
    assert _MessageBoxCapture.information_calls == []
    assert _MessageBoxCapture.critical_calls[-1]["text"] == "post exploded"
    assert imported == []
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True


def test_error_in_the_declined_match_worker_logs_post_failed(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_declined_error.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"declined error statement")
    data, rows = _all_possible_match_data(gl, ("Coffee Shop",))
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("review", [])
    FakeSuggestedMatchesDialog.next_exec = ACCEPTED
    FakeSuggestedMatchesDialog.next_confirmations = []
    FakeSuggestedMatchesDialog.next_rejections = [rows[0].parsed_tx]
    FakePostThread.next_error = "declined worker exploded"
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    assert len(FakePostThread.instances) == 1
    assert FakePostThread.instances[0].allow_possible_match is True
    record = _logs()[0]
    assert record["outcome"] == "post_failed"     # phase is "post"
    assert record["accepted"] == 0                # the empty review-action post
    assert record["posted"] == 0
    assert record["suggested_matches"] == 1
    assert record["merged"] == 0
    assert record["files"] == [{"name": "a.pdf", "sha256": "a" * 64}]
    assert record["rows_parsed"] == 1
    assert record["rows_on_document"] == 1
    assert _MessageBoxCapture.critical_calls[-1]["text"] == "declined worker exploded"
    assert imported == []
    assert manager._pdf_session is None


def test_shutdown_while_the_worksheet_is_open_rejects_it(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_shutdown_review.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"shutdown review statement")
    data = _m_data(
        [_m_row(0, 0, READY, description="Row A", balance_check="ok"),
         _m_row(0, 1, READY, description="Row B", balance_check="ok")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0", "0:1"])
    shutdown_results = []
    FakeWorksheetDialog.on_exec = lambda dialog: shutdown_results.append(
        manager.shutdown(timeout_ms=500))
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    dialog = FakeWorksheetDialog.instances[0]
    assert shutdown_results == [True]
    assert dialog.reject_calls == 1, "shutdown must reject the open dialog"
    assert FakePostThread.instances == [], "no post worker may start"
    logs = _logs()
    assert len(logs) == 1
    assert logs[0]["outcome"] == "cancelled_at_dialog"
    assert _MessageBoxCapture.last is None
    assert _MessageBoxCapture.information_calls == []
    assert imported == []
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True


def test_shutdown_during_a_post_worker_cancels_the_session_thread(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_shutdown_post.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"shutdown post statement")
    data = _m_data(
        [_m_row(0, 0, READY, description="Row A", balance_check="ok"),
         _m_row(0, 1, READY, description="Row B", balance_check="ok")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", ["0:0", "0:1"])
    FakePostThread.next_summary = None       # the worker stays "running"
    imported = []
    manager.data_imported.connect(lambda: imported.append(True))

    manager.start_pdf_import(None, "auto")

    # The dialog accepted and the post worker is running; the session holds it.
    assert manager._pdf_session is not None
    assert manager._pdf_session["phase"] == "post"
    worker = manager._pdf_session["thread"]
    assert worker is FakePostThread.instances[0]
    assert manager.is_import_running() is True

    stopped = manager.shutdown(timeout_ms=1234)

    assert stopped is True
    assert worker.cancel_requested is True
    assert worker.waited_ms == 1234
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert parent.btn_import_pdf.enabled is True
    assert imported == []


def test_second_import_is_refused_while_the_worksheet_is_open(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_second.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"second import statement")
    data = _m_data([_m_row(0, 0, READY, description="Row A", balance_check="ok")])
    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("done", [])
    refusals = []

    def try_second(dialog):
        before = len(FakeWorksheetThread.instances)
        # A second click while the worksheet is open: refused, no new worker.
        manager.start_pdf_import(None, "auto")
        refusals.append(len(FakeWorksheetThread.instances) - before)
        dialog._result = REJECTED_DIALOG       # the user then closes the dialog

    FakeWorksheetDialog.on_exec = try_second

    manager.start_pdf_import(None, "auto")

    assert refusals == [0], "a second import created a new parse worker"
    titles = [call["title"] for call in _MessageBoxCapture.information_calls]
    assert "Import Already Running" in titles
    assert len(FakeWorksheetThread.instances) == 1
    assert len(FakeWorksheetDialog.instances) == 1
    record = _logs()[0]
    assert record["outcome"] == "cancelled_at_dialog"
    assert manager._pdf_session is None


def test_cuj9_close_create_account_reimport_posts_with_the_same_id(
        tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "app_cuj9.db")
    parent = _Parent()
    manager = import_manager.ImportManager(gl, parent)
    path = _file(tmp_path, "a.pdf", b"cuj9 statement")
    entry = (
        [_outflow("Missing row", "8.00", date="2026-01-05",
                  contra="Not An Account", balance_check="ok")],
        {"rows_on_document": 1, "oracle": "balance_chain"},
    )
    file_key = _key(path)
    data1 = prepare_worksheet([path], gl, _Source({"a.pdf": entry}))
    row1 = data1.rows[0]
    assert row1.state == REJECTED
    assert row1.reasons == ("Missing account: Not An Account",)
    assert row1.imported_id == f"{file_key}::2026-01-05::Missing row::-8.00::0"

    _setup_flow(monkeypatch, [path])
    FakeWorksheetThread.next_data = data1
    FakeWorksheetDialog.next_exec = REJECTED_DIALOG     # Close: do nothing
    FakePostThread.run_real = True
    manager.start_pdf_import(None, "auto")

    assert gl.transactions == [], "Close must leave the ledger unchanged"
    assert _logs()[0]["outcome"] == "cancelled_at_dialog"
    assert manager._pdf_session is None

    # The user creates the missing account and re-imports the same PDF.
    ok, message = gl.create_account("Not An Account", "Asset")
    assert ok, message
    data2 = prepare_worksheet([path], gl, _Source({"a.pdf": entry}))
    row2 = data2.rows[0]
    assert row2.state == READY
    assert row2.imported_id == row1.imported_id

    FakeWorksheetThread.next_data = data2
    FakeWorksheetDialog.next_exec = ACCEPTED
    FakeWorksheetDialog.next_action = ("post", [row2.row_key])
    FakePostThread.run_real = True
    manager.start_pdf_import(None, "auto")

    posted = [tx for tx in gl.transactions
              if tx.imported_id == row1.imported_id]
    assert len(posted) == 1
    assert posted[0].description == "Missing row"
    logs = _logs()
    assert len(logs) == 2
    assert logs[0]["outcome"] == "cancelled_at_dialog"
    assert logs[1]["outcome"] == "posted"
    assert logs[1]["posted"] == 1
    assert logs[1]["accepted"] == 1
    assert logs[1]["files"] == [{
        "name": "a.pdf", "sha256": hashlib.sha256(b"cuj9 statement").hexdigest()}]
    shown = _shown()
    assert shown["kind"] == "information"
    assert shown["title"] == "Success"
    assert shown["text"] == "Imported 1 transactions successfully."
    assert manager._pdf_session is None
