"""Local AI Slice 2a: the statement corpus contract.

Covers ``statement_corpus.py``: the schema validator collects every error
(manifest and label rules, description length, truth-row equality, oracle and
direction enums); the deterministic synthetic generator materialises the
sixteen documents with the pinned row texts, one-word CIBC descriptions,
parser-attempted keyword exclusions, 400 truth rows / 397 label rows on the
fourteen expected-rows documents and byte-identical output on a second
generation; the generated PDFs open in pdfplumber (the scanned one has no
text); every word of every document stays inside a column span and at least
12 pt from a column boundary; and no generated corpus is committed to the
repository.

Run with the project venv (Python 3.14):
    python -m pytest test/test_statement_corpus.py -q
"""
from __future__ import annotations

import json
import os
import re
import shutil
from decimal import Decimal
from pathlib import Path

import pdfplumber
import pytest

import statement_corpus
from statement_corpus import (
    LAYOUT_COLUMNS,
    SCHEMA_VERSION,
    SYNTHETIC_CORPUS_ID,
    SYNTHETIC_SPECS,
    CorpusError,
    corpus_digest,
    generate_synthetic_corpus,
    load_corpus,
    validate_corpus,
)

REPO_ROOT = Path(statement_corpus.__file__).resolve().parent

EXPECTED_IDS = [
    "cibc_credit_clean",
    "cibc_credit_wrapped",
    "tangerine_bank_clean",
    "tangerine_bank_wrapped",
    "tangerine_credit_total",
    "generic_bank_columns",
    "generic_bank_multipage",
    "generic_bank_large",
    "generic_bank_jitter",
    "european_comma_bank",
    "cr_dr_bank",
    "generic_credit_card_columns",
    "generic_credit_card_mismatch",
    "generic_credit_card_cibc_payee",
    "headerless_ambiguous",
    "scanned_empty",
]

EXPECTED_ABSTAIN = {"headerless_ambiguous", "scanned_empty"}

EXPECTED_TAGS = {
    "cibc_credit_clean": ["cibc", "credit_card", "clean"],
    "cibc_credit_wrapped": ["cibc", "credit_card", "wrapped"],
    "tangerine_bank_clean": ["tangerine", "bank", "clean", "balance_chain"],
    "tangerine_bank_wrapped": ["tangerine", "bank", "wrapped", "balance_chain"],
    "tangerine_credit_total": ["tangerine", "credit_card", "total", "statement_total"],
    "generic_bank_columns": ["generic", "bank", "balance_chain"],
    "generic_bank_multipage": ["generic", "bank", "multi_page", "balance_chain"],
    "generic_bank_large": ["generic", "bank", "large", "balance_chain"],
    "generic_bank_jitter": ["generic", "bank", "jitter", "balance_chain"],
    "european_comma_bank": ["generic", "bank", "comma_decimal", "eur", "balance_chain"],
    "cr_dr_bank": ["generic", "bank", "cr_dr", "no_balance"],
    "generic_credit_card_columns": ["generic", "credit_card", "statement_total"],
    "generic_credit_card_mismatch": [
        "generic", "credit_card", "statement_total", "total_mismatch"],
    "generic_credit_card_cibc_payee": [
        "generic", "credit_card", "cibc_payee", "decoy", "statement_total"],
    "headerless_ambiguous": ["generic", "ambiguous", "headerless"],
    "scanned_empty": ["generic", "scanned", "no_text"],
}

# Documents whose rows reach a deterministic parser (bank is cibc/tangerine or
# the text mentions one of them, so Auto Detect dispatches to that parser).
PARSER_ATTEMPTED_IDS = [
    "cibc_credit_clean",
    "cibc_credit_wrapped",
    "tangerine_bank_clean",
    "tangerine_bank_wrapped",
    "tangerine_credit_total",
    "generic_credit_card_cibc_payee",
]

TANGERINE_BANK_SKIP_KEYWORDS = [
    "Tangerine",
    "Statement",
    "Page",
    "Total",
    "Balance",
    "Transaction",
    "Amount",
    "Account Number",
    "Closing Balance",
    "Balance brought forward",
    "Interest Rate Change",
]

TANGERINE_CREDIT_HEADER_KEYWORDS = [
    "Posted", "Description", "Category", "Amount", "Transaction",
    "Date", "Page", "of", "THANK YOU",
]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _spec(doc_id):
    for spec in SYNTHETIC_SPECS:
        if spec["id"] == doc_id:
            return spec
    raise AssertionError(f"no synthetic spec for {doc_id!r}")


def _manifest(root):
    return json.loads((Path(root) / "manifest.json").read_text(encoding="utf-8"))


def _labels(root, doc_id):
    return json.loads(
        (Path(root) / "labels" / f"{doc_id}.json").read_text(encoding="utf-8"))


def _write_manifest(root, data):
    (Path(root) / "manifest.json").write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_labels(root, doc_id, data):
    (Path(root) / "labels" / f"{doc_id}.json").write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _group_lines(words, tolerance=2.0):
    """Cluster pdfplumber words into lines the way the positional engine does."""
    ordered = sorted(words, key=lambda word: (word["top"], word["x0"]))
    lines = []
    for word in ordered:
        if lines and abs(word["top"] - lines[-1][0]["top"]) <= tolerance:
            lines[-1].append(word)
        else:
            lines.append([word])
    for line in lines:
        line.sort(key=lambda word: word["x0"])
    return lines


def _line_text(line):
    return " ".join(word["text"] for word in line)


def _check_words_in_columns(pdf_path, header_cells, page_margin=40.0, inset=12.0):
    """Return every word that is not inside one column with `inset` clearance.

    ``header_cells`` is the spec's header list ``[(key, text), ...]`` in
    left-to-right order; a ``title`` cell is not a column. Column spans are
    derived from the actual header words in the PDF, not from generator
    constants, so this checks the stated geometry rule independently.
    """
    all_cells = list(header_cells)
    # A `title` cell on the header line (the CIBC layout) is part of the line's
    # text but is not a column.
    header_text = " ".join(text for _key, text in all_cells)
    offenders = []
    with pdfplumber.open(pdf_path) as pdf:
        page_width = float(pdf.pages[0].width)
        page_height = float(pdf.pages[0].height)
        for page_number, page in enumerate(pdf.pages, start=1):
            words = page.extract_words()
            lines = _group_lines(words)
            header_line = next(
                (line for line in lines if _line_text(line) == header_text), None)
            if header_line is None:
                offenders.append((page_number, "<header line missing>", 0, 0))
                continue
            spans = []
            cursor = 0
            for key, text in all_cells:
                count = len(text.split())
                cell_words = header_line[cursor:cursor + count]
                cursor += count
                if [word["text"] for word in cell_words] != text.split():
                    offenders.append(
                        (page_number, f"<header cell {key} mismatch>", 0, 0))
                    continue
                if key != "title":
                    spans.append([cell_words[0]["x0"], cell_words[-1]["x1"]])
            if cursor != len(header_line):
                offenders.append(
                    (page_number, "<header line has extra words>", 0, 0))
            boundaries = []
            for index, (x0, x1) in enumerate(spans):
                left = (page_margin if index == 0
                        else (spans[index - 1][1] + x0) / 2.0)
                right = (page_width - page_margin if index == len(spans) - 1
                         else (x1 + spans[index + 1][0]) / 2.0)
                boundaries.append((left, right))
            for word in words:
                if not any(
                        word["x0"] >= left + inset - 0.01
                        and word["x1"] <= right - inset + 0.01
                        for left, right in boundaries):
                    offenders.append(
                        (page_number, word["text"], word["x0"], word["x1"]))
    return offenders


@pytest.fixture(scope="session")
def synthetic_root(tmp_path_factory):
    """Generate the synthetic corpus once for this module."""
    root = tmp_path_factory.mktemp("synthetic_corpus")
    generate_synthetic_corpus(root)
    return root


@pytest.fixture
def tiny_corpus(synthetic_root, tmp_path):
    """A valid one-document corpus copied out of the synthetic one (mutatable)."""
    root = tmp_path / "tiny"
    (root / "documents").mkdir(parents=True)
    (root / "labels").mkdir()
    manifest = _manifest(synthetic_root)
    doc = dict(manifest["documents"][0])
    shutil.copyfile(synthetic_root / doc["file"], root / doc["file"])
    shutil.copyfile(synthetic_root / doc["labels"], root / doc["labels"])
    manifest["documents"] = [doc]
    manifest["corpus_id"] = "tiny_test_corpus"
    _write_manifest(root, manifest)
    return root


# ---------------------------------------------------------------------------
# the sixteen documents and the pinned totals
# ---------------------------------------------------------------------------

def test_sixteen_documents_in_manifest_order(synthetic_root):
    manifest = _manifest(synthetic_root)
    assert manifest["schema_version"] == SCHEMA_VERSION == 1
    assert manifest["corpus_id"] == SYNTHETIC_CORPUS_ID
    assert [doc["id"] for doc in manifest["documents"]] == EXPECTED_IDS
    assert len(manifest["documents"]) == 16


def test_four_hundred_truth_rows_and_three_ninety_seven_label_rows(synthetic_root):
    manifest = _manifest(synthetic_root)
    docs = manifest["documents"]
    assert sum(doc["truth_rows"] for doc in docs) == 400
    expected_rows = [doc for doc in docs if doc["expected_outcome"] == "rows"]
    expected_abstain = [doc for doc in docs if doc["expected_outcome"] == "abstain"]
    assert len(expected_rows) == 14
    assert len(expected_abstain) == 2
    assert {doc["id"] for doc in expected_abstain} == EXPECTED_ABSTAIN
    assert sum(doc["truth_rows"] for doc in expected_rows) == 397
    for doc in docs:
        labels = _labels(synthetic_root, doc["id"])
        assert labels["expected_candidates"] == len(labels["rows"]), doc["id"]
        assert len(labels["rows"]) == doc["truth_rows"], doc["id"]


def test_labels_match_specs(synthetic_root):
    corpus = load_corpus(synthetic_root)
    assert [doc.id for doc in corpus.documents] == EXPECTED_IDS
    for spec in SYNTHETIC_SPECS:
        doc = next(item for item in corpus.documents if item.id == spec["id"])
        assert doc.layout == spec["layout"]
        assert doc.bank == spec["bank"]
        assert doc.statement_type == spec["statement_type"]
        assert doc.locale == spec["locale"]
        assert doc.currency == spec["currency"]
        assert doc.pages == spec["pages"]
        assert doc.tags == EXPECTED_TAGS[spec["id"]]
        assert doc.synthetic is True
        assert doc.expected_outcome == spec["expected_outcome"]
        assert doc.truth_rows == len(spec["rows"])
        assert doc.file == f"documents/{spec['id']}.pdf"
        labels = doc.labels
        assert labels.document_id == spec["id"]
        assert labels.opening_balance == spec["opening_balance"]
        assert labels.closing_balance == spec["closing_balance"]
        assert labels.expected_candidates == spec["expected_candidates"]
        assert labels.oracle == spec["oracle"]
        assert [row.index for row in labels.rows] == list(range(len(spec["rows"])))
        for label, truth in zip(labels.rows, spec["rows"]):
            assert label.date == truth["date"]
            assert label.description == truth["description"]
            assert label.amount == truth["amount"]
            assert isinstance(label.amount, Decimal)
            assert label.balance == truth["balance"]
            assert label.direction == truth["direction"]
            assert label.contra_account == truth["contra_account"]


def test_pinned_document_metadata(synthetic_root):
    manifest = _manifest(synthetic_root)
    by_id = {doc["id"]: doc for doc in manifest["documents"]}
    assert by_id["cibc_credit_clean"]["layout"] == "cibc_credit_card"
    assert by_id["cibc_credit_clean"]["bank"] == "cibc"
    assert by_id["cibc_credit_clean"]["statement_type"] == "credit_card"
    assert by_id["tangerine_bank_clean"]["bank"] == "tangerine"
    assert by_id["tangerine_bank_clean"]["statement_type"] == "bank"
    assert by_id["tangerine_credit_total"]["statement_type"] == "credit_card"
    assert by_id["generic_bank_columns"]["bank"] is None
    assert by_id["generic_bank_columns"]["statement_type"] == "bank"
    assert by_id["generic_credit_card_columns"]["statement_type"] == "credit_card"
    assert by_id["european_comma_bank"]["currency"] == "EUR"
    assert by_id["generic_bank_large"]["pages"] == 10
    assert by_id["generic_bank_multipage"]["pages"] == 3
    for doc in manifest["documents"]:
        if doc["id"] not in ("european_comma_bank",):
            assert doc["currency"] == "CAD", doc["id"]
    assert by_id["tangerine_credit_total"]["truth_rows"] == 3
    assert by_id["generic_bank_large"]["truth_rows"] == 350
    assert by_id["scanned_empty"]["truth_rows"] == 0


# ---------------------------------------------------------------------------
# corpus construction rules
# ---------------------------------------------------------------------------

def test_every_truth_description_at_most_80_characters(synthetic_root):
    for spec in SYNTHETIC_SPECS:
        for row in spec["rows"]:
            assert row["description"].strip(), spec["id"]
            assert len(row["description"]) <= 80, (spec["id"], row["description"])
    for doc in load_corpus(synthetic_root).documents:
        for row in doc.labels.rows:
            assert row.description.strip()
            assert len(row.description) <= 80, (doc.id, row.description)
            # Labels carry the posted (line-builder capped) description.
            assert row.description == row.description[:80]


def test_one_word_cibc_descriptions_except_the_joined_wrapped_row():
    for doc_id, expected_descriptions in {
        "cibc_credit_clean": ["COFFEE", "GROCERY", "TRANSIT"],
        "cibc_credit_wrapped": ["COFFEE", "AMAZON ORDER 5678", "TRANSIT"],
    }.items():
        rows = _spec(doc_id)["rows"]
        assert [row["description"] for row in rows] == expected_descriptions
        for description in expected_descriptions:
            if description in ("AMAZON ORDER 5678",):
                continue  # the wrapped row's joined text is read by the engine
            assert " " not in description, (doc_id, description)


def test_parser_attempted_descriptions_avoid_parser_filters():
    """No parser-attempted row description can be swallowed by a parser filter."""
    for doc_id in PARSER_ATTEMPTED_IDS:
        for row in _spec(doc_id)["rows"]:
            description = row["description"]
            lowered = description.lower()
            for keyword in TANGERINE_BANK_SKIP_KEYWORDS:
                assert keyword.lower() not in lowered, (
                    doc_id, description, "tangerine-bank keyword", keyword)
            for keyword in TANGERINE_CREDIT_HEADER_KEYWORDS:
                assert keyword not in description, (
                    doc_id, description, "tangerine-credit keyword", keyword)
            assert not ("Trans" in description and "date" in description)
            assert not ("Post" in description and "date" in description)
            assert not ("Description" in description and "Amount" in description)
            assert "Card number" not in description
            assert not ("Page" in description and "of" in description)


def test_balances_and_totals_are_consistent(synthetic_root):
    for spec in SYNTHETIC_SPECS:
        rows = spec["rows"]
        amounts = [row["amount"] for row in rows]
        if spec["oracle"] == "balance_chain":
            opening = spec["opening_balance"]
            assert opening is not None, spec["id"]
            running = opening
            for index, row in enumerate(rows):
                assert row["balance"] is not None, (spec["id"], index)
                assert row["balance"] == running + row["amount"], (spec["id"], index)
                if row["amount"] > 0:
                    assert row["direction"] == "inflow", (spec["id"], index)
                else:
                    assert row["direction"] == "outflow", (spec["id"], index)
                running = row["balance"]
            assert spec["closing_balance"] == running, spec["id"]
        else:
            assert spec["opening_balance"] is None, spec["id"]
            assert spec["closing_balance"] is None, spec["id"]
        if spec["oracle"] == "statement_total":
            assert spec["declared_total"] is not None, spec["id"]
            if spec["id"] == "generic_credit_card_mismatch":
                assert spec["declared_total"] != sum(amounts)
            else:
                assert spec["declared_total"] == sum(amounts), spec["id"]
        else:
            assert spec["declared_total"] is None, spec["id"]
        for row in rows:
            if spec["statement_type"] == "credit_card":
                assert row["amount"] > 0, (spec["id"], row["description"])
                assert row["direction"] == "outflow"
                assert row["contra_account"] == "Credit Card"
            else:
                assert row["contra_account"] == "Checking Account"
        # The declared total and opening/closing are also in the labels.
        labels = _labels(synthetic_root, spec["id"])
        assert labels["opening_balance"] == (
            None if spec["opening_balance"] is None else str(spec["opening_balance"]))
        assert labels["closing_balance"] == (
            None if spec["closing_balance"] is None else str(spec["closing_balance"]))


def test_spec_row_texts_match_the_body_cells():
    """The pinned row texts are the body cells joined in column order."""
    for spec in SYNTHETIC_SPECS:
        columns = LAYOUT_COLUMNS.get(spec["layout"], ())
        derived = [
            " ".join(line[column] for column in columns if column in line)
            for page in spec["body"] for line in page
        ]
        assert derived == spec["row_texts"], spec["id"]


def test_pinned_row_texts_are_in_the_generated_pdfs_in_order(synthetic_root):
    """The exact row texts from the Component 1 table are in the generated PDFs."""
    for spec in SYNTHETIC_SPECS:
        if spec["id"] == "scanned_empty":
            continue
        with pdfplumber.open(synthetic_root / "documents" / f"{spec['id']}.pdf") as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        positions = []
        for row_text in spec["row_texts"]:
            assert row_text in lines, (spec["id"], row_text)
            positions.append(lines.index(row_text))
        assert positions == sorted(positions), spec["id"]


# ---------------------------------------------------------------------------
# PDF structure
# ---------------------------------------------------------------------------

def test_every_pdf_opens_and_scanned_has_no_text(synthetic_root):
    for spec in SYNTHETIC_SPECS:
        with pdfplumber.open(synthetic_root / "documents" / f"{spec['id']}.pdf") as pdf:
            assert len(pdf.pages) == spec["pages"], spec["id"]
            texts = [page.extract_text() or "" for page in pdf.pages]
        if spec["id"] == "scanned_empty":
            assert texts == [""]
            assert spec["pages"] == 1
        else:
            assert all(text.strip() for text in texts), spec["id"]


def test_multipage_repeats_title_header_and_continuation_crosses_the_page_break(
        synthetic_root):
    with pdfplumber.open(synthetic_root / "documents/generic_bank_multipage.pdf") as pdf:
        pages = [[line.strip() for line in (page.extract_text() or "").splitlines()
                  if line.strip()] for page in pdf.pages]
    assert len(pages) == 3
    for number, lines in enumerate(pages, start=1):
        assert lines[0] == "Bank Statement"
        assert lines[1] == "Date Description Amount Balance"
        assert lines[-1] == f"Page {number} of 3"
    # The continuation line sits on page 2 directly after the repeated header.
    assert pages[1][2] == "ORDER 5678"
    flat = [line for lines in pages for line in lines]
    assert "Opening Balance 1,000.00" in flat
    assert "Closing Balance 875.00" in flat
    assert sum(1 for line in flat if line.startswith("2025-11-")) == 8


def test_large_document_has_ten_pages_and_350_rows(synthetic_root):
    with pdfplumber.open(synthetic_root / "documents/generic_bank_large.pdf") as pdf:
        pages = [[line.strip() for line in (page.extract_text() or "").splitlines()
                  if line.strip()] for page in pdf.pages]
    assert len(pages) == 10
    for number, lines in enumerate(pages, start=1):
        assert lines[0] == "Bank Statement"
        assert lines[1] == "Date Description Amount Balance"
        assert lines[-1] == f"Page {number} of 10"
    flat = [line for lines in pages for line in lines]
    item_lines = [line for line in flat if " ITEM " in line]
    assert len(item_lines) == 350
    assert item_lines[0].startswith("2025-01-01 ITEM 001 ")
    assert item_lines[-1].startswith("2025-12-16 ITEM 350 ")
    assert "Opening Balance 1,000.00" in flat
    assert "Closing Balance 1,175.00" in flat


def test_tangerine_and_cibc_text_shapes(synthetic_root):
    with pdfplumber.open(synthetic_root / "documents/tangerine_bank_clean.pdf") as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    assert lines[0] == "Tangerine Bank Statement"
    assert "Opening Balance 1,000.00" in lines
    assert "Closing Balance 965.00" in lines
    assert "Tangerine Bank - Page 1 of 1" in lines
    assert any(line.startswith("05 Nov 2025 COFFEE SHOP 20.00 980.00") for line in lines)

    with pdfplumber.open(synthetic_root / "documents/cibc_credit_clean.pdf") as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    assert lines[0] == (
        "CIBC Credit Card Statement Trans date Post date Description "
        "Category Amount")
    assert "Nov 05 Nov 06 COFFEE Dining 20.00" in lines
    assert "Card number 1234" in lines
    assert "Page 1 of 1" in lines


# ---------------------------------------------------------------------------
# geometry: every word stays inside a column span, at least 12 pt from a boundary
# ---------------------------------------------------------------------------

def test_every_word_stays_inside_its_column_span(synthetic_root):
    offenders = {}
    for spec in SYNTHETIC_SPECS:
        if spec["layout"] in ("scanned", "headerless"):
            continue
        bad = _check_words_in_columns(
            synthetic_root / "documents" / f"{spec['id']}.pdf", spec["header"])
        if bad:
            offenders[spec["id"]] = bad
    assert offenders == {}


def test_headerless_and_scanned_stay_within_the_page_margins(synthetic_root):
    with pdfplumber.open(synthetic_root / "documents/headerless_ambiguous.pdf") as pdf:
        words = [word for page in pdf.pages for word in page.extract_words()]
    assert words
    for word in words:
        assert word["x0"] >= 40.0
        assert word["x1"] <= 572.0
    with pdfplumber.open(synthetic_root / "documents/scanned_empty.pdf") as pdf:
        assert pdf.pages[0].extract_words() == []


def test_jitter_fixture_has_per_word_offsets_and_word_gaps(synthetic_root):
    with pdfplumber.open(synthetic_root / "documents/generic_bank_jitter.pdf") as pdf:
        words = pdf.pages[0].extract_words()
    lines = _group_lines(words, tolerance=2.0)
    by_text = {_line_text(line): line for line in lines}

    def _word(line, text):
        return next(word for word in line if word["text"] == text)

    # Every data row still clusters into one text line.
    row_texts = [
        "2025-11-05 COFFEE SHOP 20.00 980.00",
        "2025-11-08 GROCERY STORE 45.00 935.00",
        "2025-11-12 PAYROLL DEPOSIT 30.00 965.00",
        "2025-11-20 TRANSIT PASS 15.00 950.00",
    ]
    for row_text in row_texts:
        assert row_text in by_text, sorted(by_text)

    # COFFEE / SHOP are separate words about 6 pt apart (base gap 6, each word
    # jittered by at most 1.2 pt); GROCERY / STORE are about 12 pt apart.
    coffee_row = by_text[row_texts[0]]
    coffee, shop = _word(coffee_row, "COFFEE"), _word(coffee_row, "SHOP")
    assert coffee is not shop
    assert coffee["x1"] < shop["x0"]
    assert 3.5 <= shop["x0"] - coffee["x1"] <= 8.5
    grocery_row = by_text[row_texts[1]]
    grocery, store = _word(grocery_row, "GROCERY"), _word(grocery_row, "STORE")
    assert grocery["x1"] < store["x0"]
    assert 9.5 <= store["x0"] - grocery["x1"] <= 14.5

    # Per-word vertical offsets stay within 0.8 pt (within-row spread <= 1.6),
    # and horizontal offsets from the fixed column x positions stay within 1.2.
    base_x = {"date": 54.0, "description": 190.0, "amount": 394.0, "balance": 452.0}
    spreads = []
    for row_text in row_texts:
        line = by_text[row_text]
        tops = [word["top"] for word in line]
        spreads.append(max(tops) - min(tops))
        # date, first description word, amount and balance each sit at their
        # fixed column x position plus a horizontal offset of at most 1.2 pt.
        assert abs(line[0]["x0"] - base_x["date"]) <= 1.21
        assert abs(line[1]["x0"] - base_x["description"]) <= 1.21
        assert abs(line[-2]["x0"] - base_x["amount"]) <= 1.21
        assert abs(line[-1]["x0"] - base_x["balance"]) <= 1.21
    assert max(spreads) > 0.0
    assert max(spreads) <= 1.6 + 0.01


# ---------------------------------------------------------------------------
# determinism and digest
# ---------------------------------------------------------------------------

def test_generator_is_deterministic(synthetic_root, tmp_path):
    second = tmp_path / "second_generation"
    generate_synthetic_corpus(second)
    first_files = sorted(
        path.relative_to(synthetic_root).as_posix()
        for path in synthetic_root.rglob("*") if path.is_file())
    second_files = sorted(
        path.relative_to(second).as_posix()
        for path in second.rglob("*") if path.is_file())
    assert first_files == second_files
    assert len(first_files) == 1 + 16 + 16
    for relative in first_files:
        assert (synthetic_root / relative).read_bytes() == (
            second / relative).read_bytes(), relative
    assert corpus_digest(synthetic_root) == corpus_digest(second)


def test_corpus_digest_is_stable_and_identifying(synthetic_root, tiny_corpus):
    first = corpus_digest(synthetic_root)
    assert re.fullmatch(r"[0-9a-f]{64}", first)
    assert first == corpus_digest(synthetic_root)
    corpus = load_corpus(synthetic_root)
    assert corpus.digest == first
    # A changed label changes the digest.
    changed = corpus_digest(tiny_corpus)
    labels = _labels(tiny_corpus, "cibc_credit_clean")
    labels["rows"][0]["description"] = "COFFEE "
    labels["rows"][0]["description"] = "COFFEE"
    labels["rows"][0]["amount"] = "-20.00"
    _write_labels(tiny_corpus, "cibc_credit_clean", labels)
    assert corpus_digest(tiny_corpus) != changed


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------

def test_valid_synthetic_corpus_has_no_errors(synthetic_root):
    assert validate_corpus(synthetic_root) == []
    assert validate_corpus(str(synthetic_root)) == []


def test_tiny_corpus_is_valid(tiny_corpus):
    assert validate_corpus(tiny_corpus) == []


def _errors_after_manifest_change(tiny_corpus, mutate):
    manifest = _manifest(tiny_corpus)
    mutate(manifest)
    _write_manifest(tiny_corpus, manifest)
    return validate_corpus(tiny_corpus)


def _errors_after_label_change(tiny_corpus, mutate, doc_id="cibc_credit_clean"):
    labels = _labels(tiny_corpus, doc_id)
    mutate(labels)
    _write_labels(tiny_corpus, doc_id, labels)
    return validate_corpus(tiny_corpus)


def test_missing_manifest_key_is_an_error(tiny_corpus):
    errors = _errors_after_manifest_change(
        tiny_corpus, lambda manifest: manifest.pop("corpus_id"))
    assert errors
    assert any("corpus_id" in error for error in errors)

    errors = _errors_after_manifest_change(
        tiny_corpus, lambda manifest: manifest.pop("schema_version"))
    assert errors
    assert any("schema_version" in error for error in errors)


def test_bad_schema_version_is_an_error(tiny_corpus):
    errors = _errors_after_manifest_change(
        tiny_corpus, lambda manifest: manifest.__setitem__("schema_version", 2))
    assert errors
    assert any("schema_version" in error for error in errors)


def test_bad_date_is_an_error(tiny_corpus):
    clean = _labels(tiny_corpus, "cibc_credit_clean")
    for bad_date in ("2025-13-40", "not-a-date", "11/05/2025", "2025-11-5"):
        labels = json.loads(json.dumps(clean))
        labels["rows"][0]["date"] = bad_date
        _write_labels(tiny_corpus, "cibc_credit_clean", labels)
        errors = validate_corpus(tiny_corpus)
        assert errors, bad_date
        assert any("date" in error.lower() for error in errors), (bad_date, errors)
    _write_labels(tiny_corpus, "cibc_credit_clean", clean)


def test_bad_amount_is_an_error(tiny_corpus):
    for bad_amount in ("20.0", "20", "abc", "$20.00", "20.000"):
        errors = _errors_after_label_change(
            tiny_corpus, lambda labels: labels["rows"][0].__setitem__("amount", bad_amount))
        assert errors, bad_amount
        assert any("amount" in error.lower() for error in errors), (bad_amount, errors)


def test_description_over_80_characters_is_an_error(tiny_corpus):
    long_description = "X" * 81
    errors = _errors_after_label_change(
        tiny_corpus,
        lambda labels: labels["rows"][0].__setitem__("description", long_description))
    assert errors
    assert any("description" in error.lower() for error in errors)
    assert any("80" in error for error in errors)

    empty = _errors_after_label_change(
        tiny_corpus, lambda labels: labels["rows"][0].__setitem__("description", "   "))
    assert empty
    assert any("description" in error.lower() for error in empty)


def test_duplicate_id_is_an_error(tiny_corpus):
    def mutate(manifest):
        manifest["documents"].append(dict(manifest["documents"][0], file="documents/other.pdf"))

    errors = _errors_after_manifest_change(tiny_corpus, mutate)
    assert errors
    assert any("duplicate" in error.lower() for error in errors)


def test_wrong_truth_rows_is_an_error(tiny_corpus):
    errors = _errors_after_manifest_change(
        tiny_corpus,
        lambda manifest: manifest["documents"][0].__setitem__("truth_rows", 99))
    assert errors
    assert any("truth_rows" in error for error in errors)


def test_sha256_mismatch_is_an_error(tiny_corpus):
    errors = _errors_after_manifest_change(
        tiny_corpus,
        lambda manifest: manifest["documents"][0].__setitem__("sha256", "0" * 64))
    assert errors
    assert any("sha256" in error for error in errors)


def test_pdf_bytes_changed_is_a_sha256_error(tiny_corpus):
    pdf_path = tiny_corpus / "documents" / "cibc_credit_clean.pdf"
    pdf_path.write_bytes(pdf_path.read_bytes() + b"\n% tampered\n")
    errors = validate_corpus(tiny_corpus)
    assert errors
    assert any("sha256" in error for error in errors)


def test_unknown_oracle_is_an_error(tiny_corpus):
    errors = _errors_after_label_change(
        tiny_corpus, lambda labels: labels.__setitem__("oracle", "magic"))
    assert errors
    assert any("oracle" in error.lower() for error in errors)


def test_unknown_direction_is_an_error(tiny_corpus):
    errors = _errors_after_label_change(
        tiny_corpus, lambda labels: labels["rows"][0].__setitem__("direction", "sideways"))
    assert errors
    assert any("direction" in error.lower() for error in errors)


def test_other_manifest_and_label_rules(tiny_corpus):
    """A few more field rules from Component 1, checked in one place."""
    cases = [
        ("labels", lambda labels: labels["rows"][0].__setitem__(
            "contra_account", "Savings Account"), "contra_account"),
        ("labels", lambda labels: labels["rows"][0].__setitem__("index", 5), "index"),
        ("labels", lambda labels: labels.__setitem__("document_id", "other"), "document_id"),
        ("labels", lambda labels: labels.__setitem__("expected_candidates", -1),
         "expected_candidates"),
        ("labels", lambda labels: labels.__setitem__("opening_balance", "1000"),
         "opening_balance"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "statement_type", "savings"), "statement_type"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "currency", "cad"), "currency"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__("pages", 0),
         "pages"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "expected_outcome", "maybe"), "expected_outcome"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "tags", "not-a-list"), "tags"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "synthetic", "yes"), "synthetic"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "file", "documents/missing.pdf"), "file"),
        ("manifest", lambda manifest: manifest["documents"][0].__setitem__(
            "file", "documents/not_a_pdf.txt"), "file"),
    ]
    for index, (where, mutate, field_name) in enumerate(cases):
        # Start from a clean copy each case.
        root = tiny_corpus.parent / f"case_{index}"
        if root.exists():
            shutil.rmtree(root)
        shutil.copytree(tiny_corpus, root)
        if where == "labels":
            labels = _labels(root, "cibc_credit_clean")
            mutate(labels)
            _write_labels(root, "cibc_credit_clean", labels)
        else:
            manifest = _manifest(root)
            mutate(manifest)
            _write_manifest(root, manifest)
        errors = validate_corpus(root)
        assert errors, (field_name, where)
        assert any(field_name in error for error in errors), (field_name, errors)
        shutil.rmtree(root)


def test_validate_collects_every_error_not_just_the_first(tiny_corpus):
    labels = _labels(tiny_corpus, "cibc_credit_clean")
    labels["rows"][0]["date"] = "not-a-date"
    labels["rows"][0]["direction"] = "sideways"
    labels["oracle"] = "magic"
    _write_labels(tiny_corpus, "cibc_credit_clean", labels)
    manifest = _manifest(tiny_corpus)
    manifest["documents"][0]["truth_rows"] = 99
    manifest["documents"][0]["expected_outcome"] = "maybe"
    _write_manifest(tiny_corpus, manifest)
    errors = validate_corpus(tiny_corpus)
    joined = "\n".join(errors).lower()
    assert "date" in joined
    assert "direction" in joined
    assert "oracle" in joined
    assert "truth_rows" in joined
    assert "expected_outcome" in joined


def test_load_corpus_raises_corpus_error_with_all_errors(tiny_corpus):
    labels = _labels(tiny_corpus, "cibc_credit_clean")
    labels["rows"][0]["date"] = "not-a-date"
    labels["oracle"] = "magic"
    _write_labels(tiny_corpus, "cibc_credit_clean", labels)
    with pytest.raises(CorpusError) as ctx:
        load_corpus(tiny_corpus)
    assert isinstance(ctx.value, ValueError)
    message = str(ctx.value)
    assert "date" in message.lower()
    assert "oracle" in message.lower()


def test_missing_manifest_is_a_corpus_error(tmp_path):
    root = tmp_path / "empty_corpus"
    root.mkdir()
    errors = validate_corpus(root)
    assert errors
    assert any("manifest" in error.lower() for error in errors)
    with pytest.raises(CorpusError):
        load_corpus(root)


def test_malformed_manifest_json_is_a_corpus_error(tmp_path):
    root = tmp_path / "bad_json"
    root.mkdir()
    (root / "manifest.json").write_text("{not json", encoding="utf-8")
    errors = validate_corpus(root)
    assert errors
    with pytest.raises(CorpusError):
        load_corpus(root)


def test_generate_into_nested_directory(tiny_corpus, tmp_path):
    target = tmp_path / "nested" / "corpus"
    corpus = generate_synthetic_corpus(target)
    assert corpus.root == target.resolve()
    assert [doc.id for doc in corpus.documents] == EXPECTED_IDS
    assert validate_corpus(target) == []


# ===========================================================================
# Local AI Slice 3a: helpers/aliases, the odd_headers layout and the unchanged
# 16-document corpus
# ===========================================================================

def test_generate_corpus_helpers_and_public_aliases(tmp_path):
    from statement_corpus import (
        bank_truth,
        credit_truth,
        generate_corpus,
        make_spec,
        render_document,
        write_json,
    )

    for name in ("make_spec", "bank_truth", "credit_truth", "render_document",
                 "write_json", "generate_corpus"):
        assert callable(getattr(statement_corpus, name)), name
    spec = make_spec(
        id="helper_doc",
        layout="headerless",
        bank=None,
        statement_type="bank",
        title=("Helper Bank",),
        header=(),
        body=(({"date": "2025-11-05", "description": "COFFEE SHOP",
                "amount": "20.00", "balance": "980.00"},),),
        row_texts=("2025-11-05 COFFEE SHOP 20.00 980.00",),
        rows=(bank_truth("2025-11-05", "COFFEE SHOP", "-20.00", "980.00",
                         "outflow"),),
        oracle="none",
    )
    assert spec["id"] == "helper_doc"
    assert spec["expected_candidates"] == 1
    root = tmp_path / "helper_corpus"
    corpus = generate_corpus(root, [spec], "helper_corpus_v1")
    assert corpus.id == "helper_corpus_v1"
    assert [doc.id for doc in corpus.documents] == ["helper_doc"]
    assert validate_corpus(root) == []
    assert corpus_digest(root) == corpus_digest(root)

    # render_document and write_json are the public drawing/writing helpers.
    rendered = tmp_path / "rendered.pdf"
    render_document(spec, rendered)
    assert rendered.read_bytes().startswith(b"%PDF")
    json_path = tmp_path / "out.json"
    write_json(json_path, {"b": 1, "a": 2})
    assert json_path.read_text(encoding="utf-8") == '{\n  "a": 2,\n  "b": 1\n}\n'
    # credit_truth builds the credit-card truth row.
    credit = credit_truth("2025-11-05", "COFFEE SHOP", "20.00")
    assert credit["direction"] == "outflow"
    assert credit["contra_account"] == "Credit Card"
    assert credit["amount"] == Decimal("20.00")
    assert credit["balance"] is None


def test_odd_headers_layout_entry_is_derived_into_layout_columns():
    from statement_corpus import _LAYOUTS
    from statement_templates import DEFAULT_COLUMNS, load_templates

    entry = _LAYOUTS["odd_headers"]
    assert entry["column_order"] == (
        "when", "narrative", "ref", "money", "running")
    assert tuple(entry["columns"]) == (
        "when", "narrative", "ref", "money", "running")
    assert entry["columns"] == {
        "when": 54.0, "narrative": 150.0, "ref": 340.0,
        "money": 400.0, "running": 470.0,
    }
    # LAYOUT_COLUMNS is derived from _LAYOUTS, only _LAYOUTS is edited.
    assert LAYOUT_COLUMNS["odd_headers"] == entry["column_order"]
    assert LAYOUT_COLUMNS == {
        name: layout["column_order"] for name, layout in _LAYOUTS.items()}
    # None of the five keys is in the default header vocabulary or in any
    # shipped template, so the positional engine can never bind the header.
    vocabulary = set(DEFAULT_COLUMNS)
    for template in load_templates():
        vocabulary |= set(template.columns)
    assert not (set(entry["columns"]) & vocabulary)


def test_sixteen_document_corpus_bytes_digest_and_counts_unchanged(synthetic_root):
    # The recorded 16-document corpus digest (2b-1/2b-2 evidence, unchanged by
    # Slice 3a): the bytes, document count and row counts are pinned.
    assert corpus_digest(synthetic_root) == (
        "36c40f7e8409e44e04c6e49f35ff7953e6a8357688167c41e178c2c2fc4fcf12")
    corpus = load_corpus(synthetic_root)
    assert len(corpus.documents) == 16
    assert sum(doc.truth_rows for doc in corpus.documents) == 400
    assert sum(len(doc.labels.rows) for doc in corpus.documents) == 400
    assert sum(len(doc.labels.rows) for doc in corpus.documents
               if doc.expected_outcome == "rows") == 397


# ---------------------------------------------------------------------------
# repository guard: generated corpora are never committed
# ---------------------------------------------------------------------------

_TRANSIENT_DIRS = {
    ".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".idea",
    "_gate_tmp", "_p0_tmp", "node_modules", "target", "dist", "build", ".venv",
}


def test_no_generated_corpus_is_committed_in_the_repository():
    """No manifest.json with a corpus_id and no labels/*.json exist in the repo.

    Transient test/gate scratch (_gate_tmp, _p0_tmp, pytest temp trees, caches,
    build output) is excluded: the guard is about repository content. The
    synthetic corpus is generated into a temp directory and removed; that the
    auto temp corpus and the throwaway ledger directories are gone after a run
    is asserted directly in ``test_statement_eval.py``
    (``test_synthetic_run_removes_its_temporary_directories``).
    """
    offenders = []
    labels_dirs = []
    for dirpath, dirnames, filenames in os.walk(REPO_ROOT):
        dirnames[:] = [
            name for name in dirnames
            if name not in _TRANSIENT_DIRS and not name.startswith("pytest-")
        ]
        for filename in filenames:
            if filename == "manifest.json":
                path = Path(dirpath) / filename
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(data, dict) and data.get("corpus_id"):
                    offenders.append(path.relative_to(REPO_ROOT).as_posix())
        if Path(dirpath).name == "labels":
            jsons = sorted(
                name for name in filenames if name.endswith(".json"))
            if jsons:
                labels_dirs.append(
                    (Path(dirpath).relative_to(REPO_ROOT).as_posix(), jsons))
    assert offenders == [], f"corpus manifests found in the repo: {offenders}"
    assert labels_dirs == [], f"corpus label files found in the repo: {labels_dirs}"
