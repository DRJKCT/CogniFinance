"""Read-only scope check for Slice 3c after the v2 fix/runs/docs.

Compares current file hashes with the pre-edit baseline (_gate_tmp/slice3c/scope_before.txt)
and the root listing with root_before.txt.
"""
import hashlib
import os

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
OUT = os.path.join(ROOT, "_gate_tmp", "slice3c")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


before = {}
for line in open(os.path.join(OUT, "scope_before.txt"), encoding="utf-8-sig"):
    line = line.rstrip("\r\n")
    if not line:
        continue
    rel, size, digest = line.split("\t")
    before[rel.replace("\\", "/")] = (int(size), digest.lower())

changed, added, missing = [], [], []
for rel, (size, digest) in sorted(before.items()):
    path = os.path.join(ROOT, rel)
    if not os.path.isfile(path):
        missing.append(rel)
        continue
    if sha(path) != digest:
        changed.append(rel)
print("BASELINE FILES:", len(before))
print("CHANGED vs baseline:")
for rel in changed:
    print("  ", rel)
print("MISSING:", missing)

# any new files in root / test / docs compared to baseline?
tracked = set(before)
new_files = []
for base in (ROOT, os.path.join(ROOT, "docs"), os.path.join(ROOT, "test")):
    for name in sorted(os.listdir(base)):
        full = os.path.join(base, name)
        if not os.path.isfile(full):
            continue
        rel = os.path.relpath(full, ROOT).replace("\\", "/")
        if rel not in tracked and rel not in ("_gate_tmp",):
            ext = os.path.splitext(name)[1].lower()
            if ext in (".py", ".md", ".txt", ".json", ".ini", ".in", ".ts", ".svg", ".toml", ".cfg", ".yml", ".yaml"):
                new_files.append(rel)
print("NEW tracked-type files:", new_files)

# root entries vs root_before.txt
before_root = {}
for line in open(os.path.join(OUT, "root_before.txt"), encoding="utf-8-sig"):
    parts = line.rstrip("\n").split("\t")
    if len(parts) >= 2:
        before_root[parts[0]] = parts[1]
now_root = {}
for name in os.listdir(ROOT):
    full = os.path.join(ROOT, name)
    mode = "d-----" if os.path.isdir(full) else "-a----"
    now_root[name] = mode
print("ROOT BEFORE:", len(before_root), "NOW:", len(now_root))
print("ROOT ADDED:", sorted(set(now_root) - set(before_root)))
print("ROOT REMOVED:", sorted(set(before_root) - set(now_root)))
print("ROOT MODE CHANGED:", sorted(k for k in set(now_root) & set(before_root) if now_root[k] != before_root[k]))

# large / weight files inside the repo (real weights are GB; tests use tiny fakes)
big = []
for dirpath, dirnames, filenames in os.walk(ROOT):
    if "_gate_tmp" in dirpath or ".venv" in dirpath:
        continue
    for name in filenames:
        if name.lower().endswith((".gguf", ".ggml", ".safetensors", ".bin")):
            full = os.path.join(dirpath, name)
            try:
                sz = os.path.getsize(full)
            except OSError:
                continue
            if sz > 1024 * 1024:
                big.append((os.path.relpath(full, ROOT), sz))
print("LARGE model files (>1MB) in repo (excluding _gate_tmp):", big)
