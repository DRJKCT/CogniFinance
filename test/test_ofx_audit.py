"""Optional OFX audit: only pre-fix liability inflows are reported."""
from decimal import Decimal as D

import ofx_audit
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    ok, msg = gl.create_account("Uncategorized Transfer", "Asset")
    assert ok, msg
    return gl


def test_flags_pre_fix_payment_but_not_corrected_payment_or_purchase(tmp_path):
    gl = _fresh(tmp_path / "audit.db")
    ok, msg = gl.record_transaction(
        "2026-01-05", "card payment (old)",
        [("Uncategorized Transfer", "100", "0"), ("Credit Card", "0", "100")],
        imported_id="OLD1")
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-06", "card payment (new)",
        [("Credit Card", "50", "0"), ("Uncategorized Transfer", "0", "50")],
        imported_id="NEW1")
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-07", "purchase",
        [("Groceries", "20", "0"), ("Credit Card", "0", "20")],
        imported_id="BUY1")
    assert ok, msg

    suspects = ofx_audit.find_suspect_liability_inflows(gl)

    assert [row["description"] for row in suspects] == ["card payment (old)"]
    assert suspects[0]["amount"] == D("100")
