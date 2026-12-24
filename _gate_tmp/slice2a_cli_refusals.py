"""Manual CLI path-refusal checks for Slice 2a (real PROJECT_ROOT)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
VENV = r"C:\Users\Jeremy\Project\.venv\Scripts\python.exe"
OUT = Path(os.environ["TEMP"]) / "cf_slice2a_cli"
FIXTURES = OUT / "fixtures"
SCRATCH = ROOT / "_gate_tmp" / "slice2a_refuse"
ENV = {
    **os.environ,
    "PYTHONPATH": str(ROOT / "_gate_tmp" / "compat"),
    "QT_QPA_PLATFORM": "offscreen",
    "QT_API": "pyside6",
}


def run(*args):
    result = subprocess.run(
        [VENV, "statement_eval.py", *args], cwd=str(ROOT), env=ENV,
        capture_output=True, text=True)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def tiny_corpus(target, synthetic, corpus_id):
    target = Path(target)
    if target.exists():
        shutil.rmtree(target)
    (target / "documents").mkdir(parents=True)
    (target / "labels").mkdir()
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    doc = dict(manifest["documents"][0])
    doc["synthetic"] = synthetic
    shutil.copyfile(FIXTURES / doc["file"], target / doc["file"])
    shutil.copyfile(FIXTURES / doc["labels"], target / doc["labels"])
    manifest["documents"] = [doc]
    manifest["corpus_id"] = corpus_id
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


if SCRATCH.exists():
    shutil.rmtree(SCRATCH)
SCRATCH.mkdir(parents=True)
try:
    synth_inside = tiny_corpus(SCRATCH / "synthetic_inside", True, "inside_synthetic")
    non_synth_inside = tiny_corpus(
        SCRATCH / "non_synthetic_inside", False, "inside_private")
    non_synth_outside = tiny_corpus(
        OUT / "private_outside", False, "outside_private")

    checks = []

    def check(name, expected_code, args, side_effect=None):
        code, out, err = run(*args)
        text = out or err
        ok = code == expected_code
        if side_effect is not None:
            ok = ok and side_effect()
        checks.append((ok, name, code, expected_code, text))

    check(
        "--write-fixtures inside the repo is refused",
        2, ["--write-fixtures", str(SCRATCH / "fixtures")],
        lambda: not (SCRATCH / "fixtures").exists())
    check(
        "--corpus synthetic dir inside the repo is refused",
        2, ["--corpus", str(synth_inside)])
    check(
        "--corpus non-synthetic dir inside the repo is refused",
        2, ["--corpus", str(non_synth_inside)])
    report_inside = SCRATCH / "report.json"
    check(
        "--json report in repo for a non-synthetic corpus is refused",
        2, ["--corpus", str(non_synth_outside), "--json", str(report_inside)],
        lambda: not report_inside.exists())
    md_inside = SCRATCH / "report.md"
    check(
        "--md report in repo for a non-synthetic corpus is refused",
        2, ["--corpus", str(non_synth_outside), "--md", str(md_inside)],
        lambda: not md_inside.exists())

    allowed = OUT / "private_report.json"
    if allowed.exists():
        allowed.unlink()
    code, out, err = run(
        "--corpus", str(non_synth_outside), "--json", str(allowed))
    ok = code == 0 and allowed.exists()
    summary = ""
    if ok:
        report = json.loads(allowed.read_text(encoding="utf-8"))
        s = report["producers"]["deterministic"]["summary"]
        summary = (
            f"exit={code}; corpus={report['corpus']['id']} "
            f"attempted={s['attempted_docs']} paired={s['paired']} "
            f"bar.pass={report['bar']['pass']}")
    checks.append((ok, "--json report outside the repo for a non-synthetic corpus is allowed", code, 0, summary or (out or err)))

    code, out, err = run("--corpus", str(FIXTURES), "--validate-corpus")
    checks.append((code == 0, "--validate-corpus on outside synthetic fixtures", code, 0, out or err))

    all_ok = True
    for ok, name, code, expected, text in checks:
        if not ok:
            all_ok = False
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: exit={code} (expected {expected})")
        for line in text.splitlines():
            print(f"    {line}")
    print("ALL_OK" if all_ok else "SOME_FAILED")
finally:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    print("repo scratch removed:", not SCRATCH.exists())
