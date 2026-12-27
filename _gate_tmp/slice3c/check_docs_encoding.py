"""Read-only: verify edited docs are clean UTF-8 and report key markers."""
import os

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
for rel in ("docs/local_model.md", "docs/statement_corpus.md", "Changelog.md", "docs/designs/local_model_extraction.md"):
    path = os.path.join(ROOT, rel)
    raw = open(path, "rb").read()
    text = raw.decode("utf-8")
    bad = [m for m in ("\ufffd", "â€", "Ã", "Â") if m in text]
    print(f"{rel}: bytes={len(raw)} lines={text.count(chr(10))} chars={len(text)} bad_markers={bad}")
    if rel == "docs/local_model.md":
        i = text.index("## Decision record (Slice 3c)")
        print("  decision heading preceded by blank line:", text[i - 3:i] == "\n\n\n" or text[i - 2:i] == "\n\n", repr(text[i - 5:i]))
        for needle in ("prompt_version", "9135.3", "8319.1", "DEFERRED", "FAIL for both models", "A role string never contains spaces.", "v1 — prompt worked-example defect"):
            print("  marker", repr(needle), "->", needle in text)
        print("  old pending text present:", "Not yet run in Slice 3a" in text or "No real model has been run yet" in text)
    if rel == "docs/statement_corpus.md":
        i = text.index("## Model decision record (Slice 3c)")
        print("  model decision record present; old pending present:", "Status: pending" in text)
        for needle in ("9135.3", "8319.1", "DEFERRED", "FAIL", "v1 — prompt worked-example defect", "no shipped template", "scanned statement"):
            print("  marker", repr(needle), "->", needle in text)
