"""Read-only summary of the Slice 3c real-model challenge reports.

Prints the model block, bar block, producer rows and per-document outcomes for
the challenge reports named on the command line (default: 4b then 9b).
"""
import json
import os
import sys

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
OUT = os.path.join(ROOT, "_gate_tmp", "slice3c")


def show(tag):
    path = os.path.join(OUT, f"challenge_{tag}_report.json")
    r = json.load(open(path, encoding="utf-8"))
    print("=" * 78)
    print(f"REPORT {tag}: {path}")
    print("top keys:", list(r.keys()))
    print("schema_version:", r.get("schema_version"), "evaluator:", r.get("evaluator"))
    print("corpus:", json.dumps(r.get("corpus"), ensure_ascii=False))
    print("tools:", r.get("tools"))
    print("templates_digest:", r.get("templates_digest"))
    print("--- bar")
    print(json.dumps(r.get("bar"), indent=2, ensure_ascii=False))
    print("--- model block")
    print(json.dumps(r.get("model"), indent=2, ensure_ascii=False))
    print("--- producers (keys)")
    for p, v in r.get("producers", {}).items():
        print("  ", p, "keys:", list(v.keys()))
    print("--- producer summary tables")
    for p, v in r.get("producers", {}).items():
        keep = {k: v[k] for k in v if k not in ("documents", "rows", "per_document")}
        print("==", p)
        print(json.dumps(keep, indent=1, ensure_ascii=False, default=str))
        docs = v.get("documents")
        if isinstance(docs, list):
            for d in docs:
                print("   doc:", json.dumps(d, ensure_ascii=False, default=str))
    print("--- taxonomy")
    print(json.dumps(r.get("taxonomy"), ensure_ascii=False, default=str)[:4000])


if __name__ == "__main__":
    for tag in (sys.argv[1:] or ["4b", "9b"]):
        show(tag)
