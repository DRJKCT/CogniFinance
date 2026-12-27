"""Summarize the 16-document harness regression report (Slice 3b evidence)."""
import json
from pathlib import Path

r = json.loads(Path("_gate_tmp/slice3b/regression_report.json").read_text(encoding="utf-8"))
m = r["model"]
bar = r["bar"]
auto = r["producers"]["auto"]["summary"]
det = r["producers"]["deterministic"]["summary"]
docs = [
    "cibc_credit_clean", "cibc_credit_wrapped", "tangerine_bank_clean",
    "tangerine_bank_wrapped", "tangerine_credit_total", "generic_bank_columns",
    "generic_bank_multipage", "generic_bank_large", "generic_bank_jitter",
    "european_comma_bank", "cr_dr_bank", "generic_credit_card_columns",
    "generic_credit_card_mismatch", "generic_credit_card_cibc_payee",
]
same = []
for doc_id in docs:
    a = r["producers"]["auto"]["documents"][doc_id]
    mo = r["producers"]["model"]["documents"][doc_id]
    same.append(
        (doc_id, a["producer"] == mo["producer"],
         a["extracted_rows"] == mo["extracted_rows"],
         a["state_counts"] == mo["state_counts"]))
lines = []
lines.append(f"bar.keys={list(bar)} bar.pass={bar['pass']} reason={bar.get('reason')!r}")
lines.append(
    f"model.evaluated={m['evaluated']} decisive={m['decisive']} "
    f"status={m['status']} pass={m['pass']} reason={m['reason']!r}")
lines.append(f"model.census={m['census']} model.value={m['value']}")
lines.append(
    f"auto: attempted={auto['attempted_docs']} label={auto['label_rows']} "
    f"extracted={auto['extracted_rows']} state_counts={auto['state_counts']} "
    f"failures={auto['failure_counts']}")
lines.append(
    f"deterministic: attempted={det['attempted_docs']} label={det['label_rows']} "
    f"extracted={det['extracted_rows']} correct={det['correct_rows']} "
    f"silent_wrong={det['silent_wrong_rows']} state_counts={det['state_counts']} "
    f"failures={det['failure_counts']}")
lines.append(
    "same rows/producer/state for auto-resolved docs: "
    f"{all(s[1] and s[2] and s[3] for s in same)} "
    f"({sum(1 for s in same if s[1] and s[2] and s[3])}/14)")
for doc_id in ["headerless_ambiguous", "scanned_empty"]:
    mo = r["producers"]["model"]["documents"][doc_id]
    au = r["producers"]["auto"]["documents"][doc_id]
    lines.append(
        f"{doc_id}: auto outcome={au['outcome']} code={au['failure_code']}; "
        f"model outcome={mo['outcome']} code={mo['failure_code']} "
        f"rows={mo['extracted_rows']} states={mo['state_counts']}")
out = "\n".join(lines) + "\n"
Path("_gate_tmp/slice3b/harness_summary.txt").write_text(out, encoding="utf-8")
print(out)
