"""Reviewer scratch: extract 2b-2 baseline files from the Slice 2 handoff zip
and compare them with the current tree (hashes + diff for the 3b files)."""
import difflib
import hashlib
import zipfile
from pathlib import Path

root = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
out = root / "_gate_tmp" / "slice3b" / "review" / "baseline_2b2"
out.mkdir(parents=True, exist_ok=True)
z = zipfile.ZipFile(root / "Slice2_handoff_2026-12-23.zip")
names = [n for n in z.namelist() if "/deliverables/files/" in n.replace("\\", "/")]
want = {
    "pdf_import.py", "test_auto_row_source.py", "worksheet.py",
    "import_worksheet_dialog.py", "import_manager.py", "import_run_log.py",
    "parser_integration.py", "import_rules.py", "statement_templates.py",
    "test_worksheet.py", "test_import_worksheet_dialog.py",
    "test_import_manager_pdf_worksheet.py", "test_p1_import_correctness.py",
    "test_row_source.py", "test_pdf_import_ids.py", "config.py",
}
for n in names:
    norm = n.replace("\\", "/")
    rel = norm.split("/deliverables/files/", 1)[1]
    if rel.split("/")[-1] not in want:
        continue
    data = z.read(n)
    dest = out / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    cur = root / rel
    base_hash = hashlib.sha256(data).hexdigest()
    cur_hash = hashlib.sha256(cur.read_bytes()).hexdigest() if cur.exists() else "MISSING"
    status = "SAME" if cur.exists() and cur_hash == base_hash else "DIFF"
    print(f"{rel}: baseline={len(data)}B sha={base_hash[:12]} current={cur_hash[:12]} {status}")
    if status == "DIFF" and rel in (
            "pdf_import.py", "test_auto_row_source.py", "test_row_source.py"):
        b = data.decode("utf-8", errors="replace").splitlines()
        c = cur.read_text(encoding="utf-8", errors="replace").splitlines()
        diff = list(difflib.unified_diff(
            b, c, fromfile="baseline/" + rel, tofile="current/" + rel,
            lineterm="", n=2))
        (out / (rel.replace("/", "_") + ".diff")).write_text(
            "\n".join(diff), encoding="utf-8")
        print(f"  diff lines: {len(diff)} -> {(out / (rel.replace('/', '_') + '.diff')).name}")
