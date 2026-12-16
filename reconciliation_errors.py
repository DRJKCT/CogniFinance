"""Pure reconciliation error matching, shared by the tab and its tests.

The delta is a signed currency amount; every pattern test is done in integer
cents so cent-level transpositions and half-dollar reversals are not missed.
"""
import itertools
from decimal import Decimal
from typing import Any, List, Tuple


def account_amount(ledger, tx, account: str) -> Decimal:
    """Signed contribution of one transaction to an account, normal-balance aware.

    Returned in the ACCOUNT'S OWN currency (the native amount on each line),
    the same currency as ``cleared_balance_as_of()`` and the statement
    balance the user reconciles against -- so cleared + uncleared adds up on
    a foreign-currency account. For a base-currency account native == base,
    so this is unchanged there.
    """
    acc = ledger.accounts.get(account)
    is_dr_normal = acc is not None and acc.NORMAL_BALANCES[acc.account_type] == "DR"
    total = Decimal("0.00")
    found = False
    for line in tx.lines:
        if line.account_name == account:
            total += (line.native_dr - line.native_cr) if is_dr_normal else (line.native_cr - line.native_dr)
            found = True
    return total if found else Decimal("0.00")


def _cents(delta: Decimal) -> int:
    return int((delta * 100).to_integral_value())


def matches_error_pattern(delta: Decimal) -> bool:
    """True when the delta has a transposition or sign-reversal shape, in cents."""
    cents = _cents(delta)
    return cents % 9 == 0 or cents % 2 == 0


def find_error_candidates(ledger, account: str, delta: Decimal, as_of_date: str) -> Tuple[List[Tuple[Any, Decimal]], List[Any]]:
    """Return (transpositions, sign_reversals) among reconciled account rows.

    transpositions: [(tx, corrected_amount)]; sign_reversals: [tx].
    """
    transpositions: List[Tuple[Any, Decimal]] = []
    reversals: List[Any] = []
    if delta == 0:
        return transpositions, reversals

    reconciled = [
        tx for tx in ledger.transactions
        if tx.reconciled and tx.date <= as_of_date
        and any(line.account_name == account for line in tx.lines)
    ]

    cents = _cents(delta)
    if cents % 9 == 0:
        for tx in reconciled:
            contribution = account_amount(ledger, tx, account)
            amt = abs(contribution)
            if amt == 0:
                continue
            sign, digits, exponent = amt.as_tuple()
            digits = list(digits)
            for i, j in itertools.combinations(range(len(digits)), 2):
                if digits[i] == digits[j]:
                    continue
                swapped = digits[:]
                swapped[i], swapped[j] = swapped[j], swapped[i]
                new_amt = Decimal((sign, tuple(swapped), exponent))
                direction = Decimal(1) if contribution > 0 else Decimal(-1)
                if (new_amt - amt) * direction == delta:
                    transpositions.append((tx, new_amt))

    if cents % 2 == 0:
        target = abs(delta) / 2
        for tx in reconciled:
            if abs(account_amount(ledger, tx, account)) == target:
                reversals.append(tx)

    return transpositions, reversals
