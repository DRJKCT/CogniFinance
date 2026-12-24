"""Capture clean CLI evidence for Slice 2a (stdout/stderr separated, UTF-8)."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
VENV = r"C:\Users\Jeremy\Project\.venv\Scripts\python.exe"
OUT = Path(os.environ["TEMP"]) / "cf_slice2a_cli"
FIXTURES = OUT / "fixtures"
DEST = ROOT / "_gate_tmp" / "slice2a_cli"
DEST.mkdir(parents=True, exist_ok=True)
ENV = {
    **os.environ,
    "PYTHONPATH": str(ROOT / "_gate_tmp" / "compat"),
    "QT_QPA_PLATFORM": "offscreen",
    "QT_API": "pyside6",
    "PYTHONIOENCODING": "utf-8",
}


def run(*args):
    return subprocess.run(
        [VENV, "statement_eval.py", *args], cwd=str(ROOT), env=ENV,
        capture_output=True, text=True, encoding="utf-8", errors="replace")


def write(name, text):
    (DEST / name).write_text(text, encoding="utf-8", newline="\n")


def normalise(value):
    if isinstance(value, dict):
        return {
            key: ("<perf>" if key in ("latency_ms", "peak_python_mb")
                  else normalise(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [normalise(item) for item in value]
    return value


baseline_json = OUT / "baseline_report.json"
r = run("--synthetic", "--json", str(baseline_json))
write("baseline_stdout.txt", r.stdout)
write("baseline_stderr.txt", r.stderr)
print("baseline exit:", r.returncode, "| stdout lines:", len(r.stdout.splitlines()),
      "| stderr lines:", len(r.stderr.splitlines()))

r = run("--synthetic", "--validate-corpus")
write("validate_stdout.txt", r.stdout)
print("validate exit:", r.returncode, "|", r.stdout.strip())

corpus_json = OUT / "corpus_report.json"
corpus_md = OUT / "corpus_report.md"
r = run("--corpus", str(FIXTURES), "--json", str(corpus_json), "--md", str(corpus_md))
write("corpus_stdout.txt", r.stdout)
write("corpus_stderr.txt", r.stderr)
print("corpus exit:", r.returncode, "| stdout lines:", len(r.stdout.splitlines()))

a = json.loads(baseline_json.read_text(encoding="utf-8"))
b = json.loads(corpus_json.read_text(encoding="utf-8"))
same = normalise(a) == normalise(b)
write("compare.txt", f"normalised reports equal: {same}\n")
print("normalised reports equal:", same)
summary_a = a["producers"]["deterministic"]["summary"]
summary_b = b["producers"]["deterministic"]["summary"]
for key in ("attempted_docs", "label_rows", "extracted_rows", "paired",
            "correct_rows", "recall", "precision", "row_accuracy",
            "silent_wrong_rows", "silent_wrong_docs", "abstention_ok",
            "abstention_unexpected", "census_ok", "census_unknown",
            "oracle_checked", "oracle_mismatch"):
    print(f"  {key}: baseline={summary_a[key]} corpus={summary_b[key]}")
print("  state_counts:", summary_a["state_counts"])
print("  failure_counts:", summary_a["failure_counts"])
print("  cause_counts:", summary_a["cause_counts"])
print("  bar.pass:", a["bar"]["pass"], "| templates_digest:", repr(a["templates_digest"]))
