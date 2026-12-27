# Reviewer (rev-slice3) tree snapshot: hashes + mtimes of product/test/doc files, excluding _gate_tmp, caches.
import hashlib, os, sys, json, time
root = r"C:\Users\Jeremy\Project\CogniFinance_working"
out = sys.argv[1]
excl_dirs = {"_gate_tmp", "__pycache__", ".pytest_cache", ".git", ".venv", "node_modules", "build", "dist"}
rows = []
for dp, dn, fn in os.walk(root):
    dn[:] = [d for d in dn if d not in excl_dirs and not d.startswith(".pytest_cache")]
    for f in fn:
        p = os.path.join(dp, f)
        rel = os.path.relpath(p, root).replace("\\", "/")
        try:
            st = os.stat(p)
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            rows.append((rel, st.st_size, h.hexdigest(), int(st.st_mtime)))
        except OSError as e:
            rows.append((rel, -1, "ERR:" + str(e), 0))
rows.sort()
with open(out, "w", encoding="utf-8", newline="\n") as fh:
    for rel, size, h, mt in rows:
        fh.write(f"{rel}\t{size}\t{h}\t{mt}\n")
print(f"{len(rows)} files -> {out}")
