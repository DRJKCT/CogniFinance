"""Reviewer scratch: print the key 16-document regression values from a report
JSON (independent of the implementer's summarize script)."""
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
r = json.loads(path.read_text(encoding="utf-8"))
bar = r.get("bar", {})
model = r.get("model", {})
producers = r.get("producers", {})
print("report:", path)
print("corpus:", r.get("corpus", {}).get("id"), "| digest:", r.get("corpus", {}).get("digest"))
print("bar.keys:", sorted(bar.keys()), "| bar.pass:", bar.get("pass"),
      "| bar.reason:", bar.get("reason", "<absent>"))
print("bar.producers.pass:", {k: v.get("pass") for k, v in (bar.get("producers") or {}).items()})
print("model.evaluated:", model.get("evaluated"), "| decisive:", model.get("decisive"),
      "| status:", model.get("status"), "| pass:", model.get("pass"),
      "| reason:", model.get("reason"))
print("model.census:", model.get("census"))
print("model.value:", model.get("value"))
for k in ("deterministic", "template", "positional", "auto", "model"):
    p = producers.get(k)
    if not p:
        continue
    s = p.get("summary", {})
    docs = p.get("documents", {})
    outcomes = {}
    for doc in docs.values():
        key = doc.get("outcome")
        if key != "rows":
            key = f"{key}:{doc.get('failure_code')}"
        outcomes[key] = outcomes.get(key, 0) + 1
    print(f"\n{k}: attempted={s.get('attempted_docs')} label={s.get('label_rows')} "
          f"extracted={s.get('extracted_rows')} correct={s.get('correct_rows')} "
          f"silent_wrong={s.get('silent_wrong_rows')} states={s.get('state_counts')} "
          f"failures={s.get('failure_counts')} outcomes={outcomes}")
print("\nper-doc auto vs model:")
auto_docs = (producers.get("auto") or {}).get("documents", {})
model_docs = (producers.get("model") or {}).get("documents", {})
for doc_id, a in auto_docs.items():
    mo = model_docs.get(doc_id, {})
    a_rows = a.get("extracted_rows")
    m_rows = mo.get("extracted_rows")
    same = (a.get("producer") == mo.get("producer")
            and a.get("outcome") == mo.get("outcome")
            and a.get("state_counts") == mo.get("state_counts")
            and a_rows == m_rows)
    print(f"  {doc_id}: auto={a.get('outcome')}/{a.get('producer')}/{a_rows}/{a.get('state_counts')} "
          f"model={mo.get('outcome')}/{mo.get('producer')}/{m_rows}/{mo.get('state_counts')} "
          f"same={same}")
