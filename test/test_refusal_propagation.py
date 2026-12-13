"""
test_refusal_propagation.py -- the sync path returns the ledger's real answer.

A refused account creation must be reported as a refusal and must not clear the
pending unknown-account entry (which would drop the phone's held transaction).
"""
import threading

from desktop_sync_server import SyncContext


class RefusingLedger:
    def __init__(self):
        self.accounts = {}
        self.calls = []

    def create_account(self, name, account_type):
        self.calls.append((name, account_type))
        return False, "Account 'Visa' already exists."


def test_sync_create_account_returns_the_ledger_refusal():
    ctx = SyncContext.__new__(SyncContext)
    ctx.gl = RefusingLedger()
    ctx._state_lock = threading.Lock()
    ctx.unknown_accounts = {"Visa"}

    ok, message = ctx.create_account("Visa", "Liability")

    assert ok is False
    assert message == "Account 'Visa' already exists."
    assert "Visa" in ctx.unknown_accounts
