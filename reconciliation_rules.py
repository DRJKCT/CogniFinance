"""One owner for the reconciliation sign convention and its tolerance.

A bank/card statement is read in *bank sign*: on a liability (credit card,
line of credit) a negative ending balance means money is owed. The ledger
stores a liability credit-normal (positive when owed), so any comparison
between a statement balance and a ledger balance has to reverse the statement
figure for a liability. The reconcile tab, ``GeneralLedger.reconciliation_report``
and the reconciliation PDF all normalise through
:func:`statement_balance_in_ledger_sign`, so they can never disagree.

Tolerance is the smallest amount that can differ without being a real
discrepancy: one minor unit of the account's own currency (0.01, 1, 0.001, ...),
except that the ledger's base-currency amounts are always held to two decimals,
so a base-currency account tolerates one cent. The tab's live difference, the
ledger report, the PDF status and the OFX import balance warning all ask
:func:`reconciliation_tolerance`.

Pure helpers: no Qt, no SQL.
"""
from decimal import Decimal
from typing import Optional

from currency import CENT, minor_unit, normalize_currency


def statement_balance_in_ledger_sign(account, statement_balance) -> Decimal:
    """Convert an entered/imported statement balance to the ledger's sign.

    Liability accounts are credit-normal, so a bank-sign statement figure
    (negative when owed) is reversed. Every other account type keeps its sign.
    """
    amount = Decimal(str(statement_balance))
    if account is not None and getattr(account, "account_type", None) == "Liability":
        return -amount
    return amount


def reconciliation_tolerance(account, base_currency: Optional[str] = None) -> Decimal:
    """How far a statement balance and a ledger balance may differ and agree.

    ``account`` is a ledger ``Account`` (anything exposing ``currency`` and
    ``account_type`` works). ``base_currency`` is the ledger's base currency:
    base-currency amounts are held to two decimals, so they tolerate one cent;
    a foreign account tolerates one minor unit of its own currency, which is
    what the statement itself is rounded to.
    """
    code = getattr(account, "currency", None)
    if not code:
        return CENT
    if base_currency is not None:
        try:
            if normalize_currency(code) == normalize_currency(base_currency):
                return CENT
        except ValueError:
            return CENT
    return minor_unit(code)
