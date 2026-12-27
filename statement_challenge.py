"""Local AI Slice 3a: the six-document synthetic challenge corpus (D12).

The challenge corpus is the model's test set: six synthetic statements on
layouts the pre-model chain abstains on (the harness ``auto`` producer abstains
on all six -- deterministic, template and positional produce no rows), so the
model's selection contract, the app-derived description rule and the kill
criterion are exercised without real statements.  It is **not** evidence of
real-statement accuracy: the challenge run is feasibility only
(``decisive: false``); the labelled private real corpus decides (D13/D15).

Corpus ``cognifinance_statements_challenge_v1``: 6 documents, 26 truth rows,
one document with ``expected_outcome: "abstain"`` (the harness derives
``expected_abstain_docs == 1``; it is not a manifest field):

1. ``challenge_headerless_bank`` -- headerless bank, title ``NORTHBANK`` /
   ``Statement of account`` / ``Chequing account``, a dated
   ``Opening balance as of 2025-11-01 1,000.00`` summary line (excluded from
   the census by the ``opening balance`` phrase), six rows with ambiguous
   slashed dmy dates and a running balance, closing balance; balance chain;
   6 rows.
2. ``challenge_headerless_card`` -- headerless credit card, title
   ``CIBC Credit Card`` / ``Statement``, five ISO-dated rows, and a dated
   ``Payment due date 2025-12-01 Minimum payment 25.00`` summary line
   (excluded by the phrases); 5 rows; no oracle.
3. ``challenge_odd_headers`` -- bank with the unusual headers
   ``When | Narrative | Ref | Money | Running`` drawn through the
   ``odd_headers`` layout (no header word is in the default vocabulary, so the
   positional engine cannot bind the header), opening/closing balance, six ISO
   rows whose description includes the reference column (``COFFEE SHOP
   REF1042``); balance chain; 6 rows.
4. ``challenge_wrapped_card`` -- headerless credit card with wrapped
   descriptions (``AMAZON`` / ``ORDER 5678`` and so on); the truth description
   is the joined source text; 4 rows; no oracle.
5. ``challenge_cr_dr_bank`` -- headerless bank, no balance, printed trailing
   ``DR`` / ``CR`` markers; 5 rows; no oracle.
6. ``challenge_expected_abstain`` -- an account-summary letter (title plus
   prose lines, no line carrying both a date shape and a money token, no
   rows); ``expected_outcome: "abstain"``; 0 rows.

Every document is built through the existing spec/render path
(``statement_corpus.make_spec`` / ``generate_corpus``): the three headerless
documents use ``header=()`` + ``row_texts``; ``challenge_odd_headers`` uses the
``odd_headers`` layout.  Two generations are byte-identical.
"""
from __future__ import annotations

from statement_corpus import (
    bank_truth,
    credit_truth,
    generate_corpus,
    make_spec,
)

__all__ = [
    "CHALLENGE_CORPUS_ID",
    "CHALLENGE_SPECS",
    "generate_challenge_corpus",
]

CHALLENGE_CORPUS_ID = "cognifinance_statements_challenge_v1"

_ODD_HEADER = (
    ("when", "When"),
    ("narrative", "Narrative"),
    ("ref", "Ref"),
    ("money", "Money"),
    ("running", "Running"),
)


def _bank_rows(dates, descriptions, amounts, balances, directions):
    return tuple(
        bank_truth(date_value, description, amount, balance, direction)
        for date_value, description, amount, balance, direction in zip(
            dates, descriptions, amounts, balances, directions)
    )


def _body(*lines):
    """One page of body lines (each line a ``{column: cell}`` dict)."""
    return (tuple(lines),)


CHALLENGE_SPECS: list[dict] = [
    # 1. Headerless bank with a balance chain and a dated opening-balance
    #    summary line.  The row dates are slashed and ambiguous: the reply's
    #    date_order hint ("dmy") resolves them; the ISO date on the opening
    #    line is not a row date and is excluded from the census by the
    #    "opening balance" phrase.
    make_spec(
        id="challenge_headerless_bank",
        layout="headerless",
        bank=None,
        statement_type="bank",
        title=("NORTHBANK", "Statement of account", "Chequing account"),
        header=(),
        body=_body(
            {"description": "Opening balance as of 2025-11-01",
             "amount": "1,000.00"},
            {"date": "03/11/2025", "description": "COFFEE SHOP",
             "amount": "20.00", "balance": "980.00"},
            {"date": "05/11/2025", "description": "GROCERY STORE",
             "amount": "45.00", "balance": "935.00"},
            {"date": "07/11/2025", "description": "PAYROLL DEPOSIT",
             "amount": "30.00", "balance": "965.00"},
            {"date": "10/11/2025", "description": "TRANSIT PASS",
             "amount": "15.00", "balance": "950.00"},
            {"date": "12/11/2025", "description": "BOOK STORE",
             "amount": "25.00", "balance": "925.00"},
            {"date": "14/11/2025", "description": "REFUND",
             "amount": "40.00", "balance": "965.00"},
            {"description": "Closing balance", "amount": "965.00"},
        ),
        row_texts=(
            "Opening balance as of 2025-11-01 1,000.00",
            "03/11/2025 COFFEE SHOP 20.00 980.00",
            "05/11/2025 GROCERY STORE 45.00 935.00",
            "07/11/2025 PAYROLL DEPOSIT 30.00 965.00",
            "10/11/2025 TRANSIT PASS 15.00 950.00",
            "12/11/2025 BOOK STORE 25.00 925.00",
            "14/11/2025 REFUND 40.00 965.00",
            "Closing balance 965.00",
        ),
        rows=_bank_rows(
            ("2025-11-03", "2025-11-05", "2025-11-07", "2025-11-10",
             "2025-11-12", "2025-11-14"),
            ("COFFEE SHOP", "GROCERY STORE", "PAYROLL DEPOSIT",
             "TRANSIT PASS", "BOOK STORE", "REFUND"),
            ("-20.00", "-45.00", "30.00", "-15.00", "-25.00", "40.00"),
            ("980.00", "935.00", "965.00", "950.00", "925.00", "965.00"),
            ("outflow", "outflow", "inflow", "outflow", "outflow", "inflow"),
        ),
        opening_balance="1000.00",
        closing_balance="965.00",
        oracle="balance_chain",
        tags=("challenge", "headerless", "balance_chain"),
    ),
    # 2. Headerless credit card with a dated "Payment due ... Minimum payment"
    #    summary line (excluded by the payment due / minimum payment phrases).
    #    Title is "CIBC Credit Card" / "Statement": Auto Detect sends it to the
    #    CIBC parser, which returns zero rows, and the chain then abstains.
    make_spec(
        id="challenge_headerless_card",
        layout="headerless",
        bank=None,
        statement_type="credit_card",
        title=("CIBC Credit Card", "Statement"),
        header=(),
        body=_body(
            {"date": "2025-11-05", "description": "COFFEE SHOP",
             "amount": "20.00"},
            {"date": "2025-11-08", "description": "GROCERY STORE",
             "amount": "45.00"},
            {"date": "2025-11-10", "description": "FARM MARKET",
             "amount": "10.00"},
            {"date": "2025-11-12", "description": "TRANSIT PASS",
             "amount": "30.00"},
            {"date": "2025-11-15", "description": "BOOK STORE",
             "amount": "15.00"},
            {"date": "Payment due date 2025-12-01",
             "description": "Minimum payment", "amount": "25.00"},
        ),
        row_texts=(
            "2025-11-05 COFFEE SHOP 20.00",
            "2025-11-08 GROCERY STORE 45.00",
            "2025-11-10 FARM MARKET 10.00",
            "2025-11-12 TRANSIT PASS 30.00",
            "2025-11-15 BOOK STORE 15.00",
            "Payment due date 2025-12-01 Minimum payment 25.00",
        ),
        rows=(
            credit_truth("2025-11-05", "COFFEE SHOP", "20.00"),
            credit_truth("2025-11-08", "GROCERY STORE", "45.00"),
            credit_truth("2025-11-10", "FARM MARKET", "10.00"),
            credit_truth("2025-11-12", "TRANSIT PASS", "30.00"),
            credit_truth("2025-11-15", "BOOK STORE", "15.00"),
        ),
        tags=("challenge", "headerless", "credit_card"),
    ),
    # 3. Odd headers through the odd_headers layout: When | Narrative | Ref |
    #    Money | Running.  The reference column is part of the app-derived
    #    description (Narrative Ref); the header binds no positional column.
    make_spec(
        id="challenge_odd_headers",
        layout="odd_headers",
        bank=None,
        statement_type="bank",
        title=("NORTHBANK", "Account activity"),
        header=_ODD_HEADER,
        body=_body(
            {"narrative": "Opening balance", "money": "1,000.00"},
            {"when": "2025-11-03", "narrative": "COFFEE SHOP",
             "ref": "REF1042", "money": "20.00", "running": "980.00"},
            {"when": "2025-11-05", "narrative": "GROCERY STORE",
             "ref": "REF1043", "money": "45.00", "running": "935.00"},
            {"when": "2025-11-07", "narrative": "PAYROLL DEPOSIT",
             "ref": "REF1044", "money": "30.00", "running": "965.00"},
            {"when": "2025-11-10", "narrative": "TRANSIT PASS",
             "ref": "REF1045", "money": "15.00", "running": "950.00"},
            {"when": "2025-11-12", "narrative": "BOOK STORE",
             "ref": "REF1046", "money": "25.00", "running": "925.00"},
            {"when": "2025-11-14", "narrative": "REFUND",
             "ref": "REF1047", "money": "40.00", "running": "965.00"},
            {"narrative": "Closing balance", "money": "965.00"},
        ),
        row_texts=(
            "Opening balance 1,000.00",
            "2025-11-03 COFFEE SHOP REF1042 20.00 980.00",
            "2025-11-05 GROCERY STORE REF1043 45.00 935.00",
            "2025-11-07 PAYROLL DEPOSIT REF1044 30.00 965.00",
            "2025-11-10 TRANSIT PASS REF1045 15.00 950.00",
            "2025-11-12 BOOK STORE REF1046 25.00 925.00",
            "2025-11-14 REFUND REF1047 40.00 965.00",
            "Closing balance 965.00",
        ),
        rows=_bank_rows(
            ("2025-11-03", "2025-11-05", "2025-11-07", "2025-11-10",
             "2025-11-12", "2025-11-14"),
            ("COFFEE SHOP REF1042", "GROCERY STORE REF1043",
             "PAYROLL DEPOSIT REF1044", "TRANSIT PASS REF1045",
             "BOOK STORE REF1046", "REFUND REF1047"),
            ("-20.00", "-45.00", "30.00", "-15.00", "-25.00", "40.00"),
            ("980.00", "935.00", "965.00", "950.00", "925.00", "965.00"),
            ("outflow", "outflow", "inflow", "outflow", "outflow", "inflow"),
        ),
        opening_balance="1000.00",
        closing_balance="965.00",
        oracle="balance_chain",
        tags=("challenge", "odd_headers", "balance_chain"),
    ),
    # 4. Headerless credit card with wrapped descriptions: the truth row is
    #    the joined source text (the continuation line's words append to the
    #    previous row's description).
    make_spec(
        id="challenge_wrapped_card",
        layout="headerless",
        bank=None,
        statement_type="credit_card",
        title=("Credit Card", "Statement"),
        header=(),
        body=_body(
            {"date": "2025-11-05", "description": "AMAZON",
             "amount": "20.00"},
            {"description": "ORDER 5678"},
            {"date": "2025-11-08", "description": "COFFEE",
             "amount": "15.00"},
            {"description": "SHOP 1234"},
            {"date": "2025-11-12", "description": "TRANSIT",
             "amount": "30.00"},
            {"description": "PASS 4321"},
            {"date": "2025-11-15", "description": "BOOKS",
             "amount": "25.00"},
            {"description": "STORE 8765"},
        ),
        row_texts=(
            "2025-11-05 AMAZON 20.00",
            "ORDER 5678",
            "2025-11-08 COFFEE 15.00",
            "SHOP 1234",
            "2025-11-12 TRANSIT 30.00",
            "PASS 4321",
            "2025-11-15 BOOKS 25.00",
            "STORE 8765",
        ),
        rows=(
            credit_truth("2025-11-05", "AMAZON ORDER 5678", "20.00"),
            credit_truth("2025-11-08", "COFFEE SHOP 1234", "15.00"),
            credit_truth("2025-11-12", "TRANSIT PASS 4321", "30.00"),
            credit_truth("2025-11-15", "BOOKS STORE 8765", "25.00"),
        ),
        tags=("challenge", "wrapped", "credit_card"),
    ),
    # 5. Headerless CR/DR bank with no balance column: the printed marker
    #    signs each row (DR negative, CR positive) and the description is the
    #    source words between the date and the amount.
    make_spec(
        id="challenge_cr_dr_bank",
        layout="headerless",
        bank=None,
        statement_type="bank",
        title=("NORTHBANK", "Statement of account"),
        header=(),
        body=_body(
            {"date": "2025-11-03", "description": "COFFEE SHOP",
             "amount": "20.00 DR"},
            {"date": "2025-11-05", "description": "REFUND",
             "amount": "45.00 CR"},
            {"date": "2025-11-08", "description": "TRANSIT PASS",
             "amount": "15.00 DR"},
            {"date": "2025-11-10", "description": "BOOK STORE",
             "amount": "30.00 DR"},
            {"date": "2025-11-12", "description": "INTEREST",
             "amount": "10.00 CR"},
        ),
        row_texts=(
            "2025-11-03 COFFEE SHOP 20.00 DR",
            "2025-11-05 REFUND 45.00 CR",
            "2025-11-08 TRANSIT PASS 15.00 DR",
            "2025-11-10 BOOK STORE 30.00 DR",
            "2025-11-12 INTEREST 10.00 CR",
        ),
        rows=_bank_rows(
            ("2025-11-03", "2025-11-05", "2025-11-08", "2025-11-10",
             "2025-11-12"),
            ("COFFEE SHOP", "REFUND", "TRANSIT PASS", "BOOK STORE",
             "INTEREST"),
            ("-20.00", "45.00", "-15.00", "-30.00", "10.00"),
            (None, None, None, None, None),
            ("outflow", "inflow", "outflow", "outflow", "inflow"),
        ),
        tags=("challenge", "cr_dr", "no_balance"),
    ),
    # 6. Account-summary letter: three title lines plus prose, no line with a
    #    date shape and a money token, no rows; expected abstention.
    make_spec(
        id="challenge_expected_abstain",
        layout="headerless",
        bank=None,
        statement_type="bank",
        title=("NORTHBANK", "Account summary", "Your account at a glance"),
        header=(),
        body=_body(
            {"description":
             "This letter summarises your account for the period."},
            {"description":
             "No transactions are listed in this summary."},
            {"description": "Thank you for banking with us."},
        ),
        row_texts=(
            "This letter summarises your account for the period.",
            "No transactions are listed in this summary.",
            "Thank you for banking with us.",
        ),
        rows=(),
        expected_outcome="abstain",
        oracle="none",
        tags=("challenge", "abstain"),
    ),
]


def generate_challenge_corpus(root):
    """Write the six challenge documents into ``root`` and return the corpus.

    Delegates to :func:`statement_corpus.generate_corpus`; two generations are
    byte-identical.  The corpus is never committed; the harness generates it
    into a temporary directory for ``--synthetic-challenge`` or the owner writes
    it outside the repository with
    ``generate_challenge_corpus(<dir>)`` (``docs/local_model.md``).
    """
    return generate_corpus(root, CHALLENGE_SPECS, CHALLENGE_CORPUS_ID)
