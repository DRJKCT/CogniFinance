"""Independent CLI refusal probe for rev-slice2 (scratch, not part of the repo)."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
TMP = Path(os.environ["TEMP"]) / "cf_rev_slice2a"
SCRATCH = ROOT / "_gate_tmp" / "rev_slice2a_refuse"
FIXTURES = TMP / "fixtures"


def run(args, cwd=None):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "_gate_tmp" / "compat")
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_API"] = "pyside6"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "statement_eval.py"), *args],
        cwd=str(cwd or ROOT), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def make_variant(dst, synthetic_flag):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(FIXTURES, dst)
    manifest = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
    for doc in manifest["documents"]:
        doc["synthetic"] = synthetic_flag
    (dst / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")


if SCRATCH.exists():
    shutil.rmtree(SCRATCH)
SCRATCH.mkdir(parents=True)

syn_inside = SCRATCH / "synthetic_inside"
non_inside = SCRATCH / "non_synthetic_inside"
non_out = TMP / "non_synthetic_outside"
make_variant(syn_inside, True)
make_variant(non_inside, False)
make_variant(non_out, False)

results = []


def check(name, args, expect_rc, must_contain=(), must_not_exist=None, cwd=None):
    rc, out, err = run(args, cwd=cwd)
    text = out + "\n" + err
    ok = rc == expect_rc and all(s in text for s in must_contain)
    if must_not_exist is not None and must_not_exist.exists():
        ok = False
    results.append((name, ok, rc, text.replace("\n", " | ")[:300]))
    return rc, out, err


check("A write-fixtures in repo", ["--write-fixtures", str(SCRATCH / "fix")], 2,
      ["Refusing to write synthetic fixtures inside the project root:",
       str((SCRATCH / "fix").resolve())], must_not_exist=SCRATCH / "fix")
check("B synthetic corpus in repo", ["--corpus", str(syn_inside)], 2,
      ["Refusing to use a synthetic corpus directory inside the project root:",
       str(syn_inside.resolve())])
check("C synthetic corpus in repo --validate",
      ["--corpus", str(syn_inside), "--validate-corpus"], 2,
      ["Refusing to use a synthetic corpus directory inside the project root:"])
check("D non-synthetic corpus in repo", ["--corpus", str(non_inside)], 2,
      ["Refusing to read a non-synthetic corpus from inside the project root:",
       str(non_inside.resolve()), "Move it outside the repository."])
check("E non-synthetic report json in repo",
      ["--corpus", str(non_out), "--json", str(SCRATCH / "r.json")], 2,
      ["Refusing to write a report for a non-synthetic corpus inside the project root:",
       str((SCRATCH / "r.json").resolve())], must_not_exist=SCRATCH / "r.json")
check("F non-synthetic report md in repo",
      ["--corpus", str(non_out), "--md", str(SCRATCH / "r.md")], 2,
      ["Refusing to write a report for a non-synthetic corpus inside the project root:",
       str((SCRATCH / "r.md").resolve())], must_not_exist=SCRATCH / "r.md")
check("G non-synthetic corpus outside repo, no report", ["--corpus", str(non_out)], 0,
      ["deterministic  6"])
check("H synthetic corpus outside, report inside repo allowed",
      ["--corpus", str(FIXTURES), "--json", str(SCRATCH / "syn.json"),
       "--md", str(SCRATCH / "syn.md")], 0,
      ["Wrote JSON report", "Wrote Markdown report"])
check("I unknown producer", ["--producer", "bogus"], 3,
      ["Unknown producer(s): bogus.", "Registered producers: deterministic."])
check("J empty producer name", ["--producer", ""], 3,
      ["No producer selected; give at least one producer name"])
check("K both synthetic and corpus", ["--synthetic", "--corpus", str(FIXTURES)], 2,
      ["Use either --synthetic or --corpus, not both."])
check("L relative write-fixtures resolves inside",
      ["--write-fixtures", "rev_slice2a_refuse/fix_rel"], 2,
      ["Refusing to write synthetic fixtures inside the project root:",
       str((SCRATCH / "fix_rel").resolve())], must_not_exist=SCRATCH / "fix_rel",
      cwd=ROOT / "_gate_tmp")
check("M relative corpus with dotdot resolves inside",
      ["--corpus", "rev_slice2a_refuse/synthetic_inside"], 2,
      ["Refusing to use a synthetic corpus directory inside the project root:",
       str(syn_inside.resolve())], cwd=ROOT / "_gate_tmp")
check("N corpus validation error exit 2",
      ["--corpus", str(TMP / "bad_corpus"), "--validate-corpus"], 2,
      ["Corpus error:"]) if False else None
# bad manifest -> exit 2
bad = TMP / "bad_corpus"
if bad.exists():
    shutil.rmtree(bad)
bad.mkdir(parents=True)
(bad / "manifest.json").write_text(
    json.dumps({"schema_version": 2, "corpus_id": "x", "documents": []}),
    encoding="utf-8")
check("N bad manifest exit 2", ["--corpus", str(bad), "--validate-corpus"], 2,
      ["Corpus error:"])

print("REFUSAL PROBE RESULTS (rev-slice2)")
print("=" * 70)
all_ok = True
for name, ok, rc, text in results:
    all_ok = all_ok and ok
    print(f"{'PASS' if ok else 'FAIL'}  rc={rc}  {name}")
    print(f"      {text}")
print("=" * 70)
print(f"ALL_OK={all_ok}  cases={len(results)}")
sys.exit(0 if all_ok else 1)
