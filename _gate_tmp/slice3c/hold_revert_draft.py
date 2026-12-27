"""Hold: move the drafted Decision record out of docs/local_model.md into a gate-tmp draft.

The lead asked to hold the verdict/write until diagnosis completes. This saves
the drafted section under _gate_tmp/slice3c/decision_record_draft.md and
restores docs/local_model.md to its pre-draft text (the original
"Not yet run in Slice 3a." section).
"""
import hashlib
import os

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
DOC = os.path.join(ROOT, "docs", "local_model.md")
OUT = os.path.join(ROOT, "_gate_tmp", "slice3c")
HEADING = "\n## Decision record (Slice 3c)\n"

ORIGINAL_SECTION = """## Decision record (Slice 3c)

**Not yet run in Slice 3a.** The real-corpus results and the kill-criterion
verdict are recorded here in Slice 3c: the model id/manifest SHA-256/prompt
version, the challenge run for the 4B and 9B models (census, checks, latency,
cold start, `peak_total_mb`, value, status/pass/decisive), the real-corpus run
(`decisive: true`; the `bar` block reported as-is), and the verdict — pass
(enable in a later change), fail (keep off or remove), or deferred (real corpus
pending; the model stays off). Regardless of the verdict, the model remains
disabled by default after Slice 3.
"""

text = open(DOC, encoding="utf-8").read()
idx = text.find(HEADING)
assert idx != -1, "heading not found"
prefix = text[:idx]
drafted = text[idx + 1:]  # section without leading newline
assert drafted.startswith("## Decision record (Slice 3c)"), drafted[:60]
assert "Not yet run in Slice 3a" not in drafted, "doc does not contain the drafted section"
with open(os.path.join(OUT, "decision_record_draft.md"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write(drafted)
if not drafted.endswith("\n"):
    drafted += "\n"
restored = prefix + ORIGINAL_SECTION
with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(restored)
print("draft saved: _gate_tmp/slice3c/decision_record_draft.md bytes=%d" % os.path.getsize(os.path.join(OUT, "decision_record_draft.md")))
print("restored docs/local_model.md bytes=%d sha256=%s" % (len(restored.encode("utf-8")), hashlib.sha256(restored.encode("utf-8")).hexdigest()))
