"""Read-only summary of the lead's diagnostic variant reports (not recorded runs)."""
import glob
import json
import os

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
D = os.path.join(ROOT, "_gate_tmp", "slice3c", "diag", "variants")

for path in sorted(glob.glob(os.path.join(D, "report_*.json"))):
    name = os.path.basename(path)[len("report_"):-len(".json")]
    r = json.load(open(path, encoding="utf-8"))
    m = r["model"]
    print("=" * 80)
    print("VARIANT", name, "| report:", os.path.basename(path))
    print("  model:", m["model"], "| evaluated:", m["evaluated"], "decisive:", m["decisive"], "status:", m["status"], "pass:", m["pass"], "reason:", m["reason"])
    print("  memory:", json.dumps(m["memory"]))
    print("  latency:", json.dumps(m["latency"]))
    print("  value:", json.dumps(m["value"]))
    print("  reported:", json.dumps(m["reported"]))
    print("  checks:")
    for c in m["checks"]:
        print("    %-28s value=%-60s threshold=%-45s pass=%s" % (c["check"], json.dumps(c["value"]), json.dumps(c["threshold"]), c["pass"]))
    for pn in ("model", "model_only", "auto"):
        pr = r["producers"].get(pn, {})
        s = pr.get("summary", {})
        print("  producer %s: attempted=%s abstained=%s label_rows=%s extracted=%s correct=%s failures=%s states=%s" % (
            pn, s.get("attempted_docs"), s.get("abstained_docs"), s.get("label_rows"), s.get("extracted_rows"),
            s.get("correct_rows"), s.get("failure_counts"), {k: v for k, v in (s.get("state_counts") or {}).items() if v}))
        for did, d in (pr.get("documents") or {}).items():
            print("     %-32s outcome=%-9s failure=%-18s extracted=%s/%s correct=%s states=%s" % (
                did, d.get("outcome"), d.get("failure_code"), d.get("extracted_rows"), d.get("label_rows"), d.get("correct_rows"),
                {k: v for k, v in (d.get("state_counts") or {}).items() if v}))
