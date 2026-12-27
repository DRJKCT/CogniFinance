import json, sys, os
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3c"
for name in sys.argv[1:]:
    p = os.path.join(ROOT, name)
    d = json.load(open(p, encoding="utf-8"))
    print("#" * 30, name, "bytes=", os.path.getsize(p))
    print("top keys:", list(d.keys()))
    print("corpus:", json.dumps(d.get("corpus"), ensure_ascii=False)[:1200])
    print("tools:", json.dumps(d.get("tools"), ensure_ascii=False)[:600])
    print("bar:", json.dumps(d.get("bar"), ensure_ascii=False))
    m = d.get("model")
    if m:
        print("--- model block ---")
        print(json.dumps(m, ensure_ascii=False, indent=1))
