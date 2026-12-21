"""P1-7 (board card t_6k1ukyw4): concurrency hardening.

Three acceptance criteria, each with a red test first:

c1 -- the ledger's in-memory transaction/account lists were mutated from the
sync server, the import QThreads and the GUI with no lock. A reader could see
one line posted but the transaction not yet in the list (or vice versa).
One RLock owned by the ledger now covers the publish/mutation paths and the
public transaction snapshots.

c2 -- closing the window never stopped the running import QThread: the worker
ran on while ``closeEvent`` closed the ledger under it. The manager now tracks
the thread, asks it to cancel, waits (bounded), and only then closes the books;
a second import is refused while one runs.

c3 -- the deep-audit child opened the live database with the writing
constructor, running ``_init_db``/migrations against the user's DB. There is
now a read-only open path (skips schema creation and migrations, opens the
existing file) and the deep-audit test uses it.

These tests fail against the unfixed code.
"""
import os
import sys
import threading
import time
from decimal import Decimal

import pytest
from sqlcipher3 import dbapi2 as sqlcipher_dbapi

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QThread
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow

import import_manager
import pdf_import
import ui_main
from ledger import GeneralLedger

DEK = "cd" * 32


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _ledger(tmp_path, name="a.db"):
    gl = GeneralLedger(str(tmp_path / name), DEK)
    gl.set_base_currency("CAD")
    return gl


def _post(gl, description, amount="4.50"):
    return gl.record_transaction(
        "2026-01-05", description,
        [("Groceries", amount, "0"), ("Checking Account", "0", amount)],
        actor="tester", surface="test")


# --------------------------------------------------------------------------
# c1: no half-applied state for concurrent readers
# --------------------------------------------------------------------------
def test_a_reader_cannot_see_a_half_applied_transaction(tmp_path):
    """A reader must wait for the publish instead of observing its middle.

    The writer is paused after its account entries were applied but before the
    transaction was appended. With the ledger lock the UI snapshot waits; the
    unfixed code returns immediately in exactly that inconsistent state.
    """
    gl = _ledger(tmp_path)
    applied = threading.Event()
    release = threading.Event()
    original_apply = gl._apply_transaction_to_accounts

    def paused_apply(tx):
        original_apply(tx)
        applied.set()
        release.wait(5)

    gl._apply_transaction_to_accounts = paused_apply
    result = {}

    def writer():
        result["outcome"] = _post(gl, "paused")

    writer_thread = threading.Thread(target=writer, daemon=True)
    writer_thread.start()
    try:
        assert applied.wait(5), "the paused writer never reached the publish step"

        snapshot = {}

        def reader():
            snapshot["transactions"] = gl.get_transactions()
            snapshot["entries"] = sum(len(account.entries)
                                      for account in gl.accounts.values())

        reader_thread = threading.Thread(target=reader, daemon=True)
        reader_thread.start()
        reader_thread.join(0.5)
        assert reader_thread.is_alive(), (
            "the UI snapshot returned while the transaction was half-applied "
            f"(account entries applied, transaction list: "
            f"{[t.description for t in gl.get_transactions()]})")
    finally:
        release.set()
        writer_thread.join(5)
        reader_thread.join(5)

    ok, message = result["outcome"]
    assert ok, message
    assert not reader_thread.is_alive()
    transactions = snapshot["transactions"]
    assert len(transactions) == 1
    assert snapshot["entries"] == sum(len(tx.lines) for tx in transactions), (
        "the transaction snapshot and the account entries disagree")


def test_concurrent_writers_and_a_reader_keep_the_ledger_consistent(tmp_path):
    """Four writer threads and a reader: no exception and no partial state."""
    gl = _ledger(tmp_path)
    errors = []
    stop = threading.Event()

    def write(index):
        try:
            for n in range(10):
                ok, message = _post(gl, f"tx-{index}-{n}")
                if not ok:
                    errors.append(message)
        except Exception as error:      # a half-applied read/write race
            errors.append(repr(error))

    def read():
        try:
            while not stop.is_set():
                transactions, entry_counts = gl.read_snapshot()
                for tx in transactions:
                    assert len(tx.lines) == 2, f"partial transaction: {tx!r}"
                assert sum(entry_counts.values()) == sum(
                    len(tx.lines) for tx in transactions), (
                    "account entries and transaction list disagree")
        except Exception as error:
            errors.append(repr(error))

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    writers = [threading.Thread(target=write, args=(i,), daemon=True)
               for i in range(4)]
    for thread in writers:
        thread.start()
    for thread in writers:
        thread.join(30)
    stop.set()
    reader.join(10)

    assert errors == [], errors
    assert len(gl.get_transactions()) == 40
    assert sum(len(account.entries) for account in gl.accounts.values()) == 80


def test_get_transactions_returns_a_snapshot_not_the_live_list(tmp_path):
    """A caller sorting the returned list must not reorder the ledger."""
    gl = _ledger(tmp_path)
    ok, message = _post(gl, "first")
    assert ok, message
    ok, message = _post(gl, "second")
    assert ok, message

    snapshot = gl.get_transactions()
    snapshot.clear()
    assert len(gl.transactions) == 2


def test_a_sync_style_batch_publishes_to_readers_as_one_unit(tmp_path):
    """The sync server's batch path: readers see none or all of the batch."""
    gl = _ledger(tmp_path)
    errors = []
    stop = threading.Event()

    def read():
        try:
            while not stop.is_set():
                transactions, entry_counts = gl.read_snapshot()
                assert sum(entry_counts.values()) == sum(
                    len(tx.lines) for tx in transactions), (
                    "a batch was half-published to the reader")
                assert len(transactions) % 5 == 0, (
                    f"a partial sync batch became visible: {len(transactions)}")
        except Exception as error:
            errors.append(repr(error))

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        with gl.batch():
            for n in range(5):
                ok, message = gl.record_transaction(
                    "2026-01-05", f"sync-{n}",
                    [("Groceries", "1.00", "0"),
                     ("Checking Account", "0", "1.00")],
                    imported_id=f"sync-{n}", surface="sync")
                assert ok, message
    finally:
        stop.set()
        reader.join(10)

    assert errors == [], errors
    assert len(gl.get_transactions()) == 5, \
        "the committed batch was not published as one unit"


def test_balance_and_report_readers_wait_for_the_whole_publish(tmp_path,
                                                               monkeypatch):
    """Balance/report readers must not render one leg of a two-line publish.

    The writer is paused inside the second account's ``add_entry`` (it holds
    the ledger lock at that point). Each reader below used to return the
    half-applied pair Groceries 4.50 / Checking 0.00; after the fix they take
    the same lock and wait for the complete pair.
    """
    import ledger as ledger_module

    gl = _ledger(tmp_path)
    paused = threading.Event()
    release = threading.Event()
    original_add_entry = ledger_module.Account.add_entry
    calls = {"count": 0}

    def paused_add_entry(self, *args, **kwargs):
        original_add_entry(self, *args, **kwargs)
        calls["count"] += 1
        if calls["count"] == 1:
            paused.set()
            release.wait(5)

    monkeypatch.setattr(ledger_module.Account, "add_entry", paused_add_entry)

    outcome = {}
    writer = threading.Thread(
        target=lambda: outcome.update(result=_post(gl, "two legs")))
    writer.start()

    readers = {
        "running_balance_as_of": lambda: (
            gl.running_balance_as_of("Groceries", "2026-01-31"),
            gl.running_balance_as_of("Checking Account", "2026-01-31")),
        "balance_sheet_data": lambda: gl.balance_sheet_data("2026-01-31"),
        "trial_balance_data": lambda: gl.trial_balance_data("2026-01-31"),
        "Account.get_balance": lambda: (
            gl.accounts["Groceries"].get_balance(),
            gl.accounts["Checking Account"].get_balance()),
    }
    observations = {}
    threads = {}
    try:
        assert paused.wait(5), "the writer never reached the second leg"
        for name, reader in readers.items():
            captured = {}
            observations[name] = captured

            def run(run_reader=reader, into=captured):
                try:
                    into["value"] = run_reader()
                except Exception as error:
                    into["error"] = repr(error)

            thread = threading.Thread(target=run, daemon=True)
            threads[name] = thread
            thread.start()
            thread.join(0.3)
            assert thread.is_alive(), (
                f"{name} returned a half-applied balance: "
                f"{captured.get('value')!r} {captured.get('error', '')}")
    finally:
        release.set()
        writer.join(5)
        for thread in threads.values():
            thread.join(5)

    ok, message = outcome["result"]
    assert ok, message
    assert not any(getattr(thread, "is_alive")() for thread in threads.values())
    for name, captured in observations.items():
        assert "error" not in captured, f"{name} raised: {captured['error']}"
    assert gl.running_balance_as_of("Groceries", "2026-01-31") == Decimal("4.50")
    assert gl.running_balance_as_of("Checking Account", "2026-01-31") == \
        Decimal("-4.50")
    # Every reader that waited sees the complete pair.
    assert observations["running_balance_as_of"]["value"] == (
        Decimal("4.50"), Decimal("-4.50"))
    assert observations["Account.get_balance"]["value"] == (
        Decimal("4.50"), Decimal("-4.50"))


def test_account_create_and_delete_cannot_break_a_report_iteration(tmp_path,
                                                                   monkeypatch):
    """A report reader iterating accounts must not race a create/delete.

    The reader is paused inside its in-memory iteration; a writer then
    creates an account. Without the lock the dict changes size and the
    reader raises "dictionary changed size during iteration".
    """
    import ledger as ledger_module

    gl = _ledger(tmp_path)
    paused = threading.Event()
    release = threading.Event()
    original_get_balance = ledger_module.Account.get_balance
    state = {"first": True}

    def paused_get_balance(self):
        if state["first"] and threading.current_thread() is not threading.main_thread():
            state["first"] = False
            paused.set()
            release.wait(5)
        return original_get_balance(self)

    monkeypatch.setattr(ledger_module.Account, "get_balance", paused_get_balance)

    errors = []
    written = threading.Event()

    def reader():
        try:
            gl.balance_sheet()
        except Exception as error:
            errors.append(repr(error))

    def churn():
        ok, message = gl.create_account("Churn Account", "Asset")
        if not ok:
            errors.append(message)
        written.set()

    reader_thread = threading.Thread(target=reader, daemon=True)
    reader_thread.start()
    writer_thread = None
    try:
        assert paused.wait(5), "the report reader never entered its iteration"
        writer_thread = threading.Thread(target=churn, daemon=True)
        writer_thread.start()
        # Give the writer time to mutate the dict while the reader is paused.
        time.sleep(0.2)
    finally:
        release.set()
        reader_thread.join(5)
    writer_thread.join(5)

    assert written.is_set(), "the account creation never finished"
    assert errors == [], errors
    assert "Churn Account" in gl.accounts


# --------------------------------------------------------------------------
# write contention: SQLITE_BUSY must be retried, never reported as a failed post
# --------------------------------------------------------------------------
def test_a_busy_database_write_is_retried_before_the_post_fails():
    import ledger as ledger_module

    calls = {"count": 0}

    def operation():
        calls["count"] += 1
        if calls["count"] < 3:
            raise sqlcipher_dbapi.OperationalError("database is locked")
        return "committed"

    assert ledger_module._run_with_busy_retry(operation) == "committed"
    assert calls["count"] == 3, "the busy write was not retried"


def test_a_non_busy_database_error_is_raised_immediately():
    import ledger as ledger_module

    calls = {"count": 0}

    def operation():
        calls["count"] += 1
        raise sqlcipher_dbapi.OperationalError(
            "no such table: sql_transactions")

    with pytest.raises(sqlcipher_dbapi.OperationalError):
        ledger_module._run_with_busy_retry(operation)
    assert calls["count"] == 1, "a non-busy error must not be retried"


def test_a_persisted_post_survives_a_transient_busy_connection(tmp_path,
                                                               monkeypatch):
    """One busy attempt inside _persist_transaction must not lose the post."""
    import ledger as ledger_module

    gl = _ledger(tmp_path)
    attempts = {"count": 0}
    original_write = ledger_module._begin_write

    def busy_once(cur):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise sqlcipher_dbapi.OperationalError("database is locked")
        return original_write(cur)

    monkeypatch.setattr(ledger_module, "_begin_write", busy_once)
    ok, message = _post(gl, "busy survivor")

    assert ok, message
    assert attempts["count"] >= 2, "the busy attempt was not retried"
    assert len(gl.get_transactions()) == 1


# --------------------------------------------------------------------------
# Qt-slot failure containment
# --------------------------------------------------------------------------
def test_a_failing_unlock_slot_re_covers_the_lock_screen(monkeypatch):
    """An exception in the unlock slot must not unwind (PyQt would abort)."""
    from types import SimpleNamespace

    shown = []
    labels = SimpleNamespace(text="")
    labels.setText = lambda text: setattr(labels, "text", text)
    fake = SimpleNamespace(
        _is_locked=False,
        _set_ledger_locked=lambda locked: None,
        _show_lock_screen=lambda: shown.append(True),
        _lock_screen=SimpleNamespace(status_label=labels),
    )

    def explode(_shell, _passphrase, _used_recovery):
        raise ValueError("the envelope could not be opened")

    monkeypatch.setattr(ui_main, "_perform_unlock", explode)
    ui_main.BudgetApp._on_lock_screen_unlocked(fake, "passphrase", False)

    assert fake._is_locked is True, "the books must stay closed after a failed unlock"
    assert shown == [True], "the lock screen was not re-covered"
    assert "could not be opened" in labels.text
    assert "still closed" in labels.text


def test_a_failing_passphrase_check_does_not_unwind_the_lock_screen():
    """A raising verifier is contained by the lock screen's submit slot."""
    from lock_screen import LockScreen

    def explode(_passphrase):
        raise RuntimeError("key derivation exploded")

    screen = LockScreen(verify=explode)
    try:
        screen.passphrase_edit.setText("some passphrase")
        screen.submit()            # must not raise
        assert "key derivation exploded" in screen.status_label.text()
        assert screen.passphrase_edit.isEnabled(), \
            "the user must be able to retry after a contained failure"
    finally:
        screen.deleteLater()


# --------------------------------------------------------------------------
# c2: close mid-import
# --------------------------------------------------------------------------
class _FakeWorker:
    """Enough of an import QThread for the manager's shutdown/refusal path."""

    def __init__(self, running=True):
        self.running = running
        self.cancelled = False
        self.waited_ms = None

    def isRunning(self):
        return self.running

    def request_cancel(self):
        self.cancelled = True

    def wait(self, timeout_ms):
        self.waited_ms = timeout_ms
        self.running = False
        return True


def test_a_second_import_is_refused_while_one_is_running(tmp_path, monkeypatch):
    gl = _ledger(tmp_path)
    manager = import_manager.ImportManager(gl, None)
    busy = _FakeWorker(running=True)
    manager.import_thread = busy

    created = []

    class _NoNewThread:
        def __init__(self, *args, **kwargs):
            created.append(args)
            raise AssertionError("a second import thread was created")

    shown = []

    def no_dialog(*args, **kwargs):
        raise AssertionError("a file dialog must not open while an import runs")

    # The application path is the two PDF workers; neither may be created.
    monkeypatch.setattr(import_manager, "PdfWorksheetThread", _NoNewThread)
    monkeypatch.setattr(import_manager, "PdfPostThread", _NoNewThread)
    monkeypatch.setattr(import_manager.QFileDialog, "getOpenFileNames",
                        staticmethod(no_dialog))
    monkeypatch.setattr(import_manager.QMessageBox, "information",
                        staticmethod(lambda *a, **k: shown.append(a)))

    manager.start_pdf_import(None, "auto")

    assert manager.import_thread is busy, \
        "the running import was replaced by a second one"
    assert created == []
    assert shown, "the user was not told why the second import was refused"


def test_shutdown_cancels_then_waits_for_the_worker(tmp_path):
    gl = _ledger(tmp_path)
    manager = import_manager.ImportManager(gl, None)
    worker = _FakeWorker(running=True)
    manager.import_thread = worker

    stopped = manager.shutdown(timeout_ms=1234)

    assert stopped is True
    assert worker.cancelled, "the worker was never asked to cancel"
    assert worker.waited_ms == 1234, "the shutdown did not wait (bounded)"
    assert manager.import_thread is None


# --------------------------------------------------------------------------
# c2 (PDF worksheet session): dialog-open state and shutdown during review
# --------------------------------------------------------------------------
class _FakeReviewDialog:
    """The worksheet dialog as shutdown() sees it: only reject() is called."""

    def __init__(self):
        self.rejected = 0

    def reject(self):
        self.rejected += 1


def _review_session(dialog):
    return {
        "phase": "review",
        "thread": None,
        "data": None,
        "post": None,
        "dialog": dialog,
        "files": [],
        "started_at": None,
        "merged": 0,
        "merge_errors": [],
    }


def test_a_second_import_is_refused_while_the_worksheet_is_open(tmp_path,
                                                                monkeypatch):
    """The session covers the time the modal dialog is open: a second import
    click while review is showing is refused and creates no parse worker."""
    gl = _ledger(tmp_path)
    manager = import_manager.ImportManager(gl, None)
    dialog = _FakeReviewDialog()
    manager._pdf_session = _review_session(dialog)

    created = []

    class _NoNewThread:
        def __init__(self, *args, **kwargs):
            created.append(args)
            raise AssertionError("a second import thread was created")

    def no_dialog(*args, **kwargs):
        raise AssertionError("a file dialog must not open while review is open")

    shown = []
    monkeypatch.setattr(import_manager, "PdfWorksheetThread", _NoNewThread)
    monkeypatch.setattr(import_manager, "PdfPostThread", _NoNewThread)
    monkeypatch.setattr(import_manager.QFileDialog, "getOpenFileNames",
                        staticmethod(no_dialog))
    monkeypatch.setattr(import_manager.QMessageBox, "information",
                        staticmethod(lambda *a, **k: shown.append(a)))

    assert manager.is_import_running() is True, \
        "an open worksheet session must count as a running import"

    manager.start_pdf_import(None, "auto")

    assert created == []
    assert shown, "the user was not told why the second import was refused"
    assert manager._pdf_session is not None
    assert manager._pdf_session["dialog"] is dialog


def test_shutdown_while_the_worksheet_is_open_rejects_the_dialog(tmp_path):
    """shutdown() in review rejects the open dialog; the rejected path is the
    one that logs cancelled_at_dialog and finishes the session."""
    gl = _ledger(tmp_path)
    manager = import_manager.ImportManager(gl, None)
    dialog = _FakeReviewDialog()
    manager._pdf_session = _review_session(dialog)

    stopped = manager.shutdown(timeout_ms=1234)

    assert stopped is True
    assert dialog.rejected == 1, "the open worksheet dialog was not rejected"
    # The session stays until the dialog's exec() returns Rejected; the normal
    # rejected path (_on_pdf_dialog_closed) then logs and clears it.
    assert manager._pdf_session is not None
    manager._on_pdf_dialog_closed(None)
    assert manager._pdf_session is None
    assert manager.is_import_running() is False
    assert manager.shutdown(timeout_ms=1234) is True


class _CloseShell(ui_main.BudgetApp):
    """BudgetApp.closeEvent with every side effect replaced by a recorder.

    Only the ordering matters here: the import must be stopped and the
    ledger checkpointed before the ledger is closed.
    """

    def __init__(self, order):
        QMainWindow.__init__(self)
        self.order = order
        self.tab_sync = type("_Sync", (), {
            "stop_sync": lambda self: order.append("sync")})()
        self.test_manager = type("_Tests", (), {
            "cleanup": lambda self: order.append("tests")})()
        self._tour_parts = None
        self._run_silent_auto_backup = lambda trigger: order.append("backup")
        self.import_manager = type("_Imports", (), {
            "shutdown": lambda self, timeout_ms=5000: (
                order.append("import"), True)[1]})()
        self.gl = type("_Ledger", (), {
            "close": lambda self: order.append("gl")})()


def test_close_event_stops_the_import_before_closing_the_ledger(monkeypatch):
    order = []
    monkeypatch.setattr(ui_main, "_save_window_geometry",
                        lambda width, height: order.append("geometry"))
    shell = _CloseShell(order)
    try:
        ui_main.BudgetApp.closeEvent(shell, QCloseEvent())
    finally:
        shell.deleteLater()
    assert "import" in order, "closeEvent never stopped the import thread"
    assert order.index("import") < order.index("gl"), (
        "the ledger was closed before the import thread was stopped: "
        f"{order}")


def test_a_real_import_thread_stops_and_the_ledger_checkpoints(tmp_path,
                                                               monkeypatch):
    """A real PDF import thread is cancelled mid-run, then the DB reopens clean."""
    gl = _ledger(tmp_path)
    pdf_path = tmp_path / "statement.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 cancelled-import test")

    parsed = [{
        "date": "2026-01-05",
        "description": f"row {n}",
        "amount": Decimal("1.00"),
        "lines": [("Groceries", "1.00", "0.00"),
                  ("Checking Account", "0.00", "1.00")],
        "contra_account": "Checking Account",
    } for n in range(30)]
    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: ([dict(tx) for tx in parsed],
                                        {"skipped_lines": [],
                                         "balance_mismatches": [],
                                         "unverified_count": 0}))
    monkeypatch.setattr(pdf_import, "record_merchant_learning_for_last_transaction",
                        lambda *args, **kwargs: None)

    posted = []
    original_record = gl.record_transaction

    def slow_record(*args, **kwargs):
        time.sleep(0.02)
        outcome = original_record(*args, **kwargs)
        posted.append(outcome)
        return outcome

    gl.record_transaction = slow_record

    thread = pdf_import.PDFImportThread([str(pdf_path)], gl)
    thread.start()
    deadline = time.time() + 10
    while not posted and time.time() < deadline:
        time.sleep(0.01)
    assert posted, "the import thread never posted a transaction"

    manager = import_manager.ImportManager(gl, None)
    manager.import_thread = thread
    assert manager.shutdown(timeout_ms=10000) is True, \
        "shutdown did not stop the import thread"
    assert not thread.isRunning()
    assert manager.import_thread is None
    assert thread._cancelled is True

    gl.checkpoint()
    gl.close()
    reopened = GeneralLedger(str(tmp_path / "a.db"), DEK)
    ok, message = reopened.verify_audit_chain_integrity()
    assert ok, message
    transactions = reopened.get_transactions()
    assert 1 <= len(transactions) < 30, (
        f"the cancelled import kept going: {len(transactions)} rows")
    assert sum(len(acc.entries) for acc in reopened.accounts.values()) == \
        sum(len(tx.lines) for tx in transactions)


# --------------------------------------------------------------------------
# c3: read-only open path for the deep audit
# --------------------------------------------------------------------------
def test_read_only_open_skips_schema_creation_and_migrations(tmp_path,
                                                             monkeypatch):
    gl = _ledger(tmp_path)
    ok, message = _post(gl, "coffee")
    assert ok, message

    def _must_not_migrate(_self):
        raise AssertionError(
            "a read-only open ran _init_db (schema creation/migrations)")

    monkeypatch.setattr(GeneralLedger, "_init_db", _must_not_migrate)

    reader = GeneralLedger(gl.db_path, DEK, read_only=True)
    is_valid, verify_message = reader.verify_audit_chain_integrity()
    assert is_valid, verify_message


def test_read_only_open_refuses_a_missing_database(tmp_path):
    missing = str(tmp_path / "does-not-exist.db")
    with pytest.raises(FileNotFoundError):
        GeneralLedger(missing, DEK, read_only=True)
    assert not os.path.exists(missing), \
        "the read-only open created the database file it was told to open"


def test_a_read_only_connection_refuses_writes(tmp_path):
    gl = _ledger(tmp_path)
    reader = GeneralLedger(gl.db_path, DEK, read_only=True)
    conn, cur = reader._connect()
    try:
        with pytest.raises(Exception):
            cur.execute("CREATE TABLE p1_7_should_not_exist (id INTEGER)")
    finally:
        conn.close()
