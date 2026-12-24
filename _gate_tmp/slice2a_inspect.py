import sys
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "test"))

import statement_corpus
import test_statement_corpus as tsc

out = ROOT / "_gate_tmp" / "slice2a_inspect"
statement_corpus.generate_synthetic_corpus(out)
for spec in statement_corpus.SYNTHETIC_SPECS:
    if spec["layout"] in ("scanned", "headerless"):
        continue
    bad = tsc._check_words_in_columns(
        out / "documents" / f"{spec['id']}.pdf", spec["header"])
    if bad:
        print("==", spec["id"])
        for item in bad[:12]:
            print("   ", item)
