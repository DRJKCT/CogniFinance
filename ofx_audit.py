"""Read-only audit of suspect OFX liability inflows.

Before the direction fix, a positive amount on a credit-card statement (a
payment or refund) was posted exactly like a purchase: debit the category
and credit the card. That is structurally identical to a purchase, except
the offset account was `Uncategorized Transfer`. This scanner reports those
rows for a human to approve; it never posts a correction.
"""
from typing import Dict, List

TRANSFER_ACCOUNT = "Uncategorized Transfer"


def find_suspect_liability_inflows(ledger) -> List[Dict[str, object]]:
    """Rows where a liability was credited against the transfer clearing account."""
    suspects: List[Dict[str, object]] = []
    for tx in ledger.transactions:
        if getattr(tx, "is_voided", False) or not getattr(tx, "imported_id", None):
            continue
        for line in tx.lines:
            acc = ledger.accounts.get(line.account_name)
            if acc is None or acc.account_type != "Liability" or line.cr <= 0:
                continue
            offset = next(
                (other for other in tx.lines
                 if other is not line and other.account_name == TRANSFER_ACCOUNT and other.dr > 0),
                None)
            if offset is None:
                continue
            suspects.append({
                "tx_id": tx.id,
                "date": tx.date,
                "description": tx.description,
                "account": line.account_name,
                "amount": line.cr,
                "offset_account": offset.account_name,
            })
    return suspects
