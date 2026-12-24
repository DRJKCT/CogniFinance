"""Independent corpus/harness probe for rev-slice2 (scratch, not part of the repo)."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.path.insert(0, str(ROOT))

import statement_corpus as sc  # noqa: E402

OUT = []
FAILS = []


def check(name, cond, detail=""):
    OUT.append(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAILS.append(name)


def dir_hashes(root):
    result = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file():
            result[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return result


temp_root = Path(tempfile.mkdtemp(prefix="rev_slice2a_corpus_", dir=os.environ.get("TEMP")))
try:
    a = temp_root / "a"
    b = temp_root / "b"
    ca = sc.generate_synthetic_corpus(a)
    cb = sc.generate_synthetic_corpus(b)
    ha, hb = dir_hashes(a), dir_hashes(b)
    check("two generations byte-identical (all files)", ha == hb,
          f"{len(ha)} files, digest {ca.digest[:12]}")
    check("digest stable across generations", ca.digest == cb.digest)
    check("validation clean on generated corpus", sc.validate_corpus(a) == [])
    check("load_corpus works", sc.load_corpus(a).id == ca.id)

    manifest = json.loads((a / "manifest.json").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in manifest["documents"]}
    expected = [
        # id, layout, bank, type, pages, rows, oracle, expected_outcome
        ("cibc_credit_clean", "cibc_credit_card", "cibc", "credit_card", 1, 3, "none", "rows"),
        ("cibc_credit_wrapped", "cibc_credit_card", "cibc", "credit_card", 1, 3, "none", "rows"),
        ("tangerine_bank_clean", "tangerine_bank", "tangerine", "bank", 1, 3, "balance_chain", "rows"),
        ("tangerine_bank_wrapped", "tangerine_bank", "tangerine", "bank", 1, 3, "balance_chain", "rows"),
        ("tangerine_credit_total", "tangerine_credit_card", "tangerine", "credit_card", 1, 3, "statement_total", "rows"),
        ("generic_bank_columns", "generic_bank_columns", None, "bank", 1, 4, "balance_chain", "rows"),
        ("generic_bank_multipage", "generic_bank_columns", None, "bank", 3, 8, "balance_chain", "rows"),
        ("generic_bank_large", "generic_bank_columns", None, "bank", 10, 350, "balance_chain", "rows"),
        ("generic_bank_jitter", "generic_bank_columns", None, "bank", 1, 4, "balance_chain", "rows"),
        ("european_comma_bank", "european_comma_bank", None, "bank", 1, 4, "balance_chain", "rows"),
        ("cr_dr_bank", "cr_dr_bank", None, "bank", 1, 3, "none", "rows"),
        ("generic_credit_card_columns", "generic_credit_card_columns", None, "credit_card", 1, 3, "statement_total", "rows"),
        ("generic_credit_card_mismatch", "generic_credit_card_columns", None, "credit_card", 1, 3, "statement_total", "rows"),
        ("generic_credit_card_cibc_payee", "generic_credit_card_columns", None, "credit_card", 1, 3, "statement_total", "rows"),
        ("headerless_ambiguous", "headerless", None, "bank", 1, 3, "none", "abstain"),
        ("scanned_empty", "scanned", None, "bank", 1, 0, "none", "abstain"),
    ]
    check("16 docs in manifest order", [d["id"] for d in manifest["documents"]] == [e[0] for e in expected])
    meta_ok = True
    for (did, layout, bank, stype, pages, nrows, oracle, eo) in expected:
        d = docs[did]
        labels = json.loads((a / d["labels"]).read_text(encoding="utf-8"))
        checks = [
            d["layout"] == layout, d["bank"] == bank,
            d["statement_type"] == stype, d["pages"] == pages,
            d["truth_rows"] == nrows, labels["oracle"] == oracle,
            d["expected_outcome"] == eo, labels["expected_candidates"] == nrows,
            d["currency"] == ("EUR" if did == "european_comma_bank" else "CAD"),
            labels["document_id"] == did,
        ]
        if not all(checks):
            meta_ok = False
            check(f"metadata {did}", False, str(checks))
    check("per-document metadata matches the Component 1 table (16 docs)", meta_ok)

    truth_total = sum(d["truth_rows"] for d in manifest["documents"])
    expected_rows_docs = [d for d in manifest["documents"] if d["expected_outcome"] == "rows"]
    label_rows_total = 0
    all_desc = []
    expected_candidates_ok = True
    for d in manifest["documents"]:
        labels = json.loads((a / d["labels"]).read_text(encoding="utf-8"))
        if d["expected_outcome"] == "rows":
            label_rows_total += len(labels["rows"])
        if labels["expected_candidates"] != len(labels["rows"]):
            expected_candidates_ok = False
        for row in labels["rows"]:
            all_desc.append(row["description"])
    check("400 truth rows", truth_total == 400, str(truth_total))
    check("397 label rows on the 14 expected-rows documents", label_rows_total == 397, str(label_rows_total))
    check("every label description <= 80 chars", max(len(t) for t in all_desc) <= 80,
          f"max={max(len(t) for t in all_desc)}")
    check("expected_candidates == len(rows) for every document", expected_candidates_ok)

    cibc = [json.loads((a / docs[i]["labels"]).read_text(encoding="utf-8")) for i in
            ("cibc_credit_clean", "cibc_credit_wrapped")]
    cibc_desc = [r["description"] for lab in cibc for r in lab["rows"]]
    check("CIBC descriptions are one word (the wrapped row's joined text excepted)",
          cibc_desc == ["COFFEE", "GROCERY", "TRANSIT", "COFFEE", "AMAZON ORDER 5678", "TRANSIT"],
          str(cibc_desc))

    # keyword filters (superset: every label description, case-insensitive)
    bank_kw = ["tangerine", "statement", "page", "total", "balance", "transaction",
               "amount", "account number", "closing balance",
               "balance brought forward", "interest rate change"]
    card_kw = ["posted", "description", "category", "amount", "transaction", "date",
               "page", "of", "thank you"]
    cibc_kw = ["trans date", "trans", "post date", "post", "card number"]
    bad = []
    for d in manifest["documents"]:
        labels = json.loads((a / d["labels"]).read_text(encoding="utf-8"))
        for r in labels["rows"]:
            low = r["description"].lower()
            for kw in bank_kw:
                if kw in low:
                    bad.append((d["id"], r["description"], "bank", kw))
            for kw in card_kw:
                if kw in r["description"]:
                    bad.append((d["id"], r["description"], "card", kw))
            for kw in ("Trans date", "Post date", "Description", "Amount", "Card number", "Page"):
                if kw in r["description"]:
                    bad.append((d["id"], r["description"], "cibc", kw))
    check("no label description hits the deterministic parser keyword filters", not bad, str(bad[:5]))

    # pinned labels spot checks
    def labels_of(did):
        return json.loads((a / docs[did]["labels"]).read_text(encoding="utf-8"))

    def rows(did):
        return labels_of(did)["rows"]

    ok = True
    def row_ok(did, idx, date=None, desc=None, amount=None, balance="__any__",
               direction=None, contra=None):
        global ok
        r = rows(did)[idx]
        want = {}
        if date is not None:
            want["date"] = date
        if desc is not None:
            want["description"] = desc
        if amount is not None:
            want["amount"] = amount
        if balance != "__any__":
            want["balance"] = balance
        if direction is not None:
            want["direction"] = direction
        if contra is not None:
            want["contra_account"] = contra
        for k, v in want.items():
            if r[k] != v:
                ok = False
                check(f"label {did}[{idx}].{k}", False, f"got {r[k]!r} want {v!r}")

    row_ok("cibc_credit_clean", 0, "11-05", "COFFEE", "20.00", None, "outflow", "Credit Card")
    row_ok("cibc_credit_clean", 1, "11-08", "GROCERY", "45.00", None, "outflow", "Credit Card")
    row_ok("cibc_credit_clean", 2, "11-12", "TRANSIT", "30.00", None, "outflow", "Credit Card")
    row_ok("cibc_credit_wrapped", 1, "11-08", "AMAZON ORDER 5678", "45.00", None)
    row_ok("tangerine_bank_clean", 0, "2025-11-05", "COFFEE SHOP", "-20.00", "980.00", "outflow", "Checking Account")
    row_ok("tangerine_bank_clean", 1, "2025-11-10", "BILL PAYMENT", "-45.00", "935.00", "outflow")
    row_ok("tangerine_bank_clean", 2, "2025-11-25", "PAYROLL DEPOSIT", "30.00", "965.00", "inflow")
    row_ok("tangerine_bank_wrapped", 1, "2025-11-10", "AMAZON MARKETPLACE ORDER 5678", "-45.00", "935.00")
    row_ok("tangerine_credit_total", 0, "2025-11-05", "COFFEE SHOP", "20.00", None, "outflow", "Credit Card")
    row_ok("tangerine_credit_total", 1, "2025-11-08", "GROCERY STORE", "30.00")
    row_ok("tangerine_credit_total", 2, "2025-11-12", "TRANSIT PASS", "70.00")
    row_ok("generic_bank_columns", 0, "2025-11-05", "COFFEE SHOP", "-20.00", "980.00")
    row_ok("generic_bank_columns", 1, "2025-11-08", "GROCERY STORE", "-45.00", "935.00")
    row_ok("generic_bank_columns", 2, "2025-11-12", "PAYROLL DEPOSIT", "30.00", "965.00")
    row_ok("generic_bank_columns", 3, "2025-11-20", "TRANSIT PASS", "-15.00", "950.00")
    row_ok("generic_bank_multipage", 2, "2025-11-12", "AMAZON MARKETPLACE ORDER 5678", "-45.00", "910.00")
    row_ok("generic_bank_multipage", 7, "2025-11-28", "TRANSIT PASS", "-15.00", "875.00")
    row_ok("european_comma_bank", 0, "2025-11-05", "COFFEE SHOP", "-20.00", "980.00")
    row_ok("european_comma_bank", 3, "2025-11-20", "TRANSIT PASS", "-15.00", "950.00")
    row_ok("cr_dr_bank", 0, "2025-11-05", "COFFEE SHOP", "-20.00", None, "outflow", "Checking Account")
    row_ok("cr_dr_bank", 1, "2025-11-08", "REFUND", "45.00", None, "inflow", "Checking Account")
    row_ok("cr_dr_bank", 2, "2025-11-12", "TRANSIT PASS", "-15.00", None, "outflow", "Checking Account")
    row_ok("generic_credit_card_columns", 0, "2025-11-05", "COFFEE SHOP", "20.00", None, "outflow", "Credit Card")
    row_ok("generic_credit_card_columns", 2, "2025-11-12", "TRANSIT PASS", "70.00")
    row_ok("generic_credit_card_cibc_payee", 1, "2025-11-08", "CIBC VISA PAYMENT", "30.00")
    row_ok("generic_credit_card_mismatch", 0, "2025-11-05", "COFFEE SHOP", "20.00")
    row_ok("headerless_ambiguous", 2, "2025-11-12", "PAYROLL DEPOSIT", "30.00", "965.00")
    check("pinned label spot checks (dates/descriptions/amounts/balances/direction/contra)", ok)

    # generic_bank_large pattern
    large = rows("generic_bank_large")
    l_ok = len(large) == 350
    bal = Decimal("1000.00")
    from datetime import date, timedelta
    base = date(2025, 1, 1)
    for i, r in enumerate(large, start=1):
        amt = Decimal("-1.00") if i % 2 else Decimal("2.00")
        bal += amt
        exp_date = (base + timedelta(days=i - 1)).isoformat()
        if (r["description"] != f"ITEM {i:03d}" or Decimal(r["amount"]) != amt
                or r["date"] != exp_date or Decimal(r["balance"]) != bal):
            l_ok = False
            check(f"large row {i}", False, str(r))
            break
    check("generic_bank_large: 350 rows ITEM 001..350, -1/+2 pattern, daily dates, running balance to 1175.00", l_ok)

    # balance chains for every balance_chain document
    chain_ok = True
    for d in manifest["documents"]:
        lab = labels_of(d["id"])
        if lab["oracle"] != "balance_chain":
            continue
        opening = Decimal(lab["opening_balance"])
        running = opening
        for r in lab["rows"]:
            running += Decimal(r["amount"])
            if Decimal(r["balance"]) != running:
                chain_ok = False
                check(f"balance chain {d['id']} row {r['index']}", False, f"{running} vs {r['balance']}")
        if Decimal(lab["closing_balance"]) != running:
            chain_ok = False
            check(f"closing balance {d['id']}", False, f"{running} vs {lab['closing_balance']}")
    check("balance chains consistent (opening + signed amounts = row balances = closing)", chain_ok)

    # totals for statement_total documents
    total_ok = True
    for did in ("tangerine_credit_total", "generic_credit_card_columns",
                "generic_credit_card_mismatch", "generic_credit_card_cibc_payee"):
        lab = labels_of(did)
        s = sum(Decimal(r["amount"]) for r in lab["rows"])
        if did == "generic_credit_card_mismatch":
            total_ok = total_ok and s == Decimal("120.00")
        elif s != Decimal("120.00"):
            total_ok = False
    check("statement_total rows sum to 120.00 (mismatch doc declared 121.00)", total_ok)

    # PDF shapes via pdfplumber
    import pdfplumber
    shapes_ok = True
    details = []
    for d in manifest["documents"]:
        pdf_path = a / d["file"]
        with pdfplumber.open(pdf_path) as pdf:
            npages = len(pdf.pages)
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        details.append((d["id"], npages, len(text)))
        if npages != d["pages"]:
            shapes_ok = False
        if d["id"] == "scanned_empty":
            if text.strip() != "":
                shapes_ok = False
        elif not text.strip():
            shapes_ok = False
    check("every PDF opens; page counts match; scanned_empty has no text; others have text",
          shapes_ok, str(details))
    with pdfplumber.open(a / docs["generic_bank_jitter"]["file"]) as pdf:
        words = pdf.pages[0].extract_words()
    texts = [w["text"] for w in words]
    check("jitter PDF contains COFFEE/SHOP as two words and GROCERY/STORE",
          "COFFEE" in texts and "SHOP" in texts and "GROCERY" in texts and "STORE" in texts)

    # multi-page shape: title/header repeated, continuation on page 2
    with pdfplumber.open(a / docs["generic_bank_multipage"]["file"]) as pdf:
        p1 = pdf.pages[0].extract_text() or ""
        p2 = pdf.pages[1].extract_text() or ""
    check("multipage: page 1 header + page 2 repeated header + continuation ORDER 5678 near top",
          "Bank Statement" in p1 and "Bank Statement" in p2 and "ORDER 5678" in p2
          and p2.index("ORDER 5678") < p2.index("2025-11-14"),
          "p2 head=" + repr(p2[:120]))

    # validate_corpus collects multiple errors on a corrupted outside copy
    bad_dir = temp_root / "bad"
    shutil.copytree(a, bad_dir)
    m = json.loads((bad_dir / "manifest.json").read_text(encoding="utf-8"))
    # duplicate id + wrong truth_rows + bad sha on first doc
    m["documents"][1]["id"] = m["documents"][0]["id"]
    m["documents"][2]["truth_rows"] = 99
    m["documents"][3]["sha256"] = "0" * 64
    (bad_dir / "manifest.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    lab_path = bad_dir / docs["cibc_credit_clean"]["labels"]
    lab = json.loads(lab_path.read_text(encoding="utf-8"))
    lab["rows"][0]["date"] = "not-a-date"
    lab["rows"][1]["amount"] = "12.3"
    lab["rows"][2]["description"] = "X" * 81
    lab["rows"][2]["direction"] = "sideways"
    lab["oracle"] = "wishful"
    lab_path.write_text(json.dumps(lab, indent=2), encoding="utf-8")
    errors = sc.validate_corpus(bad_dir)
    joined = "\n".join(errors)
    expectations = [
        "duplicate", "truth_rows", "sha256", "date", "amount", "80",
        "direction", "oracle",
    ]
    missing = [e for e in expectations if e not in joined.lower()]
    check("validate_corpus collects every error on a corrupted copy", len(errors) >= 8 and not missing,
          f"n={len(errors)} missing={missing}")
    try:
        sc.load_corpus(bad_dir)
        check("load_corpus raises CorpusError", False)
    except sc.CorpusError as exc:
        check("load_corpus raises CorpusError with all errors", len(str(exc).splitlines()) >= 8,
              f"{len(str(exc).splitlines())} lines")

    # repository guard (independent scan, transient scratch excluded)
    transient = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".idea", "_gate_tmp",
                 "_p0_tmp", "node_modules", "target", "dist", "build", ".venv"}
    offenders = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [n for n in dirnames if n not in transient and not n.startswith("pytest-")]
        for fn in filenames:
            if fn == "manifest.json":
                p = Path(dirpath) / fn
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(data, dict) and data.get("corpus_id"):
                    offenders.append(str(p.relative_to(ROOT)))
        if Path(dirpath).name == "labels":
            js = [n for n in filenames if n.endswith(".json")]
            if js:
                offenders.append(f"{Path(dirpath).relative_to(ROOT)}: {js[:3]}")
    check("repository guard: no corpus manifest/labels in the repo outside transient scratch",
          offenders == [], str(offenders[:5]))

    # cleanup check: evaluate one document through the harness and see no scratch left
    import statement_eval as se
    before = set(os.listdir(os.environ.get("TEMP", tempfile.gettempdir())))
    report = se.evaluate_corpus(ca, producer_names=["deterministic"])
    after = set(os.listdir(os.environ.get("TEMP", tempfile.gettempdir())))
    new_dirs = sorted(d for d in after - before if d.startswith("cf_statement_eval_")
                      or d.startswith("statement_corpus_"))
    check("no cf_statement_eval_* or statement_corpus_* temp dirs left after a run",
          new_dirs == [], str(new_dirs))
finally:
    shutil.rmtree(temp_root, ignore_errors=True)

print("CORPUS/HARNESS PROBE RESULTS (rev-slice2)")
print("=" * 78)
for line in OUT:
    print(line)
print("=" * 78)
print(f"FAILS={len(FAILS)} :: {FAILS}")
sys.exit(0 if not FAILS else 1)
