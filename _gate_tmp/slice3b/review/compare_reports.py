"""Reviewer scratch: compare the reviewer's independent 16-doc regression report
with the implementer's report on the decision/regression fields (ignoring
timing/memory/path fields that legitimately vary between runs)."""
import json
from pathlib import Path

root = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
mine = json.loads((root / "_gate_tmp" / "slice3b" / "review" / "regression_report.json").read_text(encoding="utf-8"))
theirs = json.loads((root / "_gate_tmp" / "slice3b" / "regression_report.json").read_text(encoding="utf-8"))


def fingerprint(r):
    out = {}
    bar = r.get("bar", {})
    out["bar.keys"] = sorted(bar)
    out["bar.pass"] = bar.get("pass")
    out["bar.reason"] = bar.get("reason")
    out["bar.producers"] = {k: v.get("pass") for k, v in (bar.get("producers") or {}).items()}
    m = r.get("model", {})
    out["model"] = {k: m.get(k) for k in (
        "evaluated", "decisive", "corpus_id", "status", "pass", "reason", "census", "value")}
    out["model.checks"] = [(c.get("check"), c.get("pass")) for c in m.get("checks", [])]
    for name in ("deterministic", "template", "positional", "auto", "model"):
        p = r.get("producers", {}).get(name, {})
        s = p.get("summary", {})
        out[name] = {k: s.get(k) for k in (
            "documents", "attempted_docs", "abstained_docs", "label_rows",
            "extracted_rows", "correct_rows", "silent_wrong_rows", "state_counts",
            "failure_counts", "abstention_ok", "abstention_unexpected")}
        out[name + ".docs"] = {
            doc_id: (d.get("outcome"), d.get("producer"), d.get("extracted_rows"),
                     d.get("state_counts"), d.get("oracle_reported"), d.get("failure_code"))
            for doc_id, d in (p.get("documents") or {}).items()}
    return out


a = fingerprint(mine)
b = fingerprint(theirs)
keys = sorted(set(a) | set(b))
diffs = 0
for k in keys:
    if a.get(k) != b.get(k):
        diffs += 1
        print(f"DIFF {k}:\n  reviewer: {a.get(k)}\n  impl:     {b.get(k)}")
print(f"compared {len(keys)} field groups; diffs={diffs}")
