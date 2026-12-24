import json
import os

root = r"C:\Users\Jeremy\Project\CogniFinance_working"
skip = {".git", "__pycache__", ".pytest_cache", ".ruff_cache"}
hits = []
label_dirs = []
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [d for d in dirnames if d not in skip]
    for f in filenames:
        if f == "manifest.json":
            p = os.path.join(dirpath, f)
            try:
                data = json.load(open(p, encoding="utf-8"))
                keys = list(data)[:6] if isinstance(data, dict) else type(data).__name__
            except Exception as exc:  # noqa: BLE001
                keys = f"ERR {exc}"
            hits.append((os.path.relpath(p, root), keys))
    if os.path.basename(dirpath) == "labels":
        label_dirs.append((os.path.relpath(dirpath, root), len(filenames)))
print("manifest.json files:")
for h in hits:
    print(" ", h)
print("labels dirs:")
for h in label_dirs:
    print(" ", h)
