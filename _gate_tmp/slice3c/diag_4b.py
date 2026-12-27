"""Lead diagnostic: capture the 4B model's raw replies on the synthetic challenge
corpus and show what parse_reply/resolve_selection did with them.

Scratch only: synthetic challenge documents, _gate_tmp/slice3c/diag/.
No product code, config or weights are modified.
"""
import glob
import inspect
import json
import os
import sys

sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import model_extract as me
import model_runtime as mr
import positional_extract as pe
import statement_challenge as sc

OUT = r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3c\diag"
os.makedirs(OUT, exist_ok=True)
corpus_root = os.path.join(OUT, "corpus")
print("extract_with_model signature:", inspect.signature(me.extract_with_model))
try:
    res = sc.generate_challenge_corpus(corpus_root)
    print("generate_challenge_corpus ->", str(res)[:300])
except Exception as e:
    print("gen err", type(e).__name__, str(e)[:300])
pdfs = sorted(glob.glob(os.path.join(corpus_root, "*.pdf")))
if not pdfs:
    pdfs = sorted(glob.glob(os.path.join(corpus_root, "**", "*.pdf"), recursive=True))
print("pdfs:", [os.path.basename(p) for p in pdfs])

cfg_path = r"C:\Users\Jeremy\AI\local_model\local_ai_4b.json"
cfg = mr.load_local_model_config(cfg_path)
runtime = mr.ModelRuntime(cfg)
captured = []
orig_chat = runtime.chat


def chat(system, user, max_tokens):
    out = orig_chat(system, user, max_tokens)
    captured.append(out)
    return out


runtime.chat = chat
runtime.start()
print("runtime ready; model_id=", getattr(runtime, "model_id", None), "manifest_sha=", str(getattr(runtime, "manifest_sha256", ""))[:12])
try:
    for pdf in pdfs:
        name = os.path.splitext(os.path.basename(pdf))[0]
        captured.clear()
        lines = pe.read_document_lines(pdf)
        print("=" * 30, name, "| lines =", len(lines))
        if name.endswith("headerless_bank"):
            with open(os.path.join(OUT, "prompt_user.txt"), "w", encoding="utf-8") as fh:
                fh.write(me.render_document_lines(lines))
            with open(os.path.join(OUT, "prompt_system.txt"), "w", encoding="utf-8") as fh:
                fh.write(me.SYSTEM_PROMPT)
        try:
            rows, diag = me.extract_with_model(pdf, None, runtime)
            print("  OK rows =", len(rows), "| diag keys =", list(diag.keys())[:12])
            if rows:
                print("  first row:", json.dumps(rows[0], ensure_ascii=False)[:300])
        except Exception as e:
            print("  raised", type(e).__name__, "| code =", getattr(e, "code", ""), "|", str(e)[:200])
        for idx, rep in enumerate(captured):
            fn = os.path.join(OUT, f"reply_{name}_{idx}.txt")
            with open(fn, "w", encoding="utf-8") as fh:
                fh.write(rep)
            print(f"  reply#{idx} len={len(rep)} -> {os.path.basename(fn)}")
            try:
                entries, skipped, hint = me.parse_reply(rep, lines)
                print(f"    parse_reply: entries={len(entries)} skipped={len(skipped)} date_order={hint}")
                for s in skipped[:14]:
                    print("      skip:", s.get("line"), s.get("code"), "|", str(s.get("reason"))[:110])
                for en in entries[:10]:
                    print("      entry:", en["line"], en["kind"], en["roles"])
            except Exception as pex:
                print("    parse_reply raised:", type(pex).__name__, str(pex)[:200])
            print("    reply head:", rep[:260].replace("\n", "\\n"))
finally:
    try:
        runtime.close()
    except Exception:
        pass
