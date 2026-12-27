"""Reviewer scratch: hash every non-scratch file in the project tree so a
pre/post comparison proves the tree did not change during the green-gate run."""
import hashlib
import sys
from pathlib import Path

root = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
out = Path(sys.argv[1])
skip_top = {
    "_gate_tmp", "_handoff_build", ".git", ".idea", "__pycache__",
    ".pytest_cache", "_p0_tmp", "cogni_mitm_phase2_hbdrhn78",
    "cogni_mitm_sim_rt53ooyl", "statement_corpus_ccqge080",
    "statement_corpus_mu5wdqpa", "rust_crypto", "Concept Art",
    "ADR and Housekeeping",
}
skip_seg = {"__pycache__", ".pytest_cache"}
rows = []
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
    if rel.as_posix() == "_gate_tmp":
        continue
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    rows.append(f"{rel.as_posix()}:{digest}")
manifest = "\n".join(rows) + "\n"
out.write_text(manifest, encoding="utf-8")
tree_hash = hashlib.sha256(manifest.encode("utf-8")).hexdigest()
print(f"files={len(rows)} tree_sha256={tree_hash}")
print(f"manifest={out}")
