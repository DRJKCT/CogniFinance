"""Reviewer (rev-slice3) independent scope check: compare the current tree with
the tree fingerprint taken at the end of the 3b review (2026-12-26, before 3c),
using the same exclusions as _gate_tmp/slice3b/review/fingerprint_tree.py."""
import hashlib, sys
from pathlib import Path

root = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
base_path = root / "_gate_tmp" / "slice3b" / "review" / "tree_fingerprint_after.txt"
skip_top = {
    "_gate_tmp", "_handoff_build", ".git", ".idea", "__pycache__",
    ".pytest_cache", "_p0_tmp", "cogni_mitm_phase2_hbdrhn78",
    "cogni_mitm_sim_rt53ooyl", "statement_corpus_ccqge080",
    "statement_corpus_mu5wdqpa", "rust_crypto", "Concept Art",
    "ADR and Housekeeping",
}
skip_seg = {"__pycache__", ".pytest_cache"}
base = {}
for line in base_path.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    rel, digest = line.rsplit(":", 1)
    base[rel] = digest

cur = {}
for path in sorted(root.rglob("*")):
    if not path.is_file():
        continue
    rel = path.relative_to(root)
    parts = rel.parts
    if parts[0] in skip_top:
        continue
    if any(seg in skip_seg for seg in parts):
        continue
    if rel.name.startswith("Slice2_handoff_") and rel.suffix == ".zip":
        continue
    cur[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()

changed = sorted(k for k in base if k in cur and base[k] != cur[k])
added = sorted(k for k in cur if k not in base)
removed = sorted(k for k in base if k not in cur)
print("baseline files:", len(base), "current files:", len(cur))
print("CHANGED vs 3b-review baseline (%d):" % len(changed))
for k in changed:
    print("  ", k)
print("ADDED (%d):" % len(added))
for k in added:
    print("  ", k)
print("REMOVED (%d):" % len(removed))
for k in removed:
    print("  ", k)
