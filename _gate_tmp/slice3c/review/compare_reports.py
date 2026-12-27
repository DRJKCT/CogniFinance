"""Reviewer (rev-slice3) compare a recorded official v2 report with the
independent rerun for the same model. Prints every leaf difference."""
import json, sys
sys.stdout.reconfigure(encoding="utf-8")

rec_path, rerun_path = sys.argv[1], sys.argv[2]
rec = json.load(open(rec_path, encoding="utf-8"))
rer = json.load(open(rerun_path, encoding="utf-8"))


def walk(a, b, prefix=""):
    diffs = []
    if type(a) is not type(b):
        return [(prefix, a, b)]
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                diffs.append((prefix + "/" + k, "<absent>", b[k]))
            elif k not in b:
                diffs.append((prefix + "/" + k, a[k], "<absent>"))
            else:
                diffs += walk(a[k], b[k], prefix + "/" + k)
    elif isinstance(a, list):
        if len(a) != len(b):
            diffs.append((prefix + "/len", len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            diffs += walk(x, y, prefix + f"[{i}]")
    else:
        if a != b:
            diffs.append((prefix, a, b))
    return diffs


print("#" * 20, "MODEL BLOCK:", rec_path, "VS", rerun_path)
model_diffs = walk(rec["model"], rer["model"], "model")
for p, a, b in model_diffs:
    print(f"  {p}: recorded={a!r}  rerun={b!r}")
if not model_diffs:
    print("  identical")
print("#" * 20, "BAR BLOCK")
for p, a, b in walk(rec["bar"], rer["bar"], "bar"):
    print(f"  {p}: recorded={a!r}  rerun={b!r}")
if rec["bar"] == rer["bar"]:
    print("  identical")
print("#" * 20, "CORPUS")
for p, a, b in walk(rec["corpus"], rer["corpus"], "corpus"):
    print(f"  {p}: recorded={a!r}  rerun={b!r}")
if rec["corpus"] == rer["corpus"]:
    print("  identical")
print("#" * 20, "PRODUCERS")
for pname in sorted(set(rec["producers"]) | set(rer["producers"])):
    if pname not in rec["producers"] or pname not in rer["producers"]:
        print("  producer only in one report:", pname)
        continue
    rp, xp = rec["producers"][pname], rer["producers"][pname]
    diffs = walk(rp, xp, f"producers/{pname}")
    if diffs:
        for p, a, b in diffs:
            print(f"  {p}: recorded={a!r}  rerun={b!r}")
    else:
        print(f"  producers/{pname}: identical")
