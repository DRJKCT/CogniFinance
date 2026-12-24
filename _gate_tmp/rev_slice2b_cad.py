"""Independent CAD-ledger EUR check for 2b-1 review (rev-slice2b).

Generates the synthetic corpus into a fresh OS-temp directory (TMP/TEMP unset),
extracts european_comma_bank via TemplateRowSource through prepare_worksheet
against a CAD-based and an EUR-based throwaway real GeneralLedger, and prints
the row states/reasons/currencies.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.path.insert(0, str(REPO))

from statement_corpus import generate_synthetic_corpus  # noqa: E402
from positional_extract import TemplateRowSource  # noqa: E402
from worksheet import default_selected_keys, prepare_worksheet, postable_keys  # noqa: E402
from statement_eval import make_evaluation_ledger  # noqa: E402

GUARD = (
    "This statement is in EUR, but the ledger's base currency is CAD. "
    "Posting would label the amounts with the wrong currency."
)

root = Path(tempfile.mkdtemp(prefix="rev_slice2b_cad_"))
failures: list[str] = []
try:
    corpus = generate_synthetic_corpus(root / "corpus")
    doc = next(d for d in corpus.documents if d.id == "european_comma_bank")
    pdf = root / "corpus" / "documents" / f"{doc.id}.pdf"
    print(f"corpus temp root: {root}")
    for base in ("CAD", "EUR"):
        gl, tmp = make_evaluation_ledger(base)
        try:
            data = prepare_worksheet(
                [pdf], gl, row_source=TemplateRowSource(),
                bank=doc.bank, statement_type=doc.statement_type)
        finally:
            gl.close()
            tmp.cleanup()
        rec = data.files[0]
        print(f"\n== base currency {base} ==")
        print(f"file={rec.file_name} producer={rec.producer} oracle={rec.oracle} "
              f"failure_code={rec.failure_code} rows={len(data.rows)} "
              f"declared_total={rec.declared_total}")
        for row in data.rows:
            print(f"  state={row.state!r} ccy={row.tx['statement_currency']!r} "
                  f"amount={row.tx['amount']} balance_check={row.tx['balance_check']!r} "
                  f"total_rejected={row.total_rejected} reasons={row.reasons!r}")
        print(f"  default_selected={default_selected_keys(data)} postable={postable_keys(data)}")

        if base == "CAD":
            if len(data.rows) != 4:
                failures.append(f"CAD: expected 4 rows, got {len(data.rows)}")
            for row in data.rows:
                if row.state != "Cannot post":
                    failures.append(f"CAD: row not Cannot post: {row.state}")
                if row.reasons != (GUARD,):
                    failures.append(f"CAD: unexpected reason {row.reasons!r}")
                if row.tx["statement_currency"] != "EUR":
                    failures.append("CAD: statement_currency not EUR")
                if row.tx["balance_check"] != "ok":
                    failures.append("CAD: balance_check not ok")
            if postable_keys(data) != []:
                failures.append("CAD: postable keys not empty")
        else:
            if len(data.rows) != 4:
                failures.append(f"EUR: expected 4 rows, got {len(data.rows)}")
            for row in data.rows:
                if row.state != "Ready":
                    failures.append(f"EUR: row not Ready: {row.state}")
                if row.reasons != ():
                    failures.append(f"EUR: unexpected reasons {row.reasons!r}")
                if row.tx["statement_currency"] != "EUR":
                    failures.append("EUR: statement_currency not EUR")
            if len(postable_keys(data)) != 4:
                failures.append("EUR: postable keys != 4")
    print("\nCAD_CHECK:", "PASS" if not failures else f"FAIL {failures}")
finally:
    shutil.rmtree(root, ignore_errors=True)
sys.exit(0 if not failures else 1)
