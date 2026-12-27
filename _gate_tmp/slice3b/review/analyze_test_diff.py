"""Reviewer scratch: diff current test/test_auto_row_source.py against the
2b-2 baseline, report counts and every removed/changed line with context."""
import difflib
from pathlib import Path

root = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
base = (root / "_gate_tmp" / "slice3b" / "review" / "baseline_2b2" / "test" / "test_auto_row_source.py")
cur = root / "test" / "test_auto_row_source.py"
b = base.read_text(encoding="utf-8").splitlines()
c = cur.read_text(encoding="utf-8").splitlines()
diff = list(difflib.unified_diff(b, c, fromfile="2b-2", tofile="current", lineterm="", n=1))
out = root / "_gate_tmp" / "slice3b" / "review" / "baseline_2b2" / "test_auto_row_source.py.diff"
out.write_text("\n".join(diff), encoding="utf-8")
added = [l for l in diff if l.startswith("+") and not l.startswith("+++")]
removed = [l for l in diff if l.startswith("-") and not l.startswith("---")]
print(f"2b-2 baseline lines={len(b)} current lines={len(c)} diff lines={len(diff)}")
print(f"added={len(added)} removed={len(removed)}")
print("\n=== all removed/changed lines (with context) ===")
for i, line in enumerate(diff):
    if line.startswith("-") and not line.startswith("---"):
        lo = max(0, i - 3)
        hi = min(len(diff) - 1, i + 3)
        print("\n".join(diff[lo:hi]))
        print("---")
