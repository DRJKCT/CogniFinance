"""Lead probe for the Slice 3 follow-up design: encoding B ("word-position tags").

Prompt renders every word with a position tag, e.g. `e: [a] 03/11/2025 [b] COFFEE [c] SHOP [d] 20.00 [e] 980.00`.
The model replies (letters only, no digits) with the tags of the date/amount/balance words per selected line:
  {"date_order":"dmy","rows":[{"line":"e","kind":"row","date":"a","amount":"d","balance":"e"}, ...]}
The probe maps the tags back to the role-string format the existing resolver expects and runs the real
`model_extract.resolve_selection` (no product code changed; in-process only; scratch under _gate_tmp/slice3c/diag/encb).

Run: python diag_encoding_b.py <tag>   (tag = 4b or 9b_diag)
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import model_extract as me
import model_runtime as mr
import positional_extract as pe
import statement_challenge as sc

OUT = r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3c\diag\encb"
os.makedirs(OUT, exist_ok=True)
CORPUS_ROOT = os.path.join(OUT, "corpus")
corpus = sc.generate_challenge_corpus(CORPUS_ROOT)

SYSTEM_B = """You read bank and credit-card statements and select the source words of transaction rows. You never write a value: no amount, date, balance, description or other text is copied into the reply, and no digit may appear anywhere in the reply.

The user message begins with DOCUMENT LINES: and lists the document's lines, one per line, in this form:
<id>: [a] word [b] word [c] word ...
Every word has a letter tag in square brackets: the first word is [a], the second [b], the third [c], and so on. Copy the tags of the words you mean; never write digits.

Reply with JSON only, in this shape:
{"date_order": "dmy" | "mdy" | "ymd", "rows": [{"line": "<id>", "kind": "row" | "cont" | "opening" | "closing" | "total", "date": "<tag>", "amount": "<tag>", "balance": "<tag>"}]}
- kind row: "date" is the tag of the date word; "amount" is the tag of the single money-shaped word that is the amount; "balance" is the tag of the single money-shaped word that is the running balance, or "" when the line has no balance word. The description is the words between the date word and the amount word; you do not list them.
- kind cont: a continuation of the previous row's description. Give only "line" and "kind" (no tags). It must follow a row.
- kind opening, closing or total: give "line", "kind" and "amount" (the tag of the single money-shaped word); no date or balance.
- date_order is dmy, mdy or ymd; give it when the dates are ambiguous.
- Select only transaction rows, their continuation lines and the opening, closing and total lines. Do not select title lines, column headers, footers, summary lines or prose.
- Reply with letters and JSON only: any digit makes the whole reply unusable.

Worked example. For the lines
a: [a] day [b] COFFEE [c] SHOP [d] 20.00 [e] 980.00
b: [a] total [b] 980.00
c: [a] day [b] COFFEE [c] 20.00
reply:
{"date_order":"dmy","rows":[{"line":"a","kind":"row","date":"a","amount":"d","balance":"e"},{"line":"b","kind":"total","amount":"b"},{"line":"c","kind":"row","date":"a","amount":"c","balance":""}]}"""

DIGIT_RE = re.compile(r"[0-9]")
TAG_RE = re.compile(r"^[a-z]$")
MAX_TAG = 26


def words_of(line):
    return [w["text"] if isinstance(w, dict) else str(w) for w in line["words"]]


def render(lines):
    out = ["DOCUMENT LINES:"]
    for i, line in enumerate(lines):
        wid = chr(ord("a") + i) if i < 26 else None
        if wid is None:
            break
        words = words_of(line)
        if len(words) > MAX_TAG:
            continue
        out.append(wid + ": " + " ".join(f"[{chr(ord('a') + k)}] {w}" for k, w in enumerate(words)))
    return "\n".join(out)


def tag_index(value, n):
    """Return the tag index for a tag string / list of tag strings; None if invalid."""
    tags = value if isinstance(value, list) else [value]
    idx = []
    for t in tags:
        if not isinstance(t, str) or not TAG_RE.match(t):
            return None
        k = ord(t) - ord("a")
        if k >= n:
            return None
        idx.append(k)
    return idx


def entries_from_tags(reply, lines):
    """Map the tagged reply into (entries, skipped, hint) in the resolver's shape."""
    if not isinstance(reply, str):
        return None, "reply not text"
    if DIGIT_RE.search(reply):
        return None, "reply contains a digit"
    try:
        data = json.loads(reply)
    except Exception:
        return None, "reply is not valid JSON"
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        return None, "reply JSON has no rows list"
    hint = data.get("date_order") if data.get("date_order") in ("dmy", "mdy", "ymd") else None
    entries, skipped = [], []
    seen = set()
    seen_validation = set()
    row_seen = False
    for raw in data["rows"]:
        if not isinstance(raw, dict):
            skipped.append("entry not object")
            continue
        lid = raw.get("line")
        if not isinstance(lid, str) or len(lid) != 1 or not ("a" <= lid <= "z") or ord(lid) - 97 >= len(lines):
            skipped.append("bad line id")
            continue
        idx = ord(lid) - 97
        words = words_of(lines[idx])
        n = len(words)
        kind = raw.get("kind")
        if kind not in ("row", "cont", "opening", "closing", "total") or lid in seen:
            skipped.append("bad kind or duplicate")
            continue
        roles = ["I"] * n
        if kind == "row":
            d = tag_index(raw.get("date"), n)
            a = tag_index(raw.get("amount"), n)
            b_raw = raw.get("balance")
            b = [] if b_raw in (None, "") else tag_index(b_raw, n)
            if not d or not a or b is None or len(a) != 1 or len(b) > 1:
                skipped.append("bad row tags")
                continue
            last_d, first_a = max(d), min(a)
            if first_a <= last_d:
                skipped.append("amount before date")
                continue
            for k in d:
                roles[k] = "D"
            roles[a[0]] = "A"
            if b:
                roles[b[0]] = "B"
            end = min([x for x in (a + b) if x > last_d])
            for k in range(last_d + 1, end):
                roles[k] = "I" if me.cr_dr_marker(words[k]) else "S"
            if not any(c == "S" for c in roles) and not any(c == "B" for c in roles):
                pass  # resolver reports the empty-span / balance-shape rules
            row_seen = True
        elif kind == "cont":
            if not row_seen or any(str(raw.get(k, "") or "").strip() for k in ("date", "amount", "balance")):
                skipped.append("bad cont")
                continue
            roles = ["S"] * n
        else:
            a = tag_index(raw.get("amount"), n)
            if not a or len(a) != 1:
                skipped.append("bad validation tags")
                continue
            roles[a[0]] = "A"
        # same structural validation as parse_reply, so the resolver only sees
        # entries the real pipeline would accept (invalid ones are dropped as
        # MODEL_ROW_INVALID with the reason recorded). 
        if kind == "row":
            reason = me._validate_row_roles("".join(roles), words)
        elif kind == "cont":
            reason = None
            if any(c in "DAB" for c in roles):
                reason = "continuation line has a date, amount or balance role"
            elif "S" not in roles:
                reason = "continuation line has no description word"
            elif not row_seen:
                reason = "continuation line before any row"
        else:
            reason = me._validate_validation_roles(kind, "".join(roles), words)
            if reason is None and kind in seen_validation:
                reason = f"second {kind} line (the first valid one wins)"
        if reason is not None:
            skipped.append(f"{lid}: {reason}")
            continue
        if kind == "row":
            row_seen = True
        elif kind in ("opening", "closing", "total"):
            seen_validation.add(kind)
        seen.add(lid)
        entries.append({"line": lid, "line_index": idx, "kind": kind, "roles": "".join(roles)})
    return (entries, skipped, hint), None


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "4b"
    cfg = mr.load_local_model_config(rf"C:\Users\Jeremy\AI\local_model\local_ai_{tag}.json")
    runtime = mr.ModelRuntime(cfg)
    captured = []
    orig_chat = runtime.chat

    def chat(system, user, max_tokens):
        out = orig_chat(system, user, max_tokens)
        captured.append(out)
        return out

    runtime.chat = chat
    runtime.start()
    print("model:", getattr(runtime, "model_id", None), "| encoding B probe | prompt_chars_system:", len(SYSTEM_B))
    try:
        for doc in corpus.documents:
            name = doc.id
            pid = doc.id
            pdf = os.path.join(CORPUS_ROOT, doc.file)
            lines = pe.read_document_lines(pdf)
            captured.clear()
            user = render(lines)
            print("=" * 28, name, "| lines =", len(lines))
            reply = chat(SYSTEM_B, user, 4096)
            with open(os.path.join(OUT, f"reply_encb_{tag}_{name}.txt"), "w", encoding="utf-8") as fh:
                fh.write(reply)
            parsed, err = entries_from_tags(reply, lines)
            if err:
                print("  reply rejected:", err, "| head:", reply[:160].replace("\n", "\\n"))
                continue
            entries, skipped, hint = parsed
            print(f"  reply len={len(reply)} | entries={len(entries)} skipped={skipped} date_order={hint}")
            for en in entries[:8]:
                print("    entry:", en["line"], en["kind"], en["roles"])
            try:
                rows, diag = me.resolve_selection(lines, parsed, ledger=None, statement_type=doc.statement_type, bank=doc.bank, model_id=getattr(runtime, "model_id", None), manifest_sha256=getattr(runtime, "manifest_sha256", None), prompt_version="probe-encb", model_timing={}, model_memory={})
                print(f"  RESOLVED rows={len(rows)} | oracle={diag.get('oracle')} | rows_on_document={diag.get('rows_on_document')} | skipped={len(diag.get('skipped_lines') or [])} | balance_mismatches={len(diag.get('balance_mismatches') or [])}")
                for r in rows[:8]:
                    print("    row:", {k: str(r.get(k))[:38] for k in ("date", "description", "amount", "balance", "balance_check") if k in r})
                for s in (diag.get("skipped_lines") or [])[:8]:
                    print("    skip:", (s if isinstance(s, str) else {k: s.get(k) for k in ("line", "code", "reason")}))
            except Exception as e:
                print("  resolve raised", type(e).__name__, "| code =", getattr(e, "code", ""), "|", str(e)[:140])
                import traceback
                traceback.print_exc(limit=3)
    finally:
        try:
            runtime.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
