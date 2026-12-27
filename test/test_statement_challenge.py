"""Local AI Slice 3a: the challenge corpus, the census pre-screen and the
model decision block on the fake runtime.

Covers ``statement_challenge.py`` (6 documents / 26 truth rows / 1 expected
abstain / all layouts the pre-model chain abstains on / two generations
byte-identical / pinned title-header-counts and row texts / the census and
description rules), the harness's ``--validate-corpus`` census comparison
(16/16, 6/6, text-less, mismatch -> exit 2 and an inconclusive block), the
fake-runtime challenge run (``model`` block evaluated true, decisive false,
status pass, pass true, census 6/6, value 5/5/5/5/0, bar.pass null with the
challenge reason; 26/26; Ready 12 / Unverified 14 / Cannot post 0; auto
abstains on all six; model_only 26/26; one child per producer, sequential),
the scripted failing modes (digit, malformed, sloppy, omitted, wrong amount on
a card and on a balance-chain document, slow, hog, crash, over-cap), the
inconclusive cases (census disagreement, non-synthetic without auto, empty
``auto_abstained_expected_rows_docs``) and the 16-document regression
(bar.pass true, model.evaluated false, model rows identical to auto where auto
resolves, baseline unchanged).
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import pdfplumber
import positional_extract as pe
import statement_eval
from model_extract import census_candidates
from statement_challenge import (
    CHALLENGE_CORPUS_ID,
    CHALLENGE_SPECS,
    generate_challenge_corpus,
)
from statement_corpus import (
    bank_truth,
    corpus_digest,
    generate_corpus,
    generate_synthetic_corpus,
    load_corpus,
    make_spec,
    validate_corpus,
)
from worksheet import (
    NEEDS_CHECK,
    POSSIBLE_MATCH,
    READY,
    UNVERIFIED,
)

FAKE = Path(__file__).resolve().parent / "fake_model_runtime.py"
REPO_ROOT = Path(__file__).resolve().parent.parent

CHALLENGE_DOC_IDS = [
    "challenge_headerless_bank",
    "challenge_headerless_card",
    "challenge_odd_headers",
    "challenge_wrapped_card",
    "challenge_cr_dr_bank",
    "challenge_expected_abstain",
]

#: The exact extracted lines of each challenge document (pinned title/header
#: line counts and row texts).
EXPECTED_LINES = {
    "challenge_headerless_bank": [
        "NORTHBANK",
        "Statement of account",
        "Chequing account",
        "Opening balance as of 2025-11-01 1,000.00",
        "03/11/2025 COFFEE SHOP 20.00 980.00",
        "05/11/2025 GROCERY STORE 45.00 935.00",
        "07/11/2025 PAYROLL DEPOSIT 30.00 965.00",
        "10/11/2025 TRANSIT PASS 15.00 950.00",
        "12/11/2025 BOOK STORE 25.00 925.00",
        "14/11/2025 REFUND 40.00 965.00",
        "Closing balance 965.00",
    ],
    "challenge_headerless_card": [
        "CIBC Credit Card",
        "Statement",
        "2025-11-05 COFFEE SHOP 20.00",
        "2025-11-08 GROCERY STORE 45.00",
        "2025-11-10 FARM MARKET 10.00",
        "2025-11-12 TRANSIT PASS 30.00",
        "2025-11-15 BOOK STORE 15.00",
        "Payment due date 2025-12-01 Minimum payment 25.00",
    ],
    "challenge_odd_headers": [
        "NORTHBANK",
        "Account activity",
        "When Narrative Ref Money Running",
        "Opening balance 1,000.00",
        "2025-11-03 COFFEE SHOP REF1042 20.00 980.00",
        "2025-11-05 GROCERY STORE REF1043 45.00 935.00",
        "2025-11-07 PAYROLL DEPOSIT REF1044 30.00 965.00",
        "2025-11-10 TRANSIT PASS REF1045 15.00 950.00",
        "2025-11-12 BOOK STORE REF1046 25.00 925.00",
        "2025-11-14 REFUND REF1047 40.00 965.00",
        "Closing balance 965.00",
    ],
    "challenge_wrapped_card": [
        "Credit Card",
        "Statement",
        "2025-11-05 AMAZON 20.00",
        "ORDER 5678",
        "2025-11-08 COFFEE 15.00",
        "SHOP 1234",
        "2025-11-12 TRANSIT 30.00",
        "PASS 4321",
        "2025-11-15 BOOKS 25.00",
        "STORE 8765",
    ],
    "challenge_cr_dr_bank": [
        "NORTHBANK",
        "Statement of account",
        "2025-11-03 COFFEE SHOP 20.00 DR",
        "2025-11-05 REFUND 45.00 CR",
        "2025-11-08 TRANSIT PASS 15.00 DR",
        "2025-11-10 BOOK STORE 30.00 DR",
        "2025-11-12 INTEREST 10.00 CR",
    ],
    "challenge_expected_abstain": [
        "NORTHBANK",
        "Account summary",
        "Your account at a glance",
        "This letter summarises your account for the period.",
        "No transactions are listed in this summary.",
        "Thank you for banking with us.",
    ],
}

#: Truth rows per challenge document (date, description, amount, direction).
EXPECTED_TRUTH = {
    "challenge_headerless_bank": [
        ("2025-11-03", "COFFEE SHOP", "-20.00", "outflow"),
        ("2025-11-05", "GROCERY STORE", "-45.00", "outflow"),
        ("2025-11-07", "PAYROLL DEPOSIT", "30.00", "inflow"),
        ("2025-11-10", "TRANSIT PASS", "-15.00", "outflow"),
        ("2025-11-12", "BOOK STORE", "-25.00", "outflow"),
        ("2025-11-14", "REFUND", "40.00", "inflow"),
    ],
    "challenge_headerless_card": [
        ("2025-11-05", "COFFEE SHOP", "20.00", "outflow"),
        ("2025-11-08", "GROCERY STORE", "45.00", "outflow"),
        ("2025-11-10", "FARM MARKET", "10.00", "outflow"),
        ("2025-11-12", "TRANSIT PASS", "30.00", "outflow"),
        ("2025-11-15", "BOOK STORE", "15.00", "outflow"),
    ],
    "challenge_odd_headers": [
        ("2025-11-03", "COFFEE SHOP REF1042", "-20.00", "outflow"),
        ("2025-11-05", "GROCERY STORE REF1043", "-45.00", "outflow"),
        ("2025-11-07", "PAYROLL DEPOSIT REF1044", "30.00", "inflow"),
        ("2025-11-10", "TRANSIT PASS REF1045", "-15.00", "outflow"),
        ("2025-11-12", "BOOK STORE REF1046", "-25.00", "outflow"),
        ("2025-11-14", "REFUND REF1047", "40.00", "inflow"),
    ],
    "challenge_wrapped_card": [
        ("2025-11-05", "AMAZON ORDER 5678", "20.00", "outflow"),
        ("2025-11-08", "COFFEE SHOP 1234", "15.00", "outflow"),
        ("2025-11-12", "TRANSIT PASS 4321", "30.00", "outflow"),
        ("2025-11-15", "BOOKS STORE 8765", "25.00", "outflow"),
    ],
    "challenge_cr_dr_bank": [
        ("2025-11-03", "COFFEE SHOP", "-20.00", "outflow"),
        ("2025-11-05", "REFUND", "45.00", "inflow"),
        ("2025-11-08", "TRANSIT PASS", "-15.00", "outflow"),
        ("2025-11-10", "BOOK STORE", "-30.00", "outflow"),
        ("2025-11-12", "INTEREST", "10.00", "inflow"),
    ],
    "challenge_expected_abstain": [],
}

CHALLENGE_BAR_REASON = "the challenge corpus is the model decision set"
CHECK_SLUGS = [
    "silent_wrong_rows", "row_accuracy", "abstention_unexpected",
    "abstention_ok", "failed_expected_abstain", "shortfall", "cannot_post",
    "balance_mismatches", "forbidden_codes", "max_chat_s", "cold_start_s",
    "memory", "value",
]
ALL_STATES = {
    "Ready": 0, "Unverified": 0, "Needs a check": 0, "Cannot post": 0,
    "Already imported": 0, "Possible match": 0,
}
CHALLENGE_STATES = dict(ALL_STATES, **{"Ready": 12, "Unverified": 14})


# ---------------------------------------------------------------------------
# helpers: fake runtime environment and harness invocation
# ---------------------------------------------------------------------------

def _fake_env(tmp_path, monkeypatch, *, mode="normal", runtime=None,
              command_extra=(), log_name="fake.log"):
    """Fake project root + weights/manifest/config outside it; a fake child."""
    fake_root = tmp_path / "fake_project"
    fake_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(statement_eval, "PROJECT_ROOT", fake_root)
    weights = tmp_path / "weights.gguf"
    weights.write_bytes(b"fake model weights " * 64)
    sha = hashlib.sha256(weights.read_bytes()).hexdigest()
    manifest = {
        "id": "fake-model",
        "family": "fake",
        "revision": "fake/model@0000000",
        "quantisation": "Q4_K_M",
        "sha256": sha,
        "size_bytes": weights.stat().st_size,
        "license_spdx": "Apache-2.0",
        "commercial_ok": True,
        "context_tokens": 24096,
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    log = tmp_path / log_name
    command = [
        sys.executable, str(FAKE), "--host", "{host}", "--port", "{port}",
        "--weights", "{weights}", "--mode", mode, "--log", str(log),
    ] + list(command_extra)
    runtime_data = {"command": command}
    if runtime:
        runtime_data.update(runtime)
    data = {
        "enabled": True,
        "runtime": runtime_data,
        "weights": {"path": str(weights), "manifest": str(manifest_path)},
    }
    cfg_path = tmp_path / "local_ai.json"
    cfg_path.write_text(json.dumps(data), encoding="utf-8")
    return SimpleNamespace(
        cfg_path=cfg_path, weights=weights, manifest=manifest_path,
        sha=sha, log=log, fake_root=fake_root)


def _log_events(path):
    if not Path(path).exists():
        return []
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _run_challenge(tmp_path, env, *, producer="auto,model,model_only",
                   capsys=None, report_name="report"):
    json_path = tmp_path / f"{report_name}.json"
    md_path = tmp_path / f"{report_name}.md"
    argv = [
        "--synthetic-challenge", "--producer", producer,
        "--local-ai-config", str(env.cfg_path),
        "--json", str(json_path), "--md", str(md_path),
    ]
    exit_code = statement_eval.main(argv)
    captured = capsys.readouterr() if capsys is not None else None
    report = json.loads(json_path.read_text(encoding="utf-8")) if json_path.exists() else None
    markdown = md_path.read_text(encoding="utf-8") if md_path.exists() else None
    return exit_code, report, markdown, captured


def _run_corpus(tmp_path, env, corpus_root, *, producer="auto,model,model_only",
                capsys=None, report_name="report"):
    json_path = tmp_path / f"{report_name}.json"
    md_path = tmp_path / f"{report_name}.md"
    argv = [
        "--corpus", str(corpus_root), "--producer", producer,
        "--local-ai-config", str(env.cfg_path),
        "--json", str(json_path), "--md", str(md_path),
    ]
    exit_code = statement_eval.main(argv)
    captured = capsys.readouterr() if capsys is not None else None
    report = json.loads(json_path.read_text(encoding="utf-8")) if json_path.exists() else None
    markdown = md_path.read_text(encoding="utf-8") if md_path.exists() else None
    return exit_code, report, markdown, captured


def _checks(block):
    return {check["check"]: check for check in block["checks"]}


def _subset_corpus(tmp_path, doc_ids, name="subset"):
    """A challenge-corpus subset (same corpus id) written into ``tmp_path``."""
    full = tmp_path / "challenge_full"
    if not full.exists():
        generate_challenge_corpus(full)
    target = tmp_path / name
    (target / "documents").mkdir(parents=True, exist_ok=True)
    (target / "labels").mkdir(parents=True, exist_ok=True)
    manifest = json.loads((full / "manifest.json").read_text(encoding="utf-8"))
    docs = [doc for doc in manifest["documents"] if doc["id"] in doc_ids]
    assert [doc["id"] for doc in docs] == list(doc_ids)
    for doc in docs:
        (target / doc["file"]).write_bytes((full / doc["file"]).read_bytes())
        (target / doc["labels"]).write_bytes((full / doc["labels"]).read_bytes())
    manifest["documents"] = docs
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def _non_synthetic_corpus(tmp_path, doc_ids, *, corpus_id, source=None):
    """A one/multi-doc corpus marked non-synthetic (a stand-in real corpus)."""
    if source is None:
        source = tmp_path / "challenge_full"
        if not source.exists():
            generate_challenge_corpus(source)
        target = tmp_path / corpus_id
    else:
        target = tmp_path / corpus_id
    source_manifest = json.loads(
        (Path(source) / "manifest.json").read_text(encoding="utf-8"))
    (target / "documents").mkdir(parents=True, exist_ok=True)
    (target / "labels").mkdir(parents=True, exist_ok=True)
    docs = [doc for doc in source_manifest["documents"] if doc["id"] in doc_ids]
    assert [doc["id"] for doc in docs] == list(doc_ids)
    for doc in docs:
        (target / doc["file"]).write_bytes((Path(source) / doc["file"]).read_bytes())
        (target / doc["labels"]).write_bytes((Path(source) / doc["labels"]).read_bytes())
        doc = dict(doc, synthetic=False)
    manifest_docs = [
        dict(doc, synthetic=False)
        for doc in source_manifest["documents"] if doc["id"] in doc_ids
    ]
    manifest = {
        "schema_version": 1,
        "corpus_id": corpus_id,
        "documents": manifest_docs,
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def _overcap_corpus(tmp_path):
    """A separate one-document over-cap labelled fixture (155 rows + title)."""
    rows = []
    body = []
    row_texts = []
    start = date(2025, 1, 1)
    for index in range(155):
        day = (start + timedelta(days=index)).isoformat()
        description = f"ROW {index:03d}"
        body.append({"date": day, "description": description, "amount": "1.00"})
        row_texts.append(f"{day} {description} 1.00")
        rows.append(bank_truth(day, description, "-1.00", None, "outflow"))
    spec = make_spec(
        id="overcap_rows", layout="headerless", bank=None,
        statement_type="bank", title=("Overcap Bank",), header=(),
        body=(tuple(body),), row_texts=tuple(row_texts), rows=tuple(rows),
        oracle="none",
    )
    root = tmp_path / "overcap_corpus"
    generate_corpus(root, [spec], "overcap_fixture_v1")
    return root


# ===========================================================================
# challenge corpus contract
# ===========================================================================

class TestChallengeCorpus:
    def test_schema_counts_and_determinism(self, tmp_path):
        first = tmp_path / "first"
        second = tmp_path / "second"
        corpus = generate_challenge_corpus(first)
        again = generate_challenge_corpus(second)
        assert corpus.id == again.id == CHALLENGE_CORPUS_ID
        assert validate_corpus(first) == []
        assert [doc.id for doc in corpus.documents] == CHALLENGE_DOC_IDS
        assert len(corpus.documents) == 6
        assert sum(doc.truth_rows for doc in corpus.documents) == 26
        assert sum(len(doc.labels.rows) for doc in corpus.documents) == 26
        expected_rows = [doc for doc in corpus.documents
                         if doc.expected_outcome == "rows"]
        expected_abstain = [doc for doc in corpus.documents
                            if doc.expected_outcome == "abstain"]
        assert [doc.id for doc in expected_rows] == CHALLENGE_DOC_IDS[:5]
        assert [doc.id for doc in expected_abstain] == ["challenge_expected_abstain"]
        # expected_abstain_docs is derived from expected_outcome, not a field.
        manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
        assert "expected_abstain_docs" not in manifest
        assert all("expected_abstain_docs" not in doc for doc in manifest["documents"])
        for doc in corpus.documents:
            assert doc.expected_outcome in ("rows", "abstain")
            assert doc.labels.expected_candidates == len(doc.labels.rows), doc.id
            assert doc.synthetic is True
            assert doc.labels.oracle == doc.labels.oracle
        # Every generated file is byte-identical between two generations.
        first_files = sorted(
            path.relative_to(first).as_posix()
            for path in first.rglob("*") if path.is_file())
        second_files = sorted(
            path.relative_to(second).as_posix()
            for path in second.rglob("*") if path.is_file())
        assert first_files == second_files
        assert len(first_files) == 1 + 6 + 6
        for relative in first_files:
            assert (first / relative).read_bytes() == (second / relative).read_bytes(), relative
        assert corpus_digest(first) == corpus_digest(second) == corpus.digest

    def test_pinned_lines_title_header_counts_and_row_texts(self, tmp_path):
        root = tmp_path / "lines"
        corpus = generate_challenge_corpus(root)
        for doc in corpus.documents:
            with pdfplumber.open(root / doc.file) as pdf:
                lines = [
                    line.strip()
                    for page in pdf.pages
                    for line in (page.extract_text() or "").splitlines()
                    if line.strip()
                ]
            assert lines == EXPECTED_LINES[doc.id], doc.id
        # Title/header counts pinned by D12/Component 5.
        assert EXPECTED_LINES["challenge_headerless_bank"][:3] == [
            "NORTHBANK", "Statement of account", "Chequing account"]
        assert EXPECTED_LINES["challenge_headerless_bank"][3] == (
            "Opening balance as of 2025-11-01 1,000.00")
        assert EXPECTED_LINES["challenge_headerless_card"][:2] == [
            "CIBC Credit Card", "Statement"]
        assert EXPECTED_LINES["challenge_headerless_card"][-1] == (
            "Payment due date 2025-12-01 Minimum payment 25.00")
        assert EXPECTED_LINES["challenge_odd_headers"][:3] == [
            "NORTHBANK", "Account activity", "When Narrative Ref Money Running"]
        assert EXPECTED_LINES["challenge_wrapped_card"][:2] == [
            "Credit Card", "Statement"]
        assert EXPECTED_LINES["challenge_cr_dr_bank"][:2] == [
            "NORTHBANK", "Statement of account"]
        assert EXPECTED_LINES["challenge_expected_abstain"][:3] == [
            "NORTHBANK", "Account summary", "Your account at a glance"]
        assert len(EXPECTED_LINES["challenge_expected_abstain"]) == 6

    def test_truth_labels_and_operational_fields(self, tmp_path):
        root = tmp_path / "truth"
        corpus = generate_challenge_corpus(root)
        by_id = {doc.id: doc for doc in corpus.documents}
        for doc in corpus.documents:
            expected = EXPECTED_TRUTH[doc.id]
            assert len(doc.labels.rows) == len(expected)
            for index, (row, (day, description, amount, direction)) in enumerate(
                    zip(doc.labels.rows, expected)):
                assert row.index == index
                assert row.date == day
                assert row.description == description
                assert str(row.amount) == amount
                assert row.direction == direction
                if doc.statement_type == "credit_card":
                    assert row.contra_account == "Credit Card"
                else:
                    assert row.contra_account == "Checking Account"
        # Oracle and balance fields.
        bank = by_id["challenge_headerless_bank"]
        assert bank.labels.oracle == "balance_chain"
        assert str(bank.labels.opening_balance) == "1000.00"
        assert str(bank.labels.closing_balance) == "965.00"
        odd = by_id["challenge_odd_headers"]
        assert odd.labels.oracle == "balance_chain"
        assert str(odd.labels.opening_balance) == "1000.00"
        assert str(odd.labels.closing_balance) == "965.00"
        for doc_id in ("challenge_headerless_card", "challenge_wrapped_card",
                       "challenge_cr_dr_bank", "challenge_expected_abstain"):
            assert by_id[doc_id].labels.oracle == "none", doc_id
        # The challenge's own tags.
        assert bank.tags == ["challenge", "headerless", "balance_chain"]
        assert by_id["challenge_odd_headers"].tags == [
            "challenge", "odd_headers", "balance_chain"]
        assert by_id["challenge_wrapped_card"].tags == [
            "challenge", "wrapped", "credit_card"]
        assert by_id["challenge_cr_dr_bank"].tags == [
            "challenge", "cr_dr", "no_balance"]
        assert by_id["challenge_expected_abstain"].tags == [
            "challenge", "abstain"]
        assert len(CHALLENGE_SPECS) == 6

    def test_census_candidates_match_the_labels_six_of_six(self, tmp_path):
        root = tmp_path / "census"
        corpus = generate_challenge_corpus(root)
        total = 0
        for doc in corpus.documents:
            lines = pe.read_document_lines(root / doc.file)
            app = census_candidates(lines)
            assert app == doc.labels.expected_candidates, doc.id
            total += app
        assert total == 26
        # Dated summary lines are excluded by their phrases; the odd header and
        # the continuation lines carry no date+money line.
        bank_lines = pe.read_document_lines(
            root / "documents" / "challenge_headerless_bank.pdf")
        texts = [line["text"] for line in bank_lines]
        assert "Opening balance as of 2025-11-01 1,000.00" in texts
        assert census_candidates([{"words": [
            {"text": "Opening"}, {"text": "balance"}, {"text": "as"},
            {"text": "of"}, {"text": "2025-11-01"}, {"text": "1,000.00"}]}]) == 0
        card_lines = pe.read_document_lines(
            root / "documents" / "challenge_headerless_card.pdf")
        assert "Payment due date 2025-12-01 Minimum payment 25.00" in [
            line["text"] for line in card_lines]
        assert census_candidates([{"words": [
            {"text": "Payment"}, {"text": "due"}, {"text": "date"},
            {"text": "2025-12-01"}, {"text": "Minimum"},
            {"text": "payment"}, {"text": "25.00"}]}]) == 0

    def test_descriptions_follow_the_app_derived_rule(self, tmp_path):
        root = tmp_path / "descriptions"
        corpus = generate_challenge_corpus(root)
        by_id = {doc.id: doc for doc in corpus.documents}
        # Reference column inside the description span (odd_headers).
        assert [row.description for row in by_id["challenge_odd_headers"].labels.rows] == [
            "COFFEE SHOP REF1042", "GROCERY STORE REF1043",
            "PAYROLL DEPOSIT REF1044", "TRANSIT PASS REF1045",
            "BOOK STORE REF1046", "REFUND REF1047"]
        # Wrapped descriptions join the continuation words in source order.
        assert [row.description for row in by_id["challenge_wrapped_card"].labels.rows] == [
            "AMAZON ORDER 5678", "COFFEE SHOP 1234",
            "TRANSIT PASS 4321", "BOOKS STORE 8765"]
        # CR/DR markers are not part of the description.
        assert [row.description for row in by_id["challenge_cr_dr_bank"].labels.rows] == [
            "COFFEE SHOP", "REFUND", "TRANSIT PASS", "BOOK STORE", "INTEREST"]

    def test_auto_abstains_on_all_six_challenge_documents(self, tmp_path):
        corpus = generate_challenge_corpus(tmp_path / "auto_abstain")
        report = statement_eval.evaluate_corpus(corpus, ["auto"])
        documents = report["producers"]["auto"]["documents"]
        assert list(documents) == CHALLENGE_DOC_IDS
        for doc_id, result in documents.items():
            assert result["outcome"] == "abstained", doc_id
            assert result["failure_code"] == "LAYOUT_UNRESOLVED", doc_id
            assert result["codes"] == {"LAYOUT_UNRESOLVED": 1}, doc_id
            assert result["extracted_rows"] == 0, doc_id
            assert result["state_counts"] == ALL_STATES, doc_id
        summary = report["producers"]["auto"]["summary"]
        assert summary["attempted_docs"] == 0
        assert summary["abstained_docs"] == 6
        assert summary["expected_abstain_docs"] == 1
        assert summary["abstention_ok"] == 1
        assert summary["abstention_unexpected"] == 5
        assert summary["abstention_missing"] == 0


# ===========================================================================
# fake-runtime challenge run: the model block
# ===========================================================================

class TestFakeChallengeRun:
    def test_fake_challenge_run_passes_with_the_expected_numbers(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        exit_code, report, markdown, captured = _run_challenge(
            tmp_path, env, capsys=capsys)
        assert exit_code == 0, captured.err
        assert report["schema_version"] == 1
        assert report["evaluator"] == "statement_eval/1"
        assert report["corpus"]["id"] == CHALLENGE_CORPUS_ID
        assert list(report["producers"]) == ["auto", "model", "model_only"]
        by_id = {doc["id"]: doc for doc in report["corpus"]["documents"]}
        assert list(by_id) == CHALLENGE_DOC_IDS

        # --- bar: overridden on the challenge corpus ----------------------
        bar = report["bar"]
        assert bar == {
            "applies_to": ["template", "positional", "auto"],
            "thresholds": statement_eval.BAR_THRESHOLDS,
            "producers": {},
            "pass": None,
            "reason": CHALLENGE_BAR_REASON,
        }
        assert "the challenge corpus is the model decision set" in markdown
        assert "Overall bar pass: `null`" not in markdown

        # --- per-producer outcomes ---------------------------------------
        auto_docs = report["producers"]["auto"]["documents"]
        for doc_id in CHALLENGE_DOC_IDS:
            assert auto_docs[doc_id]["outcome"] == "abstained", doc_id
            assert auto_docs[doc_id]["failure_code"] == "LAYOUT_UNRESOLVED", doc_id
        model_docs = report["producers"]["model"]["documents"]
        expected_per_doc = {
            "challenge_headerless_bank": (6, 6, 6, 6, READY, 6, "balance_chain"),
            "challenge_headerless_card": (5, 5, 5, 5, UNVERIFIED, 5, "none"),
            "challenge_odd_headers": (6, 6, 6, 6, READY, 6, "balance_chain"),
            "challenge_wrapped_card": (4, 4, 4, 4, UNVERIFIED, 4, "none"),
            "challenge_cr_dr_bank": (5, 5, 5, 5, UNVERIFIED, 5, "none"),
        }
        for doc_id, (labels, extracted, paired, correct, state, state_count,
                     oracle) in expected_per_doc.items():
            result = model_docs[doc_id]
            assert result["outcome"] == "rows", doc_id
            assert result["failure_code"] is None, doc_id
            assert result["producer"] == "model", doc_id
            assert result["label_rows"] == labels, doc_id
            assert result["extracted_rows"] == extracted, doc_id
            assert result["paired"] == paired, doc_id
            assert result["correct_rows"] == correct, doc_id
            assert result["row_accuracy"] == 1.0, doc_id
            assert result["recall"] == 1.0, doc_id
            assert result["precision"] == 1.0, doc_id
            assert result["silent_wrong_rows"] == 0, doc_id
            assert result["state_counts"] == dict(ALL_STATES, **{state: state_count}), doc_id
            assert result["oracle_reported"] == oracle, doc_id
            assert result["oracle_expected"] == oracle, doc_id
            assert result["codes"] == {}, doc_id
            assert result["census"] == {
                "expected": labels, "reported": labels,
                "rows_parsed": labels, "shortfall": 0, "status": "ok"}, doc_id
            assert result["balance_mismatches"] == 0, doc_id
            assert result["lines_skipped"] == 0, doc_id
        abstain = model_docs["challenge_expected_abstain"]
        assert abstain["outcome"] == "abstained"
        assert abstain["failure_code"] == "MODEL_UNRESOLVED"
        assert abstain["codes"] == {"MODEL_UNRESOLVED": 1}
        assert abstain["extracted_rows"] == 0
        assert abstain["producer"] == "model"
        assert abstain["state_counts"] == ALL_STATES

        model_summary = report["producers"]["model"]["summary"]
        assert model_summary["documents"] == 6
        assert model_summary["attempted_docs"] == 5
        assert model_summary["abstained_docs"] == 1
        assert model_summary["expected_abstain_docs"] == 1
        assert model_summary["expected_rows_docs"] == 5
        assert model_summary["label_rows"] == 26
        assert model_summary["extracted_rows"] == 26
        assert model_summary["paired"] == 26
        assert model_summary["correct_rows"] == 26
        assert model_summary["recall"] == 1.0
        assert model_summary["precision"] == 1.0
        assert model_summary["row_accuracy"] == 1.0
        assert model_summary["silent_wrong_rows"] == 0
        assert model_summary["silent_wrong_docs"] == 0
        assert model_summary["flagged_wrong_rows"] == 0
        assert model_summary["abstention_ok"] == 1
        assert model_summary["abstention_unexpected"] == 0
        assert model_summary["abstention_missing"] == 0
        assert model_summary["state_counts"] == CHALLENGE_STATES
        assert model_summary["failure_counts"] == {"MODEL_UNRESOLVED": 1}

        model_only = report["producers"]["model_only"]
        assert model_only["summary"]["correct_rows"] == 26
        assert model_only["summary"]["label_rows"] == 26
        assert model_only["summary"]["paired"] == 26
        assert model_only["summary"]["row_accuracy"] == 1.0
        assert model_only["summary"]["state_counts"] == CHALLENGE_STATES
        only_docs = model_only["documents"]
        for doc_id in CHALLENGE_DOC_IDS[:5]:
            assert only_docs[doc_id]["outcome"] == "rows", doc_id
            assert only_docs[doc_id]["correct_rows"] == len(EXPECTED_TRUTH[doc_id])
            assert only_docs[doc_id]["producer"] == "model", doc_id
        assert only_docs["challenge_expected_abstain"]["failure_code"] == "MODEL_UNRESOLVED"

        # --- the model decision block -------------------------------------
        block = report["model"]
        assert list(block) == [
            "evaluated", "decisive", "corpus_id", "model", "census", "checks",
            "latency", "memory", "value", "reported", "status", "reason",
            "pass"]
        assert block["evaluated"] is True
        assert block["decisive"] is False
        assert block["corpus_id"] == CHALLENGE_CORPUS_ID
        assert block["model"] == {
            "id": "fake-model", "manifest_sha256": env.sha,
            "prompt_version": "2"}
        assert block["census"] == {"checked": 6, "ok": 6, "mismatched": 0}
        assert block["status"] == "pass"
        assert block["pass"] is True
        assert block["reason"] is None
        assert [check["check"] for check in block["checks"]] == CHECK_SLUGS
        checks = _checks(block)
        for slug in CHECK_SLUGS:
            assert set(checks[slug]) == {"check", "value", "threshold", "pass"}
            assert checks[slug]["pass"] is True, (slug, checks[slug])
        assert checks["silent_wrong_rows"]["value"] == 0
        assert checks["row_accuracy"]["value"] == 1.0
        assert checks["row_accuracy"]["threshold"] == 0.95
        assert checks["abstention_unexpected"]["value"] == 0
        assert checks["abstention_ok"]["value"] == 1
        assert checks["abstention_ok"]["threshold"] == 1
        assert checks["failed_expected_abstain"]["value"] == 0
        assert checks["shortfall"]["value"] == {"total": 0, "balance_chain": 0}
        assert checks["shortfall"]["threshold"] == {"budget": 0, "balance_chain": 0}
        assert checks["cannot_post"]["value"] == 0
        assert checks["balance_mismatches"]["value"] == 0
        assert checks["forbidden_codes"]["value"] == []
        assert checks["forbidden_codes"]["threshold"] == [
            "ORACLE_MISMATCH", "CURRENCY_MISMATCH", "PARSE_ERROR"]
        assert checks["max_chat_s"]["threshold"] == 120
        assert 0 < checks["max_chat_s"]["value"] <= 120
        assert checks["cold_start_s"]["threshold"] == 90
        assert 0 < checks["cold_start_s"]["value"] <= 90
        assert checks["memory"]["value"]["memory_kills"] == 0
        assert checks["memory"]["threshold"] == {
            "ceiling_mb": 8192, "memory_kills": 0}
        assert 0 < checks["memory"]["value"]["peak_total_mb"] <= 8192
        assert checks["value"]["value"] == {
            "expected_rows_docs": 5,
            "expected_rows_docs_resolved": 5,
            "auto_abstained_expected_rows_docs": 5,
            "model_resolved_docs": 5,
        }
        assert block["value"] == {
            "expected_rows_docs": 5,
            "expected_rows_docs_resolved": 5,
            "auto_abstained_expected_rows_docs": 5,
            "model_resolved_docs": 5,
            "partial_geometry_docs": 0,
        }
        latency = block["latency"]
        assert set(latency) == {
            "median_chat_s", "max_chat_s", "budget_s", "cold_start_s"}
        assert latency["budget_s"] == 120
        assert latency["median_chat_s"] > 0
        assert latency["max_chat_s"] >= latency["median_chat_s"]
        assert latency["cold_start_s"] == checks["cold_start_s"]["value"]
        memory = block["memory"]
        assert set(memory) == {
            "peak_total_mb", "peak_commit_mb", "peak_working_set_mb",
            "ceiling_mb", "interval_s", "gpu_vram"}
        assert memory["ceiling_mb"] == 8192
        assert memory["interval_s"] == 0.2
        assert memory["gpu_vram"] == "not measured"
        assert memory["peak_total_mb"] == checks["memory"]["value"]["peak_total_mb"]
        assert memory["peak_total_mb"] > 0
        assert memory["peak_commit_mb"] > 0
        assert memory["peak_working_set_mb"] > 0
        assert block["reported"] == {
            "silent_wrong_docs": 0, "recall": 1.0, "precision": 1.0,
            "balance_mismatches": 0}

        # --- markdown ------------------------------------------------------
        assert "## Model decision" in markdown
        assert "silent_wrong_rows" in markdown
        assert "shortfall" in markdown
        assert "cold_start_s" in markdown
        assert "peak_total_mb" in markdown
        assert "fake-model" in markdown
        assert env.sha in markdown
        assert CHALLENGE_CORPUS_ID in markdown
        assert "decisive" in markdown.lower()
        assert "challenge_expected_abstain" in markdown
        assert "census" in markdown.lower()

        # --- one child per producer, sequential, one request per document --
        events = _log_events(env.log)
        relevant = [event["event"] for event in events
                    if event["event"] in ("serve", "chat")]
        assert relevant == (
            ["serve"] + ["chat"] * 6 + ["serve"] + ["chat"] * 6), relevant
        chats = [event for event in events if event["event"] == "chat"]
        assert all(event["lines"] <= 150 for event in chats)
        assert all(event["prompt_chars"] <= 60000 for event in chats)

    def test_challenge_validate_corpus_reports_census_six_of_six(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        exit_code = statement_eval.main([
            "--synthetic-challenge", "--validate-corpus"])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        assert "Corpus valid: cognifinance_statements_challenge_v1" in captured.out
        assert "6 documents" in captured.out
        for doc_id in CHALLENGE_DOC_IDS:
            expected = len(EXPECTED_TRUTH[doc_id])
            assert f"{doc_id}: app={expected} expected={expected} ok" in captured.out
        assert "census 6/6 ok" in captured.out

    def test_challenge_run_without_auto_leaves_auto_value_fields_null(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        exit_code, report, _markdown, captured = _run_challenge(
            tmp_path, env, producer="model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        assert block["evaluated"] is True
        assert block["value"] == {
            "expected_rows_docs": 5,
            "expected_rows_docs_resolved": 5,
            "auto_abstained_expected_rows_docs": None,
            "model_resolved_docs": None,
            "partial_geometry_docs": None,
        }
        assert block["status"] == "pass"
        assert block["pass"] is True
        assert block["reason"] is None
        checks = _checks(block)
        assert checks["value"]["pass"] is True
        assert "auto" not in report["producers"]
        # No auto producer: the bar override still applies on the challenge.
        assert report["bar"]["pass"] is None
        assert report["bar"]["producers"] == {}


# ===========================================================================
# scripted failing modes
# ===========================================================================

class TestFailingModes:
    def test_digit_reply_gives_model_output_and_fails_the_criterion(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="digit")
        exit_code, report, markdown, captured = _run_challenge(
            tmp_path, env, capsys=capsys)
        assert exit_code == 0, captured.err
        model_docs = report["producers"]["model"]["documents"]
        for doc_id in CHALLENGE_DOC_IDS:
            assert model_docs[doc_id]["outcome"] == "abstained", doc_id
            assert model_docs[doc_id]["failure_code"] == "MODEL_OUTPUT", doc_id
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        assert block["reason"] is None
        assert checks["silent_wrong_rows"]["pass"] is True
        assert checks["abstention_unexpected"]["value"] == 5
        assert checks["abstention_unexpected"]["pass"] is False
        assert checks["failed_expected_abstain"]["value"] == 1
        assert checks["failed_expected_abstain"]["pass"] is False
        # The expected-abstain document ended as an abstention (counts toward
        # abstention_ok) but with a MODEL_* failure other than MODEL_UNRESOLVED,
        # so failed_expected_abstain is the check that fails it.
        assert checks["abstention_ok"]["value"] == 1
        assert checks["abstention_ok"]["pass"] is True
        assert checks["value"]["pass"] is False
        assert checks["shortfall"]["value"]["total"] == 26
        assert checks["shortfall"]["pass"] is False
        # One retry per document, for both model producers: 6 documents x 2
        # attempts x 2 producers (model + model_only).
        chats = [event for event in _log_events(env.log)
                 if event["event"] == "chat"]
        assert len(chats) == 24
        assert all(event["mode"] == "digit" for event in chats)
        # The failing document carries the one user-visible MODEL_OUTPUT
        # message; the block stays statement-free.
        assert "MODEL_OUTPUT" in markdown
        assert "The local model's answer could not be used." not in markdown

    def test_malformed_json_after_retry_gives_model_output(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="malformed")
        exit_code, report, _markdown, captured = _run_challenge(
            tmp_path, env, capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        assert block["status"] == "fail"
        assert block["pass"] is False
        model_docs = report["producers"]["model"]["documents"]
        assert model_docs["challenge_headerless_bank"]["failure_code"] == "MODEL_OUTPUT"
        assert _checks(block)["abstention_unexpected"]["value"] == 5
        chats = [event for event in _log_events(env.log)
                 if event["event"] == "chat"]
        assert len(chats) == 24

    def test_sloppy_entry_shows_model_row_invalid_and_shortfall(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="sloppy")
        exit_code, report, _markdown, captured = _run_challenge(
            tmp_path, env, capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        assert checks["shortfall"]["pass"] is False
        assert checks["shortfall"]["value"]["total"] > 0
        assert checks["balance_mismatches"]["pass"] is False
        assert checks["silent_wrong_rows"]["value"] == 0
        assert checks["abstention_unexpected"]["pass"] is True
        assert checks["abstention_ok"]["value"] == 1
        assert checks["failed_expected_abstain"]["value"] == 0

        model_docs = report["producers"]["model"]["documents"]
        bank = model_docs["challenge_headerless_bank"]
        # The first row's entry was dropped as MODEL_ROW_INVALID: 5 of 6 rows
        # are extracted and the census shortfall is visible; the next row's
        # delta no longer matches, so it is a Needs a check row.
        assert bank["outcome"] == "rows"
        assert bank["extracted_rows"] == 5
        assert bank["paired"] == 5
        assert bank["correct_rows"] == 4
        assert bank["silent_wrong_rows"] == 0
        assert bank["flagged_wrong_rows"] == 1
        assert bank["state_counts"]["Needs a check"] == 1
        assert bank["state_counts"]["Ready"] == 4
        assert bank["balance_mismatches"] == 1
        assert bank["census"]["shortfall"] == 1
        assert bank["lines_skipped"] == 1
        # The closed missed-row cause taxonomy has no model-specific cause and
        # summarize_documents is unchanged: the MODEL_ROW_INVALID skipped line
        # maps to UNMATCHED_LINES; the MISSED_ROW code and the shortfall are
        # the evidence of the dropped entry.
        assert bank["causes"] == {"UNMATCHED_LINES": 1}
        assert bank["codes"]["MISSED_ROW"] == 1
        assert bank["codes"]["AMOUNT_SIGN"] == 1
        # The card doc lost its first row too: shortfall 1, no silent wrong.
        card = model_docs["challenge_headerless_card"]
        assert card["extracted_rows"] == 4
        assert card["census"]["shortfall"] == 1
        assert card["silent_wrong_rows"] == 0
        # The wrapped card lost its first row (AMAZON) and its continuation
        # line was dropped as a continuation before any row: 3 of 4 rows.
        wrapped = model_docs["challenge_wrapped_card"]
        assert wrapped["extracted_rows"] == 3
        assert wrapped["census"]["shortfall"] == 1
        assert wrapped["lines_skipped"] == 2

    def test_omitted_row_shows_shortfall_over_budget(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="omitted")
        exit_code, report, _markdown, captured = _run_challenge(
            tmp_path, env, capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        assert checks["shortfall"]["pass"] is False
        # One row omitted in each expected-rows document: total 5; the two
        # balance-chain documents are among them, so the balance-chain maximum
        # is 1 (the check requires 0 on every balance-chain document).
        assert checks["shortfall"]["value"] == {"total": 5, "balance_chain": 1}
        assert checks["abstention_unexpected"]["pass"] is True
        assert checks["silent_wrong_rows"]["pass"] is True
        # 21 of 26 label rows are extracted and correct (5 missing rows):
        # below 0.95, so the omitted row fails row_accuracy as well as the
        # shortfall check.
        assert checks["row_accuracy"]["value"] == 0.808
        assert checks["row_accuracy"]["pass"] is False
        assert checks["value"]["pass"] is True
        model_docs = report["producers"]["model"]["documents"]
        assert model_docs["challenge_headerless_bank"]["extracted_rows"] == 5
        assert model_docs["challenge_headerless_bank"]["census"]["shortfall"] == 1
        assert model_docs["challenge_headerless_bank"]["balance_mismatches"] == 0
        assert model_docs["challenge_wrapped_card"]["extracted_rows"] == 3
        assert model_docs["challenge_wrapped_card"]["census"]["shortfall"] == 1
        assert model_docs["challenge_expected_abstain"]["failure_code"] == "MODEL_UNRESOLVED"

    def test_wrong_amount_on_a_card_doc_is_silent_wrong(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="wrong_amount")
        corpus = _subset_corpus(tmp_path, ["challenge_headerless_card"],
                                name="wrong_card")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="auto,model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        doc = report["producers"]["model"]["documents"]["challenge_headerless_card"]
        # The dated payment-due summary line was mis-selected as an extra row
        # (date 2025-12-01, description "Minimum payment", amount 25.00): a
        # default-postable Unverified extra row, i.e. a silent-wrong row.
        assert doc["outcome"] == "rows"
        assert doc["extracted_rows"] == 6
        assert doc["paired"] == 5
        assert doc["extra"] == 1
        assert doc["correct_rows"] == 5
        assert doc["silent_wrong_rows"] == 1
        assert doc["state_counts"]["Unverified"] == 6
        assert checks["silent_wrong_rows"]["value"] == 1
        assert checks["silent_wrong_rows"]["pass"] is False
        assert checks["row_accuracy"]["pass"] is True
        assert checks["balance_mismatches"]["pass"] is True
        assert block["reported"]["silent_wrong_docs"] == 1
        assert block["value"]["expected_rows_docs"] == 1
        assert block["value"]["expected_rows_docs_resolved"] == 1

    def test_wrong_amount_on_a_balance_chain_doc_is_a_balance_mismatch(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="wrong_amount")
        corpus = _subset_corpus(tmp_path, ["challenge_headerless_bank"],
                                name="wrong_chain")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="auto,model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        doc = report["producers"]["model"]["documents"]["challenge_headerless_bank"]
        # Swapping the A and B roles makes the amount the printed balance:
        # the first row's delta still matches, the next five do not -> the
        # rows are Needs a check and the balance-chain mismatch count is 5.
        assert doc["outcome"] == "rows"
        assert doc["extracted_rows"] == 6
        assert doc["state_counts"]["Needs a check"] == 5
        assert doc["state_counts"]["Ready"] == 1
        assert doc["balance_mismatches"] == 5
        assert doc["silent_wrong_rows"] == 1
        assert checks["balance_mismatches"]["value"] == 5
        assert checks["balance_mismatches"]["pass"] is False
        assert checks["silent_wrong_rows"]["pass"] is False
        assert checks["shortfall"]["pass"] is True
        assert block["reported"]["balance_mismatches"] == 5

    def test_slow_runtime_times_out_and_fails(self, tmp_path, monkeypatch,
                                              capsys):
        env = _fake_env(
            tmp_path, monkeypatch, mode="slow",
            command_extra=["--delay", "30"],
            runtime={"request_timeout_s": 1})
        corpus = _subset_corpus(tmp_path, ["challenge_headerless_bank"],
                                name="slow_one")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        doc = report["producers"]["model"]["documents"]["challenge_headerless_bank"]
        assert doc["outcome"] == "abstained"
        assert doc["failure_code"] == "MODEL_TIMEOUT"
        assert checks["abstention_unexpected"]["value"] == 1
        assert checks["abstention_unexpected"]["pass"] is False
        assert checks["value"]["pass"] is False
        assert checks["silent_wrong_rows"]["pass"] is True
        # The single request timer is the latency evidence: the timeout chat_s
        # is counted for the expected-rows document that sent the request.
        assert 0.8 <= block["latency"]["max_chat_s"] < 20.0
        assert checks["max_chat_s"]["pass"] is True
        assert checks["memory"]["value"]["memory_kills"] == 0
        assert checks["memory"]["pass"] is True

    def test_hog_runtime_hits_the_memory_ceiling_and_fails(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(
            tmp_path, monkeypatch, mode="hog",
            command_extra=["--hog-mb", "900", "--hog-chunk-mb", "20"],
            runtime={"memory_ceiling_mb": 500})
        corpus = _subset_corpus(tmp_path, ["challenge_headerless_bank"],
                                name="hog_one")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        doc = report["producers"]["model"]["documents"]["challenge_headerless_bank"]
        assert doc["outcome"] == "abstained"
        assert doc["failure_code"] == "MODEL_MEMORY"
        assert checks["memory"]["value"]["memory_kills"] == 1
        # The 0.2 s sampler catches the tree's private commit + working set
        # above the 500 MB ceiling and includes the breach sample in the peak.
        assert checks["memory"]["value"]["peak_total_mb"] > 500
        assert checks["memory"]["pass"] is False
        assert checks["abstention_unexpected"]["pass"] is False
        assert block["memory"]["ceiling_mb"] == 500
        assert block["memory"]["peak_total_mb"] > 500

    def test_crashing_runtime_gives_model_unavailable_and_fails(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="crash")
        corpus = _subset_corpus(tmp_path, ["challenge_headerless_bank"],
                                name="crash_one")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        assert block["pass"] is False
        doc = report["producers"]["model"]["documents"]["challenge_headerless_bank"]
        assert doc["outcome"] == "abstained"
        assert doc["failure_code"] == "MODEL_UNAVAILABLE"
        assert checks["abstention_unexpected"]["pass"] is False
        assert checks["value"]["pass"] is False

    def test_failed_expected_abstain_counts_model_failures_other_than_unresolved(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch, mode="crash")
        corpus = _subset_corpus(tmp_path, ["challenge_expected_abstain"],
                                name="crash_abstain")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="auto,model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["status"] == "fail"
        doc = report["producers"]["model"]["documents"]["challenge_expected_abstain"]
        assert doc["outcome"] == "abstained"
        assert doc["failure_code"] == "MODEL_UNAVAILABLE"
        assert checks["failed_expected_abstain"]["value"] == 1
        assert checks["failed_expected_abstain"]["pass"] is False
        # It still ended as an abstention, so abstention_ok counts it; the
        # failure code is what failed_expected_abstain catches.
        assert checks["abstention_ok"]["value"] == 1
        assert checks["abstention_ok"]["pass"] is True

    def test_overcap_document_abstains_before_any_request_and_fails(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        corpus_root = _overcap_corpus(tmp_path)
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus_root, producer="auto,model", capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        checks = _checks(block)
        assert block["evaluated"] is True
        assert block["decisive"] is False
        assert block["status"] == "fail"
        assert block["pass"] is False
        assert block["census"] == {"checked": 1, "ok": 1, "mismatched": 0}
        doc = report["producers"]["model"]["documents"]["overcap_rows"]
        assert doc["outcome"] == "abstained"
        assert doc["failure_code"] == "MODEL_UNRESOLVED"
        assert doc["extracted_rows"] == 0
        assert checks["abstention_unexpected"]["value"] == 1
        assert checks["abstention_unexpected"]["pass"] is False
        assert checks["value"]["pass"] is False
        assert block["value"]["expected_rows_docs"] == 1
        assert block["value"]["expected_rows_docs_resolved"] == 0
        assert block["value"]["auto_abstained_expected_rows_docs"] == 1
        assert block["value"]["model_resolved_docs"] == 0
        assert checks["shortfall"]["pass"] is False
        # No request and no child: the cap is enforced before sending.
        events = [event["event"] for event in _log_events(env.log)]
        assert "chat" not in events
        assert "serve" not in events


# ===========================================================================
# inconclusive cases, census pre-screen and the 16-document regression
# ===========================================================================

class TestInconclusiveAndPreScreen:
    def test_validate_corpus_synthetic_census_is_sixteen_of_sixteen(self, capsys):
        exit_code = statement_eval.main(["--synthetic", "--validate-corpus"])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        assert "Corpus valid: cognifinance_statements_synthetic_v1" in captured.out
        assert "16 documents" in captured.out
        assert "census 16/16 ok" in captured.out
        for doc_id, expected in (
            ("cibc_credit_clean", 3), ("headerless_ambiguous", 3),
            ("scanned_empty", 0), ("generic_bank_large", 350),
        ):
            assert f"{doc_id}: app={expected} expected={expected} ok" in captured.out

    def test_validate_corpus_census_mismatch_exits_2_and_blocks_inconclusive(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        root = tmp_path / "census_bad"
        generate_challenge_corpus(root)
        labels_path = root / "labels" / "challenge_headerless_bank.json"
        labels = json.loads(labels_path.read_text(encoding="utf-8"))
        labels["expected_candidates"] = 7  # the app census is 6
        labels_path.write_text(
            json.dumps(labels, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        exit_code = statement_eval.main([
            "--corpus", str(root), "--validate-corpus"])
        captured = capsys.readouterr()
        assert exit_code == 2
        combined = captured.out + captured.err
        assert "challenge_headerless_bank: app=6 expected=7 MISMATCH" in combined
        assert "census 5/6 ok" in combined
        # Schema validation still ran first and passed: the valid line is there.
        assert "Corpus valid: cognifinance_statements_challenge_v1" in captured.out

        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, root, capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        assert block["evaluated"] is True
        assert block["decisive"] is False
        assert block["census"] == {"checked": 6, "ok": 5, "mismatched": 1}
        assert block["status"] == "inconclusive"
        assert block["pass"] is None
        assert block["reason"] == (
            "census disagreement — reconcile the label or the predicate "
            "before the decisive run")
        assert block["reason"] is not None

    def test_non_synthetic_run_without_auto_is_inconclusive(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        corpus = _non_synthetic_corpus(
            tmp_path, ["challenge_headerless_bank"],
            corpus_id="real_pending_v1")
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="model,model_only", capsys=capsys)
        assert exit_code == 0, captured.err
        assert "auto" not in report["producers"]
        block = report["model"]
        assert block["evaluated"] is True
        assert block["decisive"] is True
        assert block["census"] == {"checked": 1, "ok": 1, "mismatched": 0}
        assert block["status"] == "inconclusive"
        assert block["pass"] is None
        assert block["reason"] == "auto producer not run"
        assert block["value"] == {
            "expected_rows_docs": 1,
            "expected_rows_docs_resolved": 1,
            "auto_abstained_expected_rows_docs": None,
            "model_resolved_docs": None,
            "partial_geometry_docs": None,
        }
        # On a non-synthetic corpus the bar keeps the unchanged 16-document
        # thresholds and four-key shape; it is reported, not gated.
        bar = report["bar"]
        assert bar == {
            "applies_to": ["template", "positional", "auto"],
            "thresholds": statement_eval.BAR_THRESHOLDS,
            "producers": {},
            "pass": None,
        }
        assert "reason" not in bar

    def test_empty_auto_abstained_set_is_inconclusive(self, tmp_path,
                                                      monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        sixteen = tmp_path / "sixteen"
        if not sixteen.exists():
            generate_synthetic_corpus(sixteen)
        corpus = _non_synthetic_corpus(
            tmp_path, ["generic_bank_columns"],
            corpus_id="real_auto_resolved_v1", source=sixteen)
        exit_code, report, _markdown, captured = _run_corpus(
            tmp_path, env, corpus, producer="auto,model,model_only",
            capsys=capsys)
        assert exit_code == 0, captured.err
        block = report["model"]
        assert block["evaluated"] is True
        assert block["decisive"] is True
        assert block["status"] == "inconclusive"
        assert block["pass"] is None
        assert block["reason"] == (
            "corpus has no geometry-abstained readable document")
        assert block["value"]["auto_abstained_expected_rows_docs"] == 0
        assert block["value"]["model_resolved_docs"] == 0
        auto_doc = report["producers"]["auto"]["documents"]["generic_bank_columns"]
        assert auto_doc["outcome"] == "rows"
        model_doc = report["producers"]["model"]["documents"]["generic_bank_columns"]
        assert model_doc["outcome"] == "rows"

    def test_16_document_regression_keeps_the_bar_and_reports_model_not_evaluated(
            self, tmp_path, monkeypatch, capsys):
        env = _fake_env(tmp_path, monkeypatch)
        json_path = tmp_path / "regression.json"
        md_path = tmp_path / "regression.md"
        exit_code = statement_eval.main([
            "--synthetic", "--producer",
            "deterministic,template,positional,auto,model",
            "--local-ai-config", str(env.cfg_path),
            "--json", str(json_path), "--md", str(md_path),
        ])
        captured = capsys.readouterr()
        assert exit_code == 0, captured.err
        report = json.loads(json_path.read_text(encoding="utf-8"))
        # The 2b-2 bar is unchanged and passes on the 16-document corpus.
        bar = report["bar"]
        assert bar["applies_to"] == ["template", "positional", "auto"]
        assert bar["thresholds"] == statement_eval.BAR_THRESHOLDS
        assert bar["pass"] is True
        assert "reason" not in bar
        for name in ("template", "positional", "auto"):
            assert bar["producers"][name]["pass"] is True, name

        block = report["model"]
        assert block["evaluated"] is False
        assert block["decisive"] is False
        assert block["corpus_id"] == "cognifinance_statements_synthetic_v1"
        assert block["status"] == "not_evaluated"
        assert block["pass"] is None
        assert block["reason"] is not None
        assert block["census"] == {"checked": 16, "ok": 16, "mismatched": 0}
        assert block["value"] == {
            "expected_rows_docs": 14,
            "expected_rows_docs_resolved": 14,
            "auto_abstained_expected_rows_docs": 0,
            "model_resolved_docs": 0,
            "partial_geometry_docs": 0,
        }
        assert block["model"] == {
            "id": "fake-model", "manifest_sha256": env.sha,
            "prompt_version": "2"}
        assert [check["check"] for check in block["checks"]] == CHECK_SLUGS
        checks = _checks(block)
        # The model producer ran the chain on the 16-document corpus; its
        # regression numbers are reported (not gated): the only document the
        # chain reaches is headerless_ambiguous, whose positive printed amounts
        # are signed wrong without an opening balance -> 2 silent-wrong rows.
        assert checks["silent_wrong_rows"]["value"] == 2
        assert checks["silent_wrong_rows"]["pass"] is False
        assert checks["cannot_post"]["value"] == 3
        assert checks["cannot_post"]["pass"] is False
        assert checks["abstention_ok"]["value"] == 1
        assert checks["abstention_ok"]["pass"] is False
        assert checks["abstention_unexpected"]["pass"] is True
        assert checks["failed_expected_abstain"]["value"] == 0
        assert checks["shortfall"]["value"] == {"total": 0, "balance_chain": 0}
        assert checks["shortfall"]["pass"] is True
        assert checks["balance_mismatches"]["pass"] is True
        assert checks["forbidden_codes"]["pass"] is True
        assert checks["value"]["pass"] is True
        assert checks["row_accuracy"]["value"] == 0.995
        assert checks["row_accuracy"]["pass"] is True

        # Model rows are identical to auto where auto resolves; the deterministic
        # baseline is unchanged.
        auto_docs = report["producers"]["auto"]["documents"]
        model_docs = report["producers"]["model"]["documents"]
        assert list(model_docs) == list(auto_docs)
        resolved = 0
        for doc_id, auto_result in auto_docs.items():
            if auto_result["outcome"] != "rows":
                continue
            resolved += 1
            model_result = model_docs[doc_id]
            for key in ("extracted_rows", "paired", "correct_rows",
                        "state_counts", "codes", "oracle_reported",
                        "producer", "failure_code", "outcome"):
                assert model_result[key] == auto_result[key], (doc_id, key)
        assert resolved == 14
        assert auto_docs["scanned_empty"]["failure_code"] == "NO_TEXT_LAYER"
        assert model_docs["scanned_empty"]["failure_code"] == "NO_TEXT_LAYER"
        assert auto_docs["headerless_ambiguous"]["outcome"] == "abstained"
        assert model_docs["headerless_ambiguous"]["outcome"] == "rows"
        assert model_docs["headerless_ambiguous"]["producer"] == "model"
        baseline = report["producers"]["deterministic"]["summary"]
        assert baseline["attempted_docs"] == 6
        assert baseline["label_rows"] == 18
        assert baseline["extracted_rows"] == 15
        assert baseline["paired"] == 15
        assert baseline["correct_rows"] == 13
        assert baseline["silent_wrong_rows"] == 2
        assert baseline["state_counts"] == dict(
            ALL_STATES, **{"Ready": 6, "Unverified": 9})
        # Only the model producer reached a child: one child, one request
        # (headerless_ambiguous); no request for the clean or scanned files.
        events = [event["event"] for event in _log_events(env.log)
                  if event["event"] in ("serve", "chat")]
        assert events == ["serve", "chat"]
        markdown = md_path.read_text(encoding="utf-8")
        assert "## Model decision" in markdown
        assert "not_evaluated" in markdown
