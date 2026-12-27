import json
import os
import re
import subprocess
import sys

KANBAN = r"C:\Users\Jeremy\Project\Kanban\bin\kanban.js"
URL = "http://127.0.0.1:4777"
BOARD = "cognifinance-bug-remediation"
HERE = os.path.dirname(os.path.abspath(__file__))
spec_path = os.path.join(HERE, "slice3_cards.json")
out_path = os.path.join(HERE, "slice3_cards_created.json")

spec = json.load(open(spec_path, encoding="utf-8"))
for c in spec:
    assert len(c["description"]) <= 20000, (c["key"], "desc", len(c["description"]))
    for i, a in enumerate(c["acceptance"]):
        if a.startswith("-"):
            a = "criterion: " + a
            c["acceptance"][i] = a
        assert len(a) <= 500, (c["key"], "acc", i, len(a), a)
    assert len(c["description"]) <= 20000, (c["key"], "desc", len(c["description"]))

if os.path.exists(out_path):
    # resume: keep already-created cards, only create missing keys
    pass
created = {}
if os.path.exists(out_path):
    created = json.load(open(out_path, encoding="utf-8"))

# board sanity
r = subprocess.run(["node", KANBAN, "board", "list", "--url", URL, "--json"],
                   capture_output=True, text=True, encoding="utf-8")
print("BOARDS rc=", r.returncode, r.stdout[:600], r.stderr[:300])
if BOARD not in r.stdout:
    print("BOARD MISSING:", BOARD)
    sys.exit(2)


def find_id(obj):
    if isinstance(obj, str):
        m = re.search(r"t_[a-z0-9]{6,}", obj)
        return m.group(0) if m else None
    if isinstance(obj, dict):
        for k in ("id", "taskId", "task_id"):
            v = obj.get(k)
            if isinstance(v, str) and v.startswith("t_"):
                return v
        for v in obj.values():
            got = find_id(v)
            if got:
                return got
    if isinstance(obj, list):
        for v in obj:
            got = find_id(v)
            if got:
                return got
    return None


ids = dict(created)
for c in spec:
    if c["key"] in ids:
        print("SKIP", c["key"], ids[c["key"]])
        continue
    args = ["node", KANBAN, "task", "add", "--url", URL, "--board", BOARD, "--json",
            "--title", c["title"],
            "--assignee", c["assignee"], "--reviewer", c["reviewer"],
            "--priority", "1", "--description", c["description"]]
    for t in c["tags"]:
        args += ["--tag", t]
    for a in c["acceptance"]:
        args += ["--acceptance", a]
    if c["depends_on"]:
        args += ["--depends-on", ids[c["depends_on"]]]
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    print("ADD", c["key"], "rc=", r.returncode)
    print("OUT:", r.stdout[-2000:])
    if r.stderr.strip():
        print("ERR:", r.stderr[-800:])
    if r.returncode != 0:
        print("FAILED", c["key"])
        sys.exit(1)
    tid = find_id(r.stdout)
    if not tid:
        print("NO ID PARSED for", c["key"])
        sys.exit(3)
    ids[c["key"]] = tid
    print("ID", c["key"], tid)

json.dump(ids, open(out_path, "w", encoding="utf-8"), indent=2)
print("CREATED:", ids)
