"""2b-1 evidence helper (not committed): report summary, CAD-ledger EUR check,
verify_dist seven-name/JSON check on the real shipped files, and the
Alternative M extract_table probe."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
OUT = REPO / "_gate_tmp" / "slice2b"
lines = []


def say(text=""):
    print(text)
    lines.append(str(text))


# --- 1. harness report summary -------------------------------------------
report = json.loads((OUT / "report.json").read_text(encoding="utf-8"))
say("== 2b-1 harness report summary ==")
say(f"corpus: {report['corpus']['id']} digest {report['corpus']['digest']}")
say(f"templates_digest: {report['templates_digest']}")
say(f"tools: {report['tools']}")
for name in sorted(report["producers"]):
    summary = report["producers"][name]["summary"]
    say("")
    say(f"[{name}]")
    for key in (
        "attempted_docs", "label_rows", "extracted_rows", "paired", "missed",
        "extra", "correct_rows", "recall", "precision", "f1", "row_accuracy",
        "row_accuracy_min_doc", "silent_wrong_rows", "silent_wrong_docs",
        "silent_wrong_rate", "flagged_wrong_rows", "abstention_ok",
        "abstention_unexpected", "abstention_missing", "census_ok",
        "census_unknown", "census_mismatch", "oracle_checked",
        "oracle_mismatch", "state_counts", "failure_counts", "cause_counts",
    ):
        say(f"  {key}: {summary[key]}")
    docs = report["producers"][name]["documents"]
    say("  per-document (id, rows, states, producer, oracle, census):")
    for doc_id, result in docs.items():
        states = {k: v for k, v in result["state_counts"].items() if v}
        say(
            f"    {doc_id}: rows={result['extracted_rows']} "
            f"states={states} producer={result['producer']} "
            f"oracle={result['oracle_reported']} "
            f"census={result['census']['status']} "
            f"failure={result['failure_code']}")
say("")
say("bar.pass: " + json.dumps(report["bar"]["pass"]))
for name in sorted(report["bar"]["producers"]):
    entry = report["bar"]["producers"][name]
    say(f"bar producer {name}: pass={entry['pass']}")
    for check_name, check in entry["checks"].items():
        say(
            f"  {check_name}: value={json.dumps(check['value'], sort_keys=True)} "
            f"threshold={json.dumps(check['threshold'], sort_keys=True)} "
            f"pass={check['pass']}")

# --- 2. CAD-ledger EUR check ---------------------------------------------
say("")
say("== CAD-ledger EUR check (european_comma_bank, TemplateRowSource) ==")
import statement_corpus
from ledger import GeneralLedger
from positional_extract import TemplateRowSource
from worksheet import prepare_worksheet

tmp = Path(tempfile.mkdtemp(prefix="cf_2b1_evidence_"))
try:
    corpus = statement_corpus.generate_synthetic_corpus(tmp / "corpus")
    doc = next(d for d in corpus.documents if d.id == "european_comma_bank")
    pdf = str(corpus.root / doc.file)

    def run(currency):
        ledger = GeneralLedger(str(tmp / f"{currency}.db"), "00" * 32)
        assert ledger.set_base_currency(currency)[0]
        out = []
        try:
            data = prepare_worksheet(
                [pdf], ledger, row_source=TemplateRowSource(),
                bank=doc.bank, statement_type=doc.statement_type)
            record = data.files[0]
            out.append(
                f"  ledger base {currency}: failure_code={record.failure_code} "
                f"producer={record.producer} oracle={record.oracle} "
                f"rows={record.rows_parsed}/{record.rows_on_document}")
            for row in data.rows:
                out.append(
                    f"    {row.row_key} state={row.state!r} "
                    f"currency={row.tx['statement_currency']!r} "
                    f"reasons={row.reasons}")
        finally:
            ledger.close()
        return out

    for currency in ("CAD", "EUR"):
        for line in run(currency):
            say(line)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- 3. verify_dist seven-name/JSON check on a fake _internal bundle ------
say("")
say("== verify_dist statement-template check on a fake _internal bundle ==")
spec = importlib.util.spec_from_file_location(
    "cognifinance_verify_dist",
    REPO / "packaging" / "tools" / "verify_dist.py")
verify_dist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify_dist)
say(f"expected files: {list(verify_dist.EXPECTED_STATEMENT_TEMPLATE_FILES)}")
tmp = Path(tempfile.mkdtemp(prefix="cf_2b1_verify_"))
try:
    fake_internal = tmp / "_internal"
    shipped = fake_internal / "statement_template_data" / "shipped"
    shipped.mkdir(parents=True)
    src = REPO / "statement_template_data" / "shipped"
    for path in sorted(src.glob("*.json")):
        shutil.copyfile(path, shipped / path.name)
    problems = verify_dist.verify_statement_templates(fake_internal)
    say(f"real shipped files in fake _internal -> problems={problems} "
        f"(pass={problems == []})")
    # Demonstrate the negative checks: six files and a malformed JSON.
    (shipped / "cr_dr_bank.json").unlink()
    say("six files -> "
        f"{verify_dist.verify_statement_templates(fake_internal)}")
    (shipped / "cr_dr_bank.json").write_text("{not json", encoding="utf-8")
    say("malformed JSON -> "
        f"{verify_dist.verify_statement_templates(fake_internal)}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- 4. Alternative M probe: pdfplumber.extract_table --------------------
say("")
say("== Alternative M: pdfplumber.extract_table probe on the two clean generic layouts ==")
import pdfplumber

tmp = Path(tempfile.mkdtemp(prefix="cf_2b1_probe_"))
try:
    corpus = statement_corpus.generate_synthetic_corpus(tmp / "corpus")
    probe = {}
    for doc_id in ("generic_bank_columns", "generic_credit_card_columns"):
        path = corpus.root / "documents" / f"{doc_id}.pdf"
        entry = {}
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                entry["extract_table_default"] = page.extract_table()
                entry["extract_table_text_strategy"] = page.extract_table({
                    "vertical_strategy": "text",
                    "horizontal_strategy": "text",
                })
        probe[doc_id] = entry
    (OUT / "probe_extract_table.json").write_text(
        json.dumps(probe, indent=2) + "\n", encoding="utf-8")
    for doc_id, entry in probe.items():
        default = entry["extract_table_default"]
        text_strategy = entry["extract_table_text_strategy"] or []
        say(f"{doc_id}:")
        say(f"  extract_table() default: {default!r}")
        say(f"  extract_table(text strategy) rows: {len(text_strategy)}")
        for row in text_strategy:
            say(f"    {row}")
    say("")
    say("Verdict: the default extract_table() (lines strategy) returns None on")
    say("both borderless generic layouts, so it does not extract either.  Only")
    say("a tuned text-strategy variant recovers the cells, and that variant is")
    say("itself header/column heuristics that still provide no candidate")
    say("/census count, no page-turn continuation or wrapped-description join,")
    say("no CR/DR or balance-chain sign rule, no validation/oracle and no")
    say("abstention.  Alternative M is therefore not adopted; the positional")
    say("engine is built per the design.")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

(OUT / "evidence.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
