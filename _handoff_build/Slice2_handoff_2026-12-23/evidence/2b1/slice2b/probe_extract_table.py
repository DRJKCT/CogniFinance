"""One-off Alternative M probe: can pdfplumber.extract_table() recover the two
clean generic layouts (generic_bank_columns, generic_credit_card_columns)?

Run with TMP/TEMP unset so the temporary corpus and ledger live outside the repo.
Output: JSON lines with the default `extract_table()` result per page, plus a
text-strategy attempt, plus a verdict line.
"""
import json
import os
import tempfile
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pdfplumber

import statement_corpus

tmp = Path(tempfile.mkdtemp(prefix="cf_2b1_probe_", dir=os.environ.get("PROBE_ROOT") or None))
corpus = statement_corpus.generate_synthetic_corpus(tmp / "corpus")
results = {}
for doc_id in ("generic_bank_columns", "generic_credit_card_columns"):
    path = tmp / "corpus" / "documents" / f"{doc_id}.pdf"
    entry = {"pages": []}
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            default = page.extract_table()
            text_strategy = page.extract_table({
                "vertical_strategy": "text",
                "horizontal_strategy": "text",
            })
            entry["pages"].append({
                "page": page.page_number,
                "extract_table_default": default,
                "extract_table_text_strategy": text_strategy,
            })
    results[doc_id] = entry

print(json.dumps(results, indent=2, default=str))

# Verdict: does the default table extraction recover the rows?
def rows_ok(entry, expected_labels):
    rows = []
    for page in entry["pages"]:
        table = page["extract_table_default"]
        if not table:
            return False, "no table extracted"
        for row in table:
            cells = ["" if c is None else str(c).strip() for c in row]
            if any(cells):
                rows.append(cells)
    return rows, "default extract_table rows"

for doc_id, entry in results.items():
    rows, note = rows_ok(entry, None)
    print(f"PROBE {doc_id}: {note}: {rows}")

