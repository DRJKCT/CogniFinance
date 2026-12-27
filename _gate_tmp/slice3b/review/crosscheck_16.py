"""Reviewer scratch: print harness auto per-doc producer/oracle/states for the
16-document corpus, to cross-check the app-path regression test's reference
sets (DETERMINISTIC_DOCS / BALANCE_CHAIN_DOCS) against the harness `auto`."""
import ast
import json
import sys
from pathlib import Path

root = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
rep = json.loads((root / "_gate_tmp" / "slice3b" / "review" / "regression_report.json").read_text(encoding="utf-8"))
auto = rep["producers"]["auto"]["documents"]
print("harness auto per-doc (id | producer | oracle | states | rows):")
for doc_id, d in auto.items():
    print(f"  {doc_id}: producer={d.get('producer')} oracle={d.get('oracle_reported')} "
          f"states={d.get('state_counts')} rows={d.get('extracted_rows')} outcome={d.get('outcome')}")
# parse the test constants without importing the test module
src = (root / "test" / "test_auto_row_source.py").read_text(encoding="utf-8")
tree = ast.parse(src)
consts = {}
for node in tree.body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        name = node.targets[0].id
        if name in ("AUTO_TEMPLATE_IDS", "DETERMINISTIC_DOCS", "BALANCE_CHAIN_DOCS"):
            try:
                consts[name] = ast.literal_eval(node.value)
            except Exception:
                pass
print("\ntest constants:")
for k, v in consts.items():
    print(f"  {k} = {v}")
print("\ncross-check auto producers vs test producer expectation:")
ok = True
for doc_id, d in auto.items():
    if doc_id in ("headerless_ambiguous", "scanned_empty"):
        continue
    expected = "deterministic" if doc_id in consts["DETERMINISTIC_DOCS"] else f"template:{consts['AUTO_TEMPLATE_IDS'][doc_id]}"
    got = d.get("producer")
    match = got == expected
    ok = ok and match
    if not match:
        print(f"  MISMATCH {doc_id}: harness={got} test-expected={expected}")
print("  all 14 producers match:", ok)
print("cross-check auto oracle balance_chain set vs test BALANCE_CHAIN_DOCS:")
harness_bc = {doc_id for doc_id, d in auto.items() if d.get("oracle_reported") == "balance_chain"}
print("  harness balance_chain:", sorted(harness_bc))
print("  test BALANCE_CHAIN_DOCS:", sorted(consts["BALANCE_CHAIN_DOCS"]))
print("  equal:", harness_bc == set(consts["BALANCE_CHAIN_DOCS"]))
