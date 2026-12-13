"""
test_reconciliation_matcher.py -- the matcher's tiers and the pool it matches
against.

These tests exist because the matcher had none. The transfer bypass is not tested:
it is unreachable by construction (a RED match with an exact amount must have a
date gap the bypass itself excludes), and this plan deletes it.
"""
from datetime import date
from decimal import Decimal

import reconciliation_matcher as m
from ledger import Transaction, TransactionLine

D = Decimal


def candidate(day, description, amount, ident="1"):
    return m.MatchCandidate(
        id=ident, date=date(2026, 1, day), amount=D(str(amount)),
        description=description,
    )


class FakeLedger:
    def __init__(self, transactions):
        self.transactions = transactions


def ledger_tx(ident, day, description, amount, *, voided=False, reverses=None,
              reconciled=False):
    half = D(str(amount))
    return Transaction(
        id=ident,
        date=f"2026-01-{day:02d}",
        description=description,
        lines=[
            TransactionLine("Chequing", half, D("0.00")),
            TransactionLine("Groceries", D("0.00"), half),
        ],
        reconciled=reconciled,
        is_voided=voided,
        reverses_tx_id=reverses,
    )


def parsed(day, description, amount):
    return {"date": f"2026-01-{day:02d}", "description": description,
            "amount": amount, "contra_account": "Groceries"}


# ---------------------------------------------------------------- tiers ---

def test_green_needs_a_tight_date_and_a_matching_merchant():
    scored = m.classify_match(candidate(5, "coffee shop", 5), candidate(5, "coffee shop", 5))
    assert scored.tier is m.MatchTier.GREEN


def test_an_exact_amount_a_few_days_apart_is_yellow_even_with_unrelated_descriptions():
    scored = m.classify_match(candidate(4, "payment thank you", 100),
                              candidate(7, "online banking transfer", 100))
    assert scored.tier is m.MatchTier.YELLOW


def test_a_gap_over_the_yellow_window_is_red_without_a_merchant_match():
    scored = m.classify_match(candidate(1, "payment thank you", 100),
                              candidate(12, "online banking transfer", 100))
    assert scored.tier is m.MatchTier.RED


def test_a_gap_over_fourteen_days_is_red_even_with_the_same_merchant():
    scored = m.classify_match(candidate(1, "coffee shop", 5), candidate(16, "coffee shop", 5))
    assert scored.tier is m.MatchTier.RED


def test_a_different_amount_is_red():
    scored = m.classify_match(candidate(5, "coffee shop", 5), candidate(5, "coffee shop", 6))
    assert scored.tier is m.MatchTier.RED


# ------------------------------------------------------------ suggestions ---

def test_an_equal_amount_pair_a_few_days_apart_is_suggested_as_yellow():
    ledger = FakeLedger([ledger_tx(42, 7, "ONLINE BANKING TRANSFER", 100)])

    unique, suggestions = m.extract_suggested_matches([parsed(4, "PAYMENT THANK YOU", 100)], ledger)

    assert suggestions and suggestions[0]["tier"] == "yellow"
    assert suggestions[0]["pending_id"] == 42


def test_a_ledger_transaction_with_no_id_is_skipped_rather_than_invented():
    unsaved = ledger_tx(None, 7, "ONLINE BANKING TRANSFER", 100)
    ledger = FakeLedger([unsaved])

    unique, suggestions = m.extract_suggested_matches([parsed(4, "PAYMENT THANK YOU", 100)], ledger)

    assert suggestions == []
    assert unique == [parsed(4, "PAYMENT THANK YOU", 100)]


def test_a_voided_transaction_is_not_a_candidate():
    ledger = FakeLedger([ledger_tx(7, 7, "ONLINE BANKING TRANSFER", 100, voided=True)])

    _, suggestions = m.extract_suggested_matches([parsed(4, "PAYMENT THANK YOU", 100)], ledger)

    assert suggestions == []


def test_a_reversal_transaction_is_not_a_candidate():
    ledger = FakeLedger([ledger_tx(8, 7, "VOID: ONLINE BANKING TRANSFER", 100, reverses=7)])

    _, suggestions = m.extract_suggested_matches([parsed(4, "PAYMENT THANK YOU", 100)], ledger)

    assert suggestions == []


# ------------------------------------------------------------- converter ---

def test_a_split_transaction_yields_the_sum_of_its_debits():
    split = Transaction(
        id=9, date="2026-01-05", description="Split purchase",
        lines=[
            TransactionLine("Groceries", D("2.50"), D("0.00")),
            TransactionLine("Household", D("2.50"), D("0.00")),
            TransactionLine("Chequing", D("0.00"), D("5.00")),
        ],
    )

    converted = m.ledger_tx_to_candidate(split)

    assert converted is not None
    assert converted.amount == D("5.00")
