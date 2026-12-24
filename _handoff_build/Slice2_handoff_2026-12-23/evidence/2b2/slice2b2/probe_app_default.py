"""Read-only probe: AutoRowSource through prepare_worksheet under Auto Detect.

Used to confirm the expected app-default outcomes before writing the 2b-2
tests. Writes only under _gate_tmp/slice2b2/.
"""
from __future__ import annotations

import os
import sys
import tempfile
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ledger import GeneralLedger
from positional_extract import AutoRowSource
from statement_corpus import generate_synthetic_corpus, load_corpus
from worksheet import (
    ALREADY_IMPORTED, POSSIBLE_MATCH, READY, REJECTED, UNVERIFIED,
    default_selected_keys, postable_keys, prepare_worksheet,
)
from import_worksheet_dialog import coverage_text, census_text

DOC_IDS = [
    "generic_bank_columns", "cibc_credit_clean", "tangerine_bank_clean",
    "cibc_credit_wrapped", "tangerine_credit_total",
    "generic_credit_card_mismatch", "headerless_ambiguous", "scanned_empty",
    "european_comma_bank",
]


def ledger(path, currency="CAD"):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency(currency)[0]
    return gl


def main():
    work = Path(tempfile.mkdtemp(prefix="probe_", dir=str(ROOT / "_gate_tmp" / "slice2b2")))
    corpus_root = work / "corpus"
    generate_synthetic_corpus(corpus_root)
    corpus = load_corpus(corpus_root)
    docs = {doc.id: doc for doc in corpus.documents}
    for doc_id in DOC_IDS:
        doc = docs[doc_id]
        pdf = str(corpus_root / doc.file)
        currency = "CAD" if doc_id == "european_comma_bank" else doc.currency
        gl = ledger(work / f"{doc_id}.db", currency)
        try:
            data = prepare_worksheet(
                [pdf], gl, row_source=AutoRowSource(), bank=None,
                statement_type="auto")
        finally:
            gl.close()
        record = data.files[0]
        states = {}
        for row in data.rows:
            states[row.state] = states.get(row.state, 0) + 1
        print(f"=== {doc_id} (ledger {currency}) ===")
        print("error:", repr(record.error))
        print("failure_code:", record.failure_code)
        print("producer:", record.producer)
        print("oracle:", record.oracle, "declared:", record.declared_total,
              "rows_total:", record.rows_total, "total_ok:", record.statement_total_ok)
        print("rows_parsed:", record.rows_parsed,
              "rows_on_document:", record.rows_on_document,
              "shortfall:", record.shortfall,
              "lines_skipped:", record.lines_skipped)
        print("states:", states)
        print("descriptions:", [row.tx.get("description") for row in data.rows])
        print("reasons:", [row.reasons for row in data.rows])
        print("coverage:", repr(coverage_text(data)))
        print("census:", repr(census_text(data)))
        print("default_selected:", default_selected_keys(data))
        print("postable:", postable_keys(data))
        print()


if __name__ == "__main__":
    main()
