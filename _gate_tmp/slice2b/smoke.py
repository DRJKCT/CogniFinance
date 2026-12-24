import sys, os
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import tempfile, os
from decimal import Decimal
import statement_corpus, positional_extract as pe
from statement_eval import make_evaluation_ledger

tmp = tempfile.mkdtemp(prefix="cf_smoke_")
corpus = statement_corpus.generate_synthetic_corpus(os.path.join(tmp, "corpus"))
print("corpus", tmp)
for doc in corpus.documents:
    path = os.path.join(str(corpus.root), doc.file)
    sample = pe.read_text_sample(path)
    try:
        ledger, ltmp = make_evaluation_ledger(doc.currency)
        try:
            rows, diag = pe.extract_statement(path, ledger, template=None, statement_type=doc.statement_type, bank=doc.bank)
        finally:
            ledger.close(); ltmp.cleanup()
        info = f"rows={len(rows)} cand={diag['rows_on_document']} oracle={diag['oracle']} total={diag['declared_total']} skipped={[(s['code'], s['line'][:30]) for s in diag['skipped_lines']]}"
    except Exception as e:
        info = f"{type(e).__name__}: {e} code={getattr(e,'code',None)}"
    print(f"{doc.id:32s} sample_lines={len(sample.splitlines()):4d} {info}")

