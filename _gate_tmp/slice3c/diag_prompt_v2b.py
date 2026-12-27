"""Lead diagnostic variant v2b: a clearer worked example with several word counts.
In-process monkeypatch of model_extract.SYSTEM_PROMPT only (no product files changed)."""
import glob
import json
import os
import sys

sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import model_extract as me
import model_runtime as mr
import positional_extract as pe

OUT = r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3c\diag"
pdfs = sorted(glob.glob(os.path.join(OUT, "corpus", "**", "*.pdf"), recursive=True))

OLD_EXAMPLE = """Worked example. For the lines
a: day COFFEE SHOP amount running
b: total amount
reply:
{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", "roles": "D S S A B"}, {"line": "b", "kind": "total", "roles": "I A"}]}"""
NEW_EXAMPLE = """Worked example. Count the words on each line first: the role string must have exactly one letter for each word, written with no spaces. Lines can have different numbers of words, so each line gets its own role string. For the lines
a: day COFFEE SHOP amount running
b: total amount
c: day COFFEE amount
d: day COFFEE SHOP fee amount running
reply:
{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", "roles": "DSSAB"}, {"line": "b", "kind": "total", "roles": "IA"}, {"line": "c", "kind": "row", "roles": "DSA"}, {"line": "d", "kind": "row", "roles": "DSSSAB"}]}
Line a has 5 words -> 5 letters DSSAB; line b has 2 words -> 2 letters IA; line c has 3 words -> 3 letters DSA (a card amount has no balance word); line d has 6 words -> 6 letters DSSSAB."""

assert OLD_EXAMPLE in me.SYSTEM_PROMPT, "old example not found"
me.SYSTEM_PROMPT = me.SYSTEM_PROMPT.replace(OLD_EXAMPLE, NEW_EXAMPLE)

tag = sys.argv[1] if len(sys.argv) > 1 else "4b"
cfg = mr.load_local_model_config(rf"C:\Users\Jeremy\AI\local_model\local_ai_{tag}.json")
runtime = mr.ModelRuntime(cfg)
captured = []
orig_chat = runtime.chat


def chat(system, user, max_tokens):
    out = orig_chat(system, user, max_tokens)
    captured.append(out)
    return out


runtime.chat = chat
runtime.start()
print("model:", getattr(runtime, "model_id", None), "| prompt variant v2b")
try:
    for pdf in pdfs:
        name = os.path.splitext(os.path.basename(pdf))[0]
        captured.clear()
        lines = pe.read_document_lines(pdf)
        print("=" * 28, name, "| lines =", len(lines))
        try:
            rows, diag = me.extract_with_model(pdf, None, runtime)
            print("  OK rows =", len(rows))
            for r in rows[:8]:
                print("    row:", {k: str(r.get(k))[:40] for k in ("date", "description", "amount", "balance", "balance_check") if k in r})
            print("  diag: rows_on_document=", diag.get("rows_on_document"), "skipped=", len(diag.get("skipped_lines") or []), "oracle=", diag.get("oracle"), "balance_mismatches=", len(diag.get("balance_mismatches") or []))
        except Exception as e:
            print("  raised", type(e).__name__, "| code =", getattr(e, "code", ""), "|", str(e)[:160])
        for idx, rep in enumerate(captured):
            fn = os.path.join(OUT, f"reply_v2b_{tag}_{name}_{idx}.txt")
            with open(fn, "w", encoding="utf-8") as fh:
                fh.write(rep)
            try:
                entries, skipped, hint = me.parse_reply(rep, lines)
                print(f"  reply#{idx} len={len(rep)} | entries={len(entries)} skipped={len(skipped)} hint={hint}")
                for s in skipped[:8]:
                    print("      skip:", s.get("line"), s.get("code"), "|", str(s.get("reason"))[:90])
                for en in entries[:10]:
                    print("      entry:", en["line"], en["kind"], en["roles"])
            except Exception as pex:
                print("    parse_reply raised:", type(pex).__name__, str(pex)[:160])
finally:
    try:
        runtime.close()
    except Exception:
        pass
