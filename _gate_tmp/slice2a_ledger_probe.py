import os
import sys
import tempfile
import time

sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")

from ledger import GeneralLedger
import worksheet
from import_rules import normalize_statement_date

tmp = tempfile.TemporaryDirectory(prefix="cf_eval_probe_")
t0 = time.perf_counter()
gl = GeneralLedger(os.path.join(tmp.name, "eval.db"), "00" * 32)
ok, msg = gl.set_base_currency("CAD")
print("base currency", ok, msg, "in", round((time.perf_counter() - t0) * 1000, 1), "ms")
print("accounts:", sorted(gl.accounts)[:10])
print("base_currency:", gl.base_currency)


class Src:
    def parse(self, path, ledger, bank=None, statement_type="auto"):
        return [
            {
                "date": "2025-11-05",
                "description": "COFFEE SHOP",
                "amount": -20.0,
                "lines": [("Uncategorized Expense", 20.0, 0.0), ("Checking Account", 0.0, 20.0)],
                "contra_account": "Checking Account",
                "direction": "outflow",
                "statement_currency": "CAD",
            }
        ], {"skipped_lines": [], "balance_mismatches": [], "oracle": "none", "rows_on_document": 1}


pdf = os.path.join(tmp.name, "dummy.pdf")
with open(pdf, "wb") as fh:
    fh.write(b"%PDF-1.4 dummy")

t0 = time.perf_counter()
data = worksheet.prepare_worksheet([pdf], gl, row_source=Src(), bank=None, statement_type="bank")
print("prepare ms", round((time.perf_counter() - t0) * 1000, 1))
rec = data.files[0]
print("record:", rec)
print("rows:", [(r.tx.get("date"), r.tx.get("description"), r.state) for r in data.rows])
print("normalize Nov 05 ->", normalize_statement_date("Nov 05"))
gl.close()
tmp.cleanup()
print("tmp gone:", not os.path.exists(tmp.name))
