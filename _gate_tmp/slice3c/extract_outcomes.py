"""Compact per-document outcome dump for the Slice 3c real-model challenge reports."""
import json
import os
import sys

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
OUT = os.path.join(ROOT, "_gate_tmp", "slice3c")


def show(tag):
    r = json.load(open(os.path.join(OUT, f"challenge_{tag}_report.json"), encoding="utf-8"))
    print(f"===== {tag} =====")
    for p in ("model", "model_only", "auto"):
        pr = r["producers"][p]
        s = pr["summary"]
        print(f"-- {p}: attempted={s['attempted_docs']} abstained={s['abstained_docs']} "
              f"label_rows={s['label_rows']} extracted={s['extracted_rows']} correct={s['correct_rows']} "
              f"row_accuracy={s['row_accuracy']} silent_wrong_rows={s['silent_wrong_rows']} "
              f"abstention_ok={s['abstention_ok']} abstention_unexpected={s['abstention_unexpected']} "
              f"oracle_checked={s['oracle_checked']} failure_counts={s['failure_counts']} "
              f"state_counts={ {k: v for k, v in s['state_counts'].items() if v} }")
        for doc_id, d in pr["documents"].items():
            states = {k: v for k, v in d["state_counts"].items() if v}
            print(f"   {doc_id}: expected={d['expected_outcome']} outcome={d['outcome']} "
                  f"failure={d['failure_code']} extracted={d['extracted_rows']}/{d['label_rows']} "
                  f"correct={d['correct_rows']} states={states} codes={d['codes']} causes={d['causes']} "
                  f"oracle_expected={d['oracle_expected']} oracle_reported={d['oracle_reported']} "
                  f"balance_mismatches={d['balance_mismatches']} lines_skipped={d['lines_skipped']} "
                  f"latency_ms={d['latency_ms']} census={d['census']}")


if __name__ == "__main__":
    for tag in (sys.argv[1:] or ["4b", "9b"]):
        show(tag)
