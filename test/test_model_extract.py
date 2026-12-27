"""Local AI Slice 3a: the selection contract, prompt, reply parsing, resolution,
census and the model row-source mapping (``model_extract.py``).

Covers: base-26 line ids and the prompt built from ``line["words"]``; the
digit-free reply contract and the whole-reply retry; every per-entry
``MODEL_ROW_INVALID`` rule and the document-level first-wins validation lines;
the app-derived description span (reference column, wrapped continuation); the
A-run rule (``"20.00 980.00"`` is not one value); CR/DR markers with the marker
as ``I`` and as ``A`` (the same signed amount); the date-order evidence/hint
rules (``11/05/2025`` under each order, dotted ``11.05.2025`` as dmy evidence, a
contradicted hint ignored, conflicting evidence -> ``MODEL_OUTPUT``); amount /
balance / sign / oracle outcomes; zero rows and helper abstentions ->
``MODEL_UNRESOLVED``; the census predicate (summary phrases, bare ``total``,
``TOTAL FITNESS`` stays a candidate, no title-area exclusion, validation lines
not excluded); the 150-line / 60,000-character caps before any request; the
timing/memory diagnostics; ``NO_TEXT_LAYER``; the ``ModelFailure`` ->
``UnsupportedStatementError`` mapping; two-profile id stability under the
unchanged fingerprint formula; sign-loop equivalence with ``extract_statement``;
the log-privacy ``caplog`` test; and the import-order assertion.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import sys
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest

import model_extract
import positional_extract as pe
import row_source
from ledger import GeneralLedger
from model_extract import (
    AMOUNT_UNPARSEABLE,
    CORRECTION_HINT,
    DATE_UNPARSEABLE,
    MODEL_ROW_INVALID,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    UNMATCHED_LINE,
    UNSUPPORTED_CREDIT_ROW,
    ZERO_AMOUNT,
    ReplyError,
    census_candidates,
    extract_with_model,
    line_id,
    parse_reply,
    render_document_lines,
    resolve_selection,
)
from model_runtime import (
    MODEL_CANCELLED,
    MODEL_MEMORY,
    MODEL_OUTPUT,
    MODEL_TIMEOUT,
    MODEL_UNAVAILABLE,
    MODEL_UNRESOLVED,
    ModelFailure,
)
from parser_integration import UnsupportedStatementError
from worksheet import NEEDS_CHECK, READY, UNVERIFIED, prepare_worksheet

REPO_ROOT = Path(__file__).resolve().parent.parent
NO_TEXT_LAYER_MESSAGE = (
    "This PDF has no readable text; it may be a scanned image. "
    "Nothing was imported."
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

class _NoRules:
    """A ledger double: no category rules, so rows build unchanged."""

    def apply_category_rules(self, description):
        return None


def _doc_lines(*texts):
    return [
        {"page": 0, "text": " ".join(text.split()),
         "words": [{"text": word} for word in text.split()]}
        for text in texts
    ]


def _entry(line, kind, roles):
    return {"line": line, "kind": kind, "roles": roles}


def _reply(entries, date_order="dmy"):
    payload = {"rows": list(entries)}
    if date_order is not None:
        payload["date_order"] = date_order
    return json.dumps(payload, separators=(",", ":"))


def _parsed(*texts, entries, date_order="dmy"):
    lines = _doc_lines(*texts)
    return lines, parse_reply(_reply(entries, date_order), lines)


def _resolve(*texts, entries, date_order="dmy", statement_type="credit_card",
             bank=None, ledger=None):
    lines, parsed = _parsed(*texts, entries=entries, date_order=date_order)
    return resolve_selection(
        lines, parsed, ledger=ledger or _NoRules(),
        statement_type=statement_type, bank=bank)


def _write_pdf(path, lines, *, pages_of=60):
    """Draw each line's words with a 20 pt gap (one pdfplumber word per word)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    path = Path(path)
    canvas_obj = canvas.Canvas(
        str(path), pagesize=(612, 792), invariant=1)
    canvas_obj.setFont("Helvetica", 9)
    chunks = [lines[i:i + pages_of] for i in range(0, len(lines), pages_of)] or [[]]
    for chunk in chunks:
        y = 792 - 40 - 9
        for words in chunk:
            x = 54.0
            for word in words:
                canvas_obj.drawString(x, y, word)
                x += stringWidth(word, "Helvetica", 9) + 20.0
            y -= 12
        canvas_obj.showPage()
    canvas_obj.save()
    return str(path)


def _write_columns_pdf(path, *, title, header, rows, opening=None,
                       closing=None):
    """Draw a small columnar bank statement for the equivalence tests."""
    from reportlab.pdfgen import canvas

    columns = {"date": 54.0, "description": 190.0, "amount": 394.0,
               "balance": 452.0}
    canvas_obj = canvas.Canvas(
        str(path), pagesize=(612, 792), invariant=1)
    canvas_obj.setFont("Helvetica", 9)
    y = 792 - 40 - 9
    if title:
        canvas_obj.drawString(54.0, y, title)
        y -= 12
    if header:
        for key, text in header:
            canvas_obj.drawString(columns[key], y, text)
        y -= 12
    if opening is not None:
        canvas_obj.drawString(54.0, y, opening)
        y -= 12
    for row in rows:
        for key in ("date", "description", "amount", "balance"):
            if key in row:
                canvas_obj.drawString(columns[key], y, row[key])
        y -= 12
    if closing is not None:
        canvas_obj.drawString(54.0, y, closing)
        y -= 12
    canvas_obj.showPage()
    canvas_obj.save()
    return str(path)


class _FakeRuntime:
    """Small model-runtime double with the interface ``extract_with_model``
    reads: ``chat``, ``begin_document`` and the timing/memory attributes."""

    def __init__(self, replies=(), error=None, *, chat_s=0.05,
                 fail_before_send=False, config=None, model_id="fake-model",
                 manifest_sha256="a" * 64, constrained=True):
        self.replies = list(replies)
        self.error = error
        self.chat_s = chat_s
        self._configured_chat_s = chat_s
        self.fail_before_send = fail_before_send
        self.config = config
        self.model_id = model_id
        self.manifest_sha256 = manifest_sha256
        self.constrained = constrained
        self.hash_s = 0.0
        self.startup_s = 0.0
        self.peak_total_mb = 12.5
        self.peak_commit_mb = 8.0
        self.peak_working_set_mb = 4.5
        self.samples = 3
        self.state = "ready"
        self.last_failure_phase = None
        self.request_sent = False
        self.calls = []
        self.begin_calls = 0

    def begin_document(self):
        self.begin_calls += 1
        self.request_sent = False
        self.chat_s = 0.0

    def chat(self, system, user, max_tokens):
        self.calls.append({
            "system": system, "user": user, "max_tokens": max_tokens})
        if self.error is not None:
            if not self.fail_before_send:
                self.request_sent = True
                self.chat_s = self._configured_chat_s
            self.last_failure_phase = (
                "start" if self.fail_before_send else "request")
            raise self.error
        self.request_sent = True
        self.chat_s = self._configured_chat_s
        return self.replies.pop(0) if self.replies else "{}"


class _StaticSource:
    def __init__(self, rows, diagnostics):
        self.rows = rows
        self.diagnostics = diagnostics

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        return [dict(row) for row in self.rows], dict(self.diagnostics)


def _prepare(pdf, rows, diagnostics, tmp_path, name):
    gl = GeneralLedger(str(tmp_path / f"{name}.db"), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    try:
        data = prepare_worksheet(
            [pdf], gl, row_source=_StaticSource(rows, diagnostics),
            bank=None, statement_type="auto")
    finally:
        gl.close()
    return data


# ===========================================================================
# prompt, line ids and the token list
# ===========================================================================

class TestPromptAndIds:
    def test_line_ids_are_base26_over_the_document(self):
        ids = [line_id(index) for index in range(28)]
        assert ids[:26] == [chr(ord("a") + index) for index in range(26)]
        assert ids[26:] == ["aa", "ab"]
        assert line_id(149) == "et"  # a 150-line document reaches "et"
        assert line_id(0) == "a"
        assert line_id(25) == "z"
        assert line_id(26) == "aa"
        assert line_id(51) == "az"
        assert line_id(52) == "ba"
        assert len({line_id(index) for index in range(150)}) == 150
        with pytest.raises(ValueError):
            line_id(-1)

    def test_render_document_lines_uses_the_line_words_not_the_text(self):
        lines = [
            {"page": 0, "text": "IGNORED TEXT", "words": [
                {"text": "2025-11-05"}, {"text": "COFFEE"}, {"text": "20.00"}]},
            {"page": 0, "text": "also ignored", "words": [
                {"text": "Closing"}, {"text": "balance"}, {"text": "20.00"}]},
        ]
        payload = render_document_lines(lines)
        assert payload == (
            "DOCUMENT LINES:\n"
            "a: 2025-11-05 COFFEE 20.00\n"
            "b: Closing balance 20.00")
        assert render_document_lines(lines[:1]).endswith("a: 2025-11-05 COFFEE 20.00")

    def test_prompt_uses_each_line_word_list_unchanged(self, tmp_path):
        # "COFFEE-SHOP" stays one word and "1,000.00" stays one word: the
        # prompt, the role-length validator and the parser all read
        # line["words"] (never a re-tokenised line["text"]).
        pdf = _write_pdf(tmp_path / "tokens.pdf", [
            ["Credit", "Card"],
            ["2025-11-05", "COFFEE-SHOP", "20.00", "1,000.00"],
        ])
        lines = pe.read_document_lines(pdf)
        runtime = _FakeRuntime(replies=[_reply([
            _entry("b", "row", "DSAI")])])
        rows, diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, statement_type="credit_card")
        assert runtime.calls, "a request must have been sent"
        assert runtime.calls[0]["user"] == render_document_lines(lines)
        assert "b: 2025-11-05 COFFEE-SHOP 20.00 1,000.00" in runtime.calls[0]["user"]
        assert len(rows) == 1
        assert rows[0]["description"] == "COFFEE-SHOP"
        assert rows[0]["amount"] == D("20.00")

    def test_system_prompt_is_digit_free_and_states_the_contract(self):
        assert re.search(r"[0-9]", SYSTEM_PROMPT) is None
        assert re.search(r"[0-9]", CORRECTION_HINT) is None
        for needle in ("DOCUMENT LINES:", "date_order", "rows", "roles",
                       "D", "A", "B", "I", "S", "opening", "closing", "total",
                       "cont", "digit", "JSON"):
            assert needle in SYSTEM_PROMPT, needle
        assert "dmy" in SYSTEM_PROMPT and "mdy" in SYSTEM_PROMPT and "ymd" in SYSTEM_PROMPT
        assert PROMPT_VERSION == "2"

    def test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule(self):
        # The worked example is the model's template for the reply. Every role
        # string in it must have exactly one letter per word with no spaces.
        # The v1 example showed "D S S A B" (spaced, four letters) for the
        # five-word line and "I A" for the two-word line; Qwen3.5-4B imitated
        # it, so every entry was dropped as MODEL_ROW_INVALID (role string
        # length does not match the line's word count) and no row resolved.
        example_lines = {
            "a": "day COFFEE SHOP amount running",
            "b": "total amount",
        }
        for prefix, text in example_lines.items():
            assert f"{prefix}: {text}" in SYSTEM_PROMPT
        marker = "reply:\n"
        start = SYSTEM_PROMPT.index("Worked example.")
        reply_start = SYSTEM_PROMPT.index(marker, start) + len(marker)
        example_reply = SYSTEM_PROMPT[reply_start:].split("\n", 1)[0]
        assert example_reply.startswith("{") and example_reply.endswith("}")
        assert re.search(r"[0-9]", example_reply) is None
        assert "A role string never contains spaces." in SYSTEM_PROMPT

        # The example's own words are placeholders ("amount", "running"), not
        # money-shaped tokens, so the parser's content checks reject them; the
        # structural rule the example demonstrates is the role-length rule.
        # Feed the exact example reply to two lines of the same word counts
        # whose amount/balance words are money-shaped: it must be accepted.
        lines = _doc_lines(
            "day COFFEE SHOP 20.00 980.00",
            "total 980.00",
        )
        assert [len(line["words"]) for line in lines] == [5, 2]
        entries, skipped, hint = parse_reply(example_reply, lines)
        assert hint == "dmy"
        assert skipped == []
        assert [(e["line"], e["kind"], e["roles"]) for e in entries] == [
            ("a", "row", "DSSAB"), ("b", "total", "IA")]
        assert [len(e["roles"]) for e in entries] == [5, 2]
        for entry in entries:
            assert " " not in entry["roles"]

        # Against the example's literal words, no entry may be dropped for a
        # role-length mismatch: the two entries are rejected only because the
        # placeholder amount words are not money-shaped.
        literal_entries, literal_skipped, _hint = parse_reply(
            example_reply, _doc_lines(example_lines["a"], example_lines["b"]))
        assert literal_entries == []
        assert len(literal_skipped) == 2
        assert all("money-shaped" in s["reason"] for s in literal_skipped)
        assert all("length" not in s["reason"] for s in literal_skipped)


# ===========================================================================
# parse_reply
# ===========================================================================

ROW_LINE = "2025-11-05 COFFEE SHOP 20.00 980.00"
CLOSING_LINE = "Closing balance 980.00"


class TestParseReply:
    def _lines(self, *texts):
        return _doc_lines(*texts)

    def test_valid_reply_returns_entries_hint_and_no_skips(self):
        lines = self._lines(ROW_LINE, CLOSING_LINE)
        entries, skipped, hint = parse_reply(
            _reply([_entry("a", "row", "DSSAB"),
                    _entry("b", "closing", "IIA")], "dmy"), lines)
        assert skipped == []
        assert hint == "dmy"
        assert [(e["line"], e["line_index"], e["kind"], e["roles"]) for e in entries] == [
            ("a", 0, "row", "DSSAB"), ("b", 1, "closing", "IIA")]

    def test_any_digit_anywhere_rejects_the_whole_reply(self):
        lines = self._lines(ROW_LINE)
        for reply in (
            '{"date_order":"dmy","rows":[],"confidence":1}',
            '{"date_order":"dmy","rows":[{"line":"a","kind":"row","roles":"DSSAB"}],"note":"1"}',
            '{"rows":[],"x":0}',
        ):
            with pytest.raises(ReplyError):
                parse_reply(reply, lines)

    @pytest.mark.parametrize("reply", [
        "not json at all",
        "[]",
        '"rows"',
        '{"date_order":"dmy"}',
        '{"date_order":"dmy","rows":{}}',
        '{"date_order":"dmy","rows":"a"}',
        '{"rows":[]',
    ])
    def test_bad_json_or_top_level_shape_is_a_whole_reply_failure(self, reply):
        with pytest.raises(ReplyError):
            parse_reply(reply, self._lines(ROW_LINE))

    def test_invalid_date_order_is_treated_as_no_hint(self):
        entries, skipped, hint = parse_reply(
            _reply([_entry("a", "row", "DSSAB")], "magic"),
            self._lines(ROW_LINE))
        assert entries and hint is None and skipped == []

    def test_unknown_and_duplicate_line_ids_drop_only_that_entry(self):
        lines = self._lines(ROW_LINE, CLOSING_LINE)
        entries, skipped, _hint = parse_reply(_reply([
            _entry("zz", "row", "DSSAB"),
            _entry("a", "row", "DSSAB"),
            _entry("a", "row", "DSSAB"),
            _entry("b", "closing", "IIA"),
        ]), lines)
        assert [e["line"] for e in entries] == ["a", "b"]
        assert len(skipped) == 2
        assert all(s["code"] == MODEL_ROW_INVALID for s in skipped)
        assert "unknown line id" in skipped[0]["reason"]
        assert "duplicate line id" in skipped[1]["reason"]

    def test_non_letter_line_id_never_echoes_reply_text(self):
        lines = self._lines(ROW_LINE)
        entries, skipped, _hint = parse_reply(_reply([
            {"line": "not-an-id!", "kind": "row", "roles": "DSSAB"},
            {"line": "a", "kind": "row", "roles": "DSSAB"},
        ]), lines)
        assert [e["line"] for e in entries] == ["a"]
        assert skipped[0]["line"] == "?"
        assert "not-an-id" not in json.dumps(skipped)

    def test_bad_kind_roles_and_length_are_dropped_per_entry(self):
        lines = self._lines(ROW_LINE, CLOSING_LINE)
        entries, skipped, _hint = parse_reply(_reply([
            _entry("a", "mystery", "DSSAB"),
            _entry("a", "row", "DSSAX"),
            _entry("a", "row", "DSSA"),
            _entry("a", "row", "DSSAB"),
            _entry("b", "closing", "IIA"),
        ]), lines)
        assert [e["line"] for e in entries] == ["a", "b"]
        reasons = [s["reason"] for s in skipped]
        assert len(reasons) == 3
        assert "kind" in reasons[0]
        assert "role letter" in reasons[1]
        assert "word count" in reasons[2]

    def test_row_structural_rules(self):
        # date, description, amount, balance words: a b c d e
        lines = self._lines(
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-05 COFFEE SHOP 20.00 100.00 200.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
        )
        entries, skipped, _hint = parse_reply(_reply([
            _entry("a", "row", "SSSAB"),         # no D
            _entry("b", "row", "DSDAB"),         # non-contiguous D run
            _entry("c", "row", "DSSIB"),         # no A
            _entry("d", "row", "DSSAA"),         # two money-shaped A words
            _entry("e", "row", "DSSABB"),       # two money-shaped B words
            _entry("f", "row", "DSSAB"),         # valid
        ]), lines)
        assert [e["line"] for e in entries] == ["f"]
        reasons = [s["reason"] for s in skipped]
        assert "no date" in reasons[0]
        assert "contiguous" in reasons[1]
        assert "no amount" in reasons[2]
        assert "exactly one money-shaped" in reasons[3]
        assert "more than one money-shaped" in reasons[4]

    def test_same_money_words_are_a_second_a_or_b_run_rule_not_a_value(self):
        # "20.00 980.00" as two A words: structural -> MODEL_ROW_INVALID, so
        # the two tokens are never combined into a value.
        lines = self._lines("2025-11-05 COFFEE SHOP 20.00 980.00")
        entries, skipped, _hint = parse_reply(
            _reply([_entry("a", "row", "DSSAA")]), lines)
        assert entries == []
        assert skipped[0]["code"] == MODEL_ROW_INVALID
        assert "amount run" in skipped[0]["reason"]

    def test_b_role_on_a_non_money_word_is_not_structural_but_is_not_a_balance(self):
        lines = self._lines("2025-11-05 COFFEE SHOP 20.00 REF")
        entries, skipped, _hint = parse_reply(
            _reply([_entry("a", "row", "DSSAB")]), lines)
        assert skipped == []
        assert entries[0]["roles"] == "DSSAB"

    def test_cont_structural_rules_and_valid_cont(self):
        lines = self._lines(
            ROW_LINE, "ORDER 5678", "ORDER 5678", "ORDER 5678",
            "ORDER 5678")
        entries, skipped, _hint = parse_reply(_reply([
            _entry("b", "cont", "SS"),              # before any row
            _entry("a", "row", "DSSAB"),
            _entry("c", "cont", "SD"),              # D on a cont
            _entry("d", "cont", "II"),              # no S
            _entry("e", "cont", "SI"),              # valid
        ]), lines)
        assert [e["line"] for e in entries] == ["a", "e"]
        reasons = [s["reason"] for s in skipped]
        assert "before any row" in reasons[0]
        assert "date, amount or balance" in reasons[1]
        assert "no description word" in reasons[2]

    def test_validation_line_structural_rules_and_first_wins(self):
        lines = self._lines(
            "Total purchases 120.00",
            "Total purchases 120.00",
            "Total purchases 120.00",
            "Total purchases 121.00",
            CLOSING_LINE,
            "Closing balance 980.00 999.00",
        )
        # Lines 0-3: [Total, purchases, amount]; line 4: [Closing, balance, 980.00];
        # line 5: [Closing, balance, 980.00, 999.00] -> four words, two A's.
        entries, skipped, _hint = parse_reply(_reply([
            _entry("a", "total", "IIA"),        # valid total
            _entry("b", "total", "DIA"),        # D on a validation line -> invalid
            _entry("c", "total", "IIA"),        # second valid total -> dropped
            _entry("d", "total", "IIA"),        # third -> dropped
            _entry("e", "closing", "IIA"),      # valid closing
            _entry("f", "closing", "IIAA"),    # two A words -> invalid
        ]), lines)
        assert [e["line"] for e in entries] == ["a", "e"]
        reasons = [s["reason"] for s in skipped]
        assert "other than A or I" in reasons[0]
        assert "first valid one wins" in reasons[1]
        assert "first valid one wins" in reasons[2]
        assert "exactly one amount word" in reasons[3]
        # An invalid first opening does not claim the slot: a later valid one
        # is accepted.
        lines2 = self._lines("Opening balance 1,000.00",
                             "Opening balance 1,000.00")
        entries2, skipped2, _ = parse_reply(_reply([
            _entry("a", "opening", "AIA"),   # two A words -> invalid
            _entry("b", "opening", "IIA"),   # first valid opening
        ]), lines2)
        assert [e["line"] for e in entries2] == ["b"]
        assert len(skipped2) == 1

    def test_validation_amount_must_be_money_shaped(self):
        # [Total, purchases, REFUND]: the single A word is not money-shaped.
        lines = self._lines("Total purchases REFUND")
        entries, skipped, _ = parse_reply(
            _reply([_entry("a", "total", "IIA")]), lines)
        assert entries == []
        assert "money-shaped" in skipped[0]["reason"]

    def test_non_object_entries_and_missing_fields_are_dropped(self):
        lines = self._lines(ROW_LINE)
        entries, skipped, _ = parse_reply(
            '{"rows":["x", {"kind":"row","roles":"DSSAB"}, '
            '{"line":"a","roles":"DSSAB"}, '
            '{"line":"a","kind":"row","roles":"DSSAB"}]}',
            lines)
        assert [e["line"] for e in entries] == ["a"]
        assert len(skipped) == 3
        assert all(s["code"] == MODEL_ROW_INVALID for s in skipped)


# ===========================================================================
# description span, CR/DR, A-run
# ===========================================================================

class TestDescriptionAndAmounts:
    def test_description_is_the_source_span_between_date_and_amount(self):
        # Reference column between narrative and amount: included in the span
        # whatever its role letter; role letters inside the span are ignored.
        rows, diag = _resolve(
            "2025-11-05 COFFEE SHOP REF42 20.00",
            entries=[_entry("a", "row", "DSSIA")])
        assert rows[0]["description"] == "COFFEE SHOP REF42"
        assert rows[0]["amount"] == D("20.00")
        rows2, _ = _resolve(
            "2025-11-05 COFFEE SHOP REF42 20.00",
            entries=[_entry("a", "row", "DSISA")])
        assert rows2[0]["description"] == "COFFEE SHOP REF42"

    def test_empty_description_span_is_unmatched_line(self):
        rows, diag = _resolve(
            "2025-11-05 20.00", "2025-11-06 COFFEE SHOP 30.00",
            entries=[_entry("a", "row", "DA"),
                     _entry("b", "row", "DSSA")])
        assert len(rows) == 1
        assert rows[0]["description"] == "COFFEE SHOP"
        assert diag["skipped_lines"] == [{
            "line": "a", "code": UNMATCHED_LINE,
            "reason": "no description words between the date and the amount"}]

    def test_continuation_words_join_the_previous_row(self):
        rows, diag = _resolve(
            "2025-11-05 AMAZON 20.00", "ORDER 5678",
            "2025-11-08 BOOKS 15.00", "STORE 8765",
            entries=[_entry("a", "row", "DSA"),
                     _entry("b", "cont", "SS"),
                     _entry("c", "row", "DSA"),
                     _entry("d", "cont", "SI")])
        assert [r["description"] for r in rows] == [
            "AMAZON ORDER 5678", "BOOKS STORE 8765"]
        assert diag["skipped_lines"] == []

    def test_cont_words_only_attach_to_their_own_row(self):
        rows, _diag = _resolve(
            "2025-11-05 AMAZON 20.00", "ORDER 5678",
            "2025-11-08 BOOKS 15.00",
            entries=[_entry("a", "row", "DSA"),
                     _entry("b", "cont", "SS"),
                     _entry("c", "row", "DSA")])
        assert [r["description"] for r in rows] == [
            "AMAZON ORDER 5678", "BOOKS"]

    def test_cr_dr_marker_as_i_and_as_a_give_the_same_signed_amount(self):
        # Marker as I: 20.00 A, DR I.
        rows_i, diag_i = _resolve(
            "2025-11-05 COFFEE SHOP 20.00 DR",
            "2025-11-08 REFUND 45.00 CR",
            statement_type="bank", bank=None,
            entries=[_entry("a", "row", "DSSAI"),
                     _entry("b", "row", "DSAI")])
        # Marker as A: 20.00 A, DR A (not money-shaped, so one money-shaped A).
        rows_a, diag_a = _resolve(
            "2025-11-05 COFFEE SHOP 20.00 DR",
            "2025-11-08 REFUND 45.00 CR",
            statement_type="bank", bank=None,
            entries=[_entry("a", "row", "DSSAA"),
                     _entry("b", "row", "DSAA")])
        for rows in (rows_i, rows_a):
            assert [r["amount"] for r in rows] == [D("-20.00"), D("45.00")]
            assert [r["direction"] for r in rows] == ["outflow", "inflow"]
            assert [r["description"] for r in rows] == [
                "COFFEE SHOP", "REFUND"]
        assert diag_i["oracle"] == diag_a["oracle"] == "none"
        assert diag_i["skipped_lines"] == diag_a["skipped_lines"] == []

    def test_cr_dr_marker_before_the_amount_is_part_of_the_amount_text(self):
        rows, diag = _resolve(
            "2025-11-05 COFFEE SHOP DR 20.00",
            statement_type="bank",
            entries=[_entry("a", "row", "DSSIA")])
        assert rows[0]["amount"] == D("-20.00")
        assert rows[0]["description"] == "COFFEE SHOP"
        assert diag["skipped_lines"] == []
        # The marker is adjacent to the amount and the cr_dr rule signs it even
        # when the marker word is I and the amount is a plain positive token.
        assert rows[0]["direction"] == "outflow"

    def test_cr_dr_sign_rule_keeps_the_printed_sign(self):
        rows, diag = _resolve(
            "2025-11-05 COFFEE SHOP 20.00 DR",
            "2025-11-08 REFUND 45.00 CR",
            "2025-11-12 TRANSIT 15.00 DR",
            statement_type="bank",
            entries=[_entry("a", "row", "DSSAI"),
                     _entry("b", "row", "DSAI"),
                     _entry("c", "row", "DSAI")])
        assert [r["amount"] for r in rows] == [D("-20.00"), D("45.00"), D("-15.00")]
        assert [r["direction"] for r in rows] == ["outflow", "inflow", "outflow"]
        assert diag["oracle"] == "none"
        assert all(r["balance_check"] == "unverified" for r in rows)


# ===========================================================================
# date order
# ===========================================================================

class TestDateOrder:
    def _one(self, date_text, hint, *, extra_rows=()):
        """Resolve one ambiguous row plus optional order-free rows."""
        lines = _doc_lines(date_text, *extra_rows)
        entries = [_entry("a", "row", "DSSA")]
        for index, text in enumerate(extra_rows):
            words = text.split()
            dcount = 1
            if (len(words) > 2 and re.match(r"^[A-Za-z]{3}$", words[1])
                    and words[2].isdigit()):
                dcount = 3  # "05 Nov 2025"
            roles = "D" * dcount + "S" * (len(words) - dcount - 1) + "A"
            entries.append(_entry(line_id(index + 1), "row", roles))
        parsed = parse_reply(_reply(entries, hint), lines)
        return resolve_selection(
            lines, parsed, ledger=_NoRules(),
            statement_type="credit_card")

    def test_ambiguous_slashed_date_uses_the_hint(self):
        rows, _ = self._one("11/05/2025 COFFEE SHOP 20.00", "dmy")
        assert rows[0]["date"] == "2025-05-11"
        rows, _ = self._one("11/05/2025 COFFEE SHOP 20.00", "mdy")
        assert rows[0]["date"] == "2025-11-05"

    def test_ambiguous_slashed_date_under_ymd_is_unparseable(self):
        # With the ymd hint, 11/05/2025 parses under no ymd/order-free format;
        # a second order-free date keeps the document resolvable so the
        # DATE_UNPARSEABLE skip is observable (zero rows would be unresolved).
        rows, diag = self._one(
            "11/05/2025 COFFEE SHOP 20.00", "ymd",
            extra_rows=("05 Nov 2025 BOOK SHOP 15.00",))
        assert len(rows) == 1
        assert rows[0]["date"] == "2025-11-05"
        assert rows[0]["description"] == "BOOK SHOP"
        assert diag["skipped_lines"] == [{
            "line": "a", "code": DATE_UNPARSEABLE,
            "reason": "date could not be parsed"}]

    def test_dotted_date_is_dmy_evidence_and_ignores_a_contradicting_hint(self):
        for hint in (None, "dmy", "mdy", "ymd"):
            rows, _ = self._one("11.05.2025 COFFEE SHOP 20.00", hint)
            assert rows[0]["date"] == "2025-05-11", hint

    def test_dmy_evidence_decides_and_ignores_a_contradicting_hint(self):
        rows, _ = self._one("13/05/2025 COFFEE SHOP 20.00", "mdy")
        assert rows[0]["date"] == "2025-05-13"
        rows, _ = self._one("13/05/2025 COFFEE SHOP 20.00", None)
        assert rows[0]["date"] == "2025-05-13"

    def test_mdy_evidence_decides(self):
        rows, _ = self._one("05/13/2025 COFFEE SHOP 20.00", "dmy")
        assert rows[0]["date"] == "2025-05-13"

    def test_iso_date_is_ymd_evidence_and_ignores_a_contradicting_hint(self):
        rows, _ = self._one("2025-11-03 COFFEE SHOP 20.00", "dmy")
        assert rows[0]["date"] == "2025-11-03"

    def test_conflicting_evidence_is_model_output(self):
        lines = _doc_lines("13/05/2025 COFFEE SHOP 20.00",
                           "05/13/2025 BOOK SHOP 15.00")
        parsed = parse_reply(_reply([
            _entry("a", "row", "DSSA"),
            _entry("b", "row", "DSSA")], "dmy"), lines)
        with pytest.raises(ModelFailure) as caught:
            resolve_selection(lines, parsed, ledger=_NoRules(),
                              statement_type="credit_card")
        assert caught.value.code == "MODEL_OUTPUT"
        assert "conflicting" in caught.value.detail.lower()

    def test_ambiguous_dates_without_a_hint_are_model_output(self):
        lines = _doc_lines("11/05/2025 COFFEE SHOP 20.00")
        parsed = parse_reply(_reply(
            [_entry("a", "row", "DSSA")], None), lines)
        with pytest.raises(ModelFailure) as caught:
            resolve_selection(lines, parsed, ledger=_NoRules(),
                              statement_type="credit_card")
        assert caught.value.code == "MODEL_OUTPUT"
        assert "ambiguous" in caught.value.detail.lower()

    def test_order_free_month_name_dates_need_no_hint(self):
        rows, _diag = _resolve(
            "05 Nov 2025 COFFEE SHOP 20.00",
            "Nov 08 2025 BOOK SHOP 15.00",
            "Nov 12 TRANSIT 10.00",
            statement_type="credit_card", date_order=None,
            entries=[_entry("a", "row", "DDDSSA"),
                     _entry("b", "row", "DDDSSA"),
                     _entry("c", "row", "DDSA")])
        assert [r["date"] for r in rows] == [
            "2025-11-05", "2025-11-08", "Nov 12"]


# ===========================================================================
# account type, sign rules, balance chain, oracle, content rules
# ===========================================================================

class TestResolution:
    def test_balance_chain_ready_rows_and_oracle(self):
        rows, diag = _resolve(
            "Bank Statement",
            "Opening balance 1,000.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-08 PAYROLL DEPOSIT 30.00 1,010.00",
            "Closing balance 1,010.00",
            statement_type="auto",
            entries=[_entry("b", "opening", "IIA"),
                     _entry("c", "row", "DSSAB"),
                     _entry("d", "row", "DSSAB"),
                     _entry("e", "closing", "IIA")])
        assert diag["oracle"] == "balance_chain"
        assert diag["opening_balance"] == D("1000.00")
        assert diag["closing_balance"] == D("1010.00")
        assert diag["declared_total"] is None
        assert diag["rows_on_document"] == 2
        assert diag["skipped_lines"] == []
        assert diag["balance_mismatches"] == []
        assert [r["amount"] for r in rows] == [D("-20.00"), D("30.00")]
        assert [r["direction"] for r in rows] == ["outflow", "inflow"]
        assert [r["balance_check"] for r in rows] == ["ok", "ok"]
        assert [r["statement_balance"] for r in rows] == [
            D("980.00"), D("1010.00")]
        assert diag["producer"] == "model"

    def test_balance_chain_mismatch_sets_needs_check_and_counts(self):
        rows, diag = _resolve(
            "Bank Statement",
            "Opening balance 1,000.00",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-08 PAYROLL DEPOSIT 30.00 1,020.00",
            "Closing balance 1,020.00",
            statement_type="auto",
            entries=[_entry("b", "opening", "IIA"),
                     _entry("c", "row", "DSSAB"),
                     _entry("d", "row", "DSSAB"),
                     _entry("e", "closing", "IIA")])
        assert diag["oracle"] == "balance_chain"
        assert [r["balance_check"] for r in rows] == ["ok", "mismatch"]
        # The mismatch keeps the printed amount and records the delta detail.
        assert rows[1]["amount"] == D("30.00")
        assert "statement balance moved by 40.00" in rows[1]["balance_check_detail"]
        assert len(diag["balance_mismatches"]) == 1
        entry = diag["balance_mismatches"][0]
        assert entry["date"] == "2025-11-08"
        assert entry["description"] == "PAYROLL DEPOSIT"
        assert "40.00" in entry["detail"]

    def test_balance_chain_without_an_opening_balance_is_unverified(self):
        rows, diag = _resolve(
            "Bank Statement",
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "Closing balance 980.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSSAB"),
                     _entry("c", "closing", "IIA")])
        assert diag["oracle"] == "none"
        assert diag["opening_balance"] is None
        assert rows[0]["balance_check"] == "unverified"
        assert diag["balance_mismatches"] == []

    def test_statement_total_oracle_and_declared_total(self):
        rows, diag = _resolve(
            "Credit Card",
            "Total purchases 120.00",
            "2025-11-05 COFFEE SHOP 20.00",
            "2025-11-08 GROCERY STORE 30.00",
            "2025-11-12 TRANSIT PASS 70.00",
            statement_type="auto",
            entries=[_entry("b", "total", "IIA"),
                     _entry("c", "row", "DSSA"),
                     _entry("d", "row", "DSSA"),
                     _entry("e", "row", "DSSA")])
        assert diag["oracle"] == "statement_total"
        assert diag["declared_total"] == D("120.00")
        assert diag["opening_balance"] is None
        assert diag["closing_balance"] is None
        assert diag["rows_on_document"] == 3
        assert [r["amount"] for r in rows] == [D("20.00"), D("30.00"), D("70.00")]
        assert [r["direction"] for r in rows] == ["outflow"] * 3
        assert all(r["balance_check"] == "unverified" for r in rows)

    def test_no_oracle_when_no_total_and_no_opening(self):
        _rows, diag = _resolve(
            "Credit Card",
            "2025-11-05 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSSA")])
        assert diag["oracle"] == "none"
        assert diag["declared_total"] is None

    def test_unparseable_validation_amount_is_ignored_without_an_oracle(self):
        rows, diag = _resolve(
            "Credit Card",
            "Total purchases 1,000.00.00",
            "2025-11-05 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "total", "IIA"),
                     _entry("c", "row", "DSSA")])
        assert len(rows) == 1
        assert diag["oracle"] == "none"
        assert diag["declared_total"] is None
        assert diag["skipped_lines"] == []

    def test_zero_amount_is_skipped(self):
        rows, diag = _resolve(
            "Credit Card",
            "2025-11-05 FREE SAMPLE 0.00",
            "2025-11-06 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSSA"),
                     _entry("c", "row", "DSSA")])
        assert len(rows) == 1
        assert diag["skipped_lines"] == [{
            "line": "b", "code": ZERO_AMOUNT, "reason": "amount is zero"}]

    def test_amount_unparseable_fires_only_when_the_decimal_is_none(self):
        # "1,000.00.00" is money-shaped (matches the token predicate) but the
        # money parser returns None -> AMOUNT_UNPARSEABLE, never MODEL_ROW_INVALID.
        rows, diag = _resolve(
            "Credit Card",
            "2025-11-05 ODD AMOUNT 1,000.00.00",
            "2025-11-06 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSSA"),
                     _entry("c", "row", "DSSA")])
        assert len(rows) == 1
        assert diag["skipped_lines"] == [{
            "line": "b", "code": AMOUNT_UNPARSEABLE,
            "reason": "amount could not be read"}]

    def test_credit_card_negative_rows_are_unsupported(self):
        # A negative printed amount on a credit-card layout (no CR/DR marker,
        # so infer_sign_rule chooses credit_card_charges) is a credit/payment
        # row: skipped UNSUPPORTED_CREDIT_ROW, never posted.
        rows, diag = _resolve(
            "Credit Card",
            "2025-11-05 PAYMENT -45.00",
            "2025-11-06 REFUND -10.00",
            "2025-11-08 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSA"),
                     _entry("c", "row", "DSA"),
                     _entry("d", "row", "DSSA")])
        assert len(rows) == 1
        assert rows[0]["amount"] == D("20.00")
        assert rows[0]["direction"] == "outflow"
        assert [s["code"] for s in diag["skipped_lines"]] == [
            UNSUPPORTED_CREDIT_ROW, UNSUPPORTED_CREDIT_ROW]
        assert all("credit/payment" in s["reason"] for s in diag["skipped_lines"])

    def test_cr_dr_marker_on_a_card_selects_cr_dr_by_the_existing_helper(self):
        # D2's sign rule is the existing infer_sign_rule with the row amount
        # texts (markers included): any CR/DR marker makes the rule cr_dr, so
        # the printed sign is kept (the marker is not silently dropped).  The
        # UNSUPPORTED_CREDIT_ROW branch for a CR marker applies only under
        # credit_card_charges; a marker is what selects cr_dr.
        rows, diag = _resolve(
            "Credit Card",
            "2025-11-05 PAYMENT 45.00 CR",
            "2025-11-08 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSAI"),
                     _entry("c", "row", "DSSA")])
        assert [r["amount"] for r in rows] == [D("45.00"), D("20.00")]
        assert diag["skipped_lines"] == []
        assert diag["oracle"] == "none"

    def test_undeterminable_account_type_is_model_unresolved(self):
        lines = _doc_lines("Statement", "2025-11-05 COFFEE SHOP 20.00")
        parsed = parse_reply(_reply(
            [_entry("b", "row", "DSSA")]), lines)
        with pytest.raises(ModelFailure) as caught:
            resolve_selection(lines, parsed, ledger=_NoRules(),
                              statement_type="auto")
        assert caught.value.code == "MODEL_UNRESOLVED"

    def test_undeterminable_sign_rule_is_model_unresolved(self):
        # A bank layout with neither a balance column nor CR/DR markers has no
        # safe sign: the helper raises LAYOUT_UNRESOLVED -> MODEL_UNRESOLVED.
        lines = _doc_lines("Bank Statement",
                           "2025-11-05 COFFEE SHOP 20.00")
        parsed = parse_reply(_reply(
            [_entry("b", "row", "DSSA")]), lines)
        with pytest.raises(ModelFailure) as caught:
            resolve_selection(lines, parsed, ledger=_NoRules(),
                              statement_type="auto")
        assert caught.value.code == "MODEL_UNRESOLVED"

    def test_zero_rows_is_model_unresolved(self):
        lines = _doc_lines("Credit Card", "2025-11-05 COFFEE SHOP 20.00")
        parsed = parse_reply(_reply([], "dmy"), lines)
        with pytest.raises(ModelFailure) as caught:
            resolve_selection(lines, parsed, ledger=_NoRules(),
                              statement_type="credit_card")
        assert caught.value.code == "MODEL_UNRESOLVED"
        assert "no transaction rows" in caught.value.detail.lower()

    def test_currency_is_inferred_from_the_title_text(self):
        rows, diag = _resolve(
            "Credit Card (USD)",
            "2025-11-05 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSSA")])
        assert rows[0]["statement_currency"] == "USD"
        # title_text is the first three non-empty lines' text; "US$" on line 3
        # is still inside the title area.
        rows2, _diag2 = _resolve(
            "Credit Card",
            "Statement",
            "All amounts in US$",
            "2025-11-05 COFFEE SHOP 20.00",
            statement_type="auto",
            entries=[_entry("d", "row", "DSSA")])
        assert rows2[0]["statement_currency"] == "USD"


# ===========================================================================
# census
# ===========================================================================

class TestCensus:
    def test_candidate_needs_both_a_date_shape_and_a_money_token(self):
        lines = _doc_lines(
            "2025-11-05 COFFEE SHOP 20.00 980.00",   # candidate
            "2025-11-06 NO MONEY HERE",               # date, no money
            "Opening balance 1,000.00",               # money, no date
            "Nov 08 2025 GROCERY STORE 45.00",        # candidate (month name)
            "TOTAL FITNESS 05/11/2025 20.00",         # candidate: not a summary
            "Page 1 of 1",                            # footer
            "Card number 1234",                       # footer
        )
        assert census_candidates(lines) == 3

    def test_summary_phrases_are_excluded(self):
        phrases = [
            "Opening balance as of 2025-11-01 1,000.00",
            "Closing balance 2025-11-01 1,000.00",
            "Previous balance 2025-11-01 1,000.00",
            "Balance brought forward 2025-11-01 1,000.00",
            "Balance carried forward 2025-11-01 1,000.00",
            "New balance 2025-11-01 1,000.00",
            "Payment due date 2025-12-01 1,000.00",
            "Minimum payment 2025-12-01 25.00",
            "Statement period 2025-11-01 1,000.00",
            "Amount due 2025-12-01 1,000.00",
            "Total purchases 2025-11-01 120.00",
            "Total payments 2025-11-01 120.00",
            "Total amount 2025-11-01 120.00",
            "Total due 2025-11-01 120.00",
            "Total for 2025-11-01 120.00",
        ]
        assert census_candidates(_doc_lines(*phrases)) == 0

    def test_bare_total_rule(self):
        # Bare "total" only as the first word with no other alphabetic word
        # before the first money token.
        assert census_candidates(_doc_lines("Total 1,234.56 2025-11-05")) == 0
        assert census_candidates(_doc_lines("Total 2025-11-05 20.00")) == 0
        # TOTAL FITNESS has another alphabetic word before the first money
        # token: it stays a candidate.
        assert census_candidates(_doc_lines(
            "TOTAL FITNESS 05/11/2025 20.00")) == 1
        assert census_candidates(_doc_lines(
            "Total fees 2025-11-05 5.00")) == 1

    def test_footers_are_excluded_even_with_a_date_and_money(self):
        assert census_candidates(_doc_lines(
            "Page 1 of 1 2025-11-05 20.00",
            "Card number 1234 2025-11-05 20.00")) == 0

    def test_no_title_area_exclusion(self):
        # A date+money line in the first three lines is still a candidate; the
        # title area is only the title_text for account/type/currency.
        lines = _doc_lines(
            "2025-11-05 COFFEE SHOP 20.00 980.00",
            "2025-11-06 GROCERY STORE 45.00 935.00",
            "2025-11-08 PAYROLL 30.00 965.00",
        )
        assert census_candidates(lines) == 3

    def test_model_validation_lines_are_not_excluded(self):
        # A date+money line the model marks as a total still counts: the model
        # cannot shrink its own denominator; the shortfall shows the miss.
        rows, diag = _resolve(
            "Credit Card",
            "2025-11-05 COFFEE SHOP 20.00",
            "2025-11-06 1,000.00",
            statement_type="auto",
            entries=[_entry("b", "row", "DSSA"),
                     _entry("c", "total", "IA")])
        assert len(rows) == 1
        assert diag["rows_on_document"] == 2
        assert diag["oracle"] == "statement_total"
        assert diag["declared_total"] == D("1000.00")


# ===========================================================================
# extract_with_model: caps, retry, notify, diagnostics, failures
# ===========================================================================

class TestExtractWithModel:
    def test_extract_returns_rows_and_the_diagnostics_contract(self, tmp_path):
        pdf = _write_pdf(tmp_path / "bank.pdf", [
            ["Bank", "Statement"],
            ["Opening", "balance", "1,000.00"],
            ["2025-11-05", "COFFEE", "SHOP", "20.00", "980.00"],
            ["Closing", "balance", "980.00"],
        ])
        runtime = _FakeRuntime(replies=[_reply([
            _entry("b", "opening", "IIA"),
            _entry("c", "row", "DSSAB"),
            _entry("d", "closing", "IIA"),
        ])])
        rows, diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, bank="northbank", statement_type="auto")
        assert len(rows) == 1
        assert rows[0]["description"] == "COFFEE SHOP"
        assert rows[0]["amount"] == D("-20.00")
        for key in (
            "producer", "bank", "statement_type", "skipped_lines",
            "balance_mismatches", "opening_balance", "closing_balance",
            "declared_total", "rows_on_document", "oracle", "model_id",
            "prompt_version", "model_timing", "model_memory",
        ):
            assert key in diagnostics, key
        assert diagnostics["producer"] == "model"
        assert diagnostics["bank"] == "northbank"
        assert diagnostics["oracle"] == "balance_chain"
        assert diagnostics["rows_on_document"] == 1
        assert diagnostics["opening_balance"] == D("1000.00")
        assert diagnostics["model_id"] == "fake-model"
        assert diagnostics["prompt_version"] == PROMPT_VERSION == "2"
        assert diagnostics["model_timing"] == {
            "hash_s": 0.0, "startup_s": 0.0, "chat_s": 0.05,
            "constrained": True}
        assert diagnostics["model_memory"] == {
            "peak_total_mb": 12.5, "peak_commit_mb": 8.0,
            "peak_working_set_mb": 4.5, "samples": 3}
        assert runtime.begin_calls == 1
        assert runtime.calls[0]["max_tokens"] == 4096
        assert runtime.calls[0]["system"] == SYSTEM_PROMPT

    def test_notify_emits_the_reading_stage_before_the_request(self, tmp_path):
        pdf = _write_pdf(tmp_path / "notify.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        runtime = _FakeRuntime(replies=[_reply([
            _entry("b", "row", "DSA")])])
        messages = []
        extract_with_model(pdf, _NoRules(), runtime,
                           statement_type="credit_card",
                           notify=messages.append)
        assert messages == ["Reading notify.pdf with the local model…"]
        # Nothing is emitted before an over-cap refusal.
        messages2 = []
        config = SimpleNamespace(
            max_lines=1, max_prompt_chars=60000, max_output_tokens=10,
            json_mode=True)
        runtime2 = _FakeRuntime(config=config)
        with pytest.raises(ModelFailure):
            extract_with_model(pdf, _NoRules(), runtime2,
                               statement_type="credit_card",
                               notify=messages2.append)
        assert messages2 == []

    def test_a_151_line_document_abstains_before_any_request(self, tmp_path):
        lines = [["line"] for _ in range(151)]
        pdf = _write_pdf(tmp_path / "over_lines.pdf", lines)
        runtime = _FakeRuntime(replies=[_reply([], "dmy")])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime,
                               statement_type="credit_card")
        assert caught.value.code == "MODEL_UNRESOLVED"
        assert "151" in caught.value.detail and "150" in caught.value.detail
        assert runtime.calls == []
        assert caught.value.diagnostics is not None
        assert caught.value.diagnostics["model_timing"]["chat_s"] is None

    def test_a_150_line_document_is_not_over_the_line_cap(self, tmp_path):
        lines = [["Credit", "Card"]] + [["line"] for _ in range(148)]
        lines.append(["2025-11-05", "COFFEE", "20.00"])
        assert len(lines) == 150
        pdf = _write_pdf(tmp_path / "at_cap.pdf", lines)
        runtime = _FakeRuntime(replies=[_reply([
            _entry("et", "row", "DSA")])])
        rows, diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, statement_type="credit_card")
        assert len(rows) == 1
        assert diagnostics["model_timing"]["chat_s"] == 0.05

    def test_a_prompt_over_the_character_cap_abstains_before_any_request(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "over_chars.pdf", [
            ["Credit", "Card"],
            ["2025-11-05", "COFFEE", "SHOP", "20.00"],
        ])
        config = SimpleNamespace(
            max_lines=150, max_prompt_chars=60, max_output_tokens=10,
            json_mode=True)
        runtime = _FakeRuntime(replies=[_reply([
            _entry("b", "row", "DSSA")])], config=config)
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime,
                               statement_type="credit_card")
        assert caught.value.code == "MODEL_UNRESOLVED"
        assert "character" in caught.value.detail.lower()
        assert runtime.calls == []

    def test_a_digit_reply_is_retried_once_with_the_correction_hint(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "retry.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        payload = render_document_lines(pe.read_document_lines(pdf))
        bad = '{"date_order":"dmy","rows":[],"confidence":1}'
        good = _reply([_entry("b", "row", "DSA")])
        runtime = _FakeRuntime(replies=[bad, good])
        rows, diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, statement_type="credit_card")
        assert len(rows) == 1
        assert len(runtime.calls) == 2
        assert runtime.calls[0]["user"] == payload
        assert runtime.calls[1]["user"] == payload + CORRECTION_HINT
        assert "COFFEE" not in CORRECTION_HINT
        # Both requests are counted in the document's chat time.
        assert diagnostics["model_timing"]["chat_s"] == pytest.approx(0.10)

        # A second failure raises MODEL_OUTPUT for the file.
        runtime2 = _FakeRuntime(replies=[
            '{"date_order":"dmy","rows":[],"confidence":1}',
            '{"date_order":"dmy","rows":[],"confidence":2}'])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime2,
                               statement_type="credit_card")
        assert caught.value.code == "MODEL_OUTPUT"
        assert len(runtime2.calls) == 2
        assert "digit" in caught.value.detail.lower()
        assert "COFFEE" not in caught.value.detail
        assert caught.value.diagnostics["model_timing"]["chat_s"] == pytest.approx(0.10)

    def test_malformed_json_is_retried_once_then_model_output(self, tmp_path):
        pdf = _write_pdf(tmp_path / "malformed.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        good = _reply([_entry("b", "row", "DSA")])
        runtime = _FakeRuntime(replies=["not json", good])
        rows, _diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, statement_type="credit_card")
        assert len(rows) == 1
        assert len(runtime.calls) == 2
        runtime2 = _FakeRuntime(replies=["not json", "still not json"])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime2,
                               statement_type="credit_card")
        assert caught.value.code == "MODEL_OUTPUT"
        assert "JSON" in caught.value.detail
        assert len(runtime2.calls) == 2

    def test_wrong_top_level_shape_is_retried_once_then_model_output(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "shape.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        runtime = _FakeRuntime(replies=['{"date_order":"dmy"}',
                                        '{"date_order":"dmy","rows":{}}'])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime,
                               statement_type="credit_card")
        assert caught.value.code == "MODEL_OUTPUT"
        assert len(runtime.calls) == 2

    def test_one_sloppy_entry_costs_that_entry_only(self, tmp_path):
        pdf = _write_pdf(tmp_path / "sloppy.pdf", [
            ["Credit", "Card"],
            ["2025-11-05", "COFFEE", "SHOP", "20.00"],
            ["2025-11-08", "BOOKS", "15.00"],
        ])
        # line c has 3 words (date, BOOKS, 15.00); a two-letter role string is
        # a structural problem for that entry only.
        runtime = _FakeRuntime(replies=[_reply([
            _entry("b", "row", "DSSA"),
            _entry("c", "row", "DS"),
        ])])
        rows, diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, statement_type="credit_card")
        assert len(rows) == 1
        assert rows[0]["description"] == "COFFEE SHOP"
        assert diagnostics["skipped_lines"] == [{
            "line": "c", "code": MODEL_ROW_INVALID,
            "reason": "role string length does not match the line's word count"}]
        assert diagnostics["rows_on_document"] == 2

    def test_text_less_pdf_raises_no_text_layer_without_a_request(self, tmp_path):
        from reportlab.pdfgen import canvas

        pdf = tmp_path / "scanned.pdf"
        canvas_obj = canvas.Canvas(str(pdf), pagesize=(612, 792), invariant=1)
        canvas_obj.rect(100, 100, 200, 200, stroke=1, fill=0)
        canvas_obj.showPage()
        canvas_obj.save()
        runtime = _FakeRuntime(replies=[_reply([_entry("a", "row", "DSA")])])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime,
                               statement_type="credit_card")
        assert caught.value.code == "NO_TEXT_LAYER"
        assert str(caught.value) == NO_TEXT_LAYER_MESSAGE
        assert caught.value.message == NO_TEXT_LAYER_MESSAGE
        assert runtime.calls == []

    def test_runtime_failures_propagate_with_their_codes_and_diagnostics(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "fail.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        for code in ("MODEL_TIMEOUT", "MODEL_MEMORY", "MODEL_UNAVAILABLE",
                     "MODEL_CANCELLED", "MODEL_UNRESOLVED"):
            error = ModelFailure(code, "scripted failure")
            runtime = _FakeRuntime(error=error)
            with pytest.raises(ModelFailure) as caught:
                extract_with_model(pdf, _NoRules(), runtime,
                                   statement_type="credit_card")
            assert caught.value is error
            assert caught.value.diagnostics is not None
            assert caught.value.diagnostics["model_timing"]["chat_s"] == 0.05
            assert caught.value.diagnostics["model_memory"]["peak_total_mb"] == 12.5

    def test_start_failure_has_no_chat_time(self, tmp_path):
        pdf = _write_pdf(tmp_path / "startfail.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        error = ModelFailure("MODEL_UNAVAILABLE", "child exited before it was ready")
        runtime = _FakeRuntime(error=error, fail_before_send=True)
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime,
                               statement_type="credit_card")
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert caught.value.diagnostics["model_timing"]["chat_s"] is None
        assert caught.value.diagnostics["model_timing"]["hash_s"] == 0.0

    def test_cancel_before_the_request_raises_cancelled(self, tmp_path):
        pdf = _write_pdf(tmp_path / "cancel.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        runtime = _FakeRuntime(replies=[_reply([_entry("b", "row", "DSA")])])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime,
                               statement_type="credit_card",
                               cancel=lambda: True)
        assert caught.value.code == "MODEL_CANCELLED"
        assert runtime.calls == []
        assert caught.value.diagnostics["model_timing"]["chat_s"] is None


# ===========================================================================
# mapping, profile-stable ids, sign-loop equivalence, privacy, import order
# ===========================================================================

class TestMappingAndPrivacy:
    def test_model_failure_maps_to_unsupported_statement_error_with_last_diagnostics(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "mapped.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        error = ModelFailure("MODEL_OUTPUT", "reply contains a digit")
        runtime = _FakeRuntime(error=error)
        source = row_source.ModelRowSource(runtime=runtime)
        with pytest.raises(UnsupportedStatementError) as caught:
            source.parse(pdf, _NoRules(), statement_type="credit_card")
        assert caught.value.code == "MODEL_OUTPUT"
        assert str(caught.value) == str(error) == error.message
        assert source.last_diagnostics is not None
        rows, diagnostics = source.last_diagnostics
        assert rows == []
        assert diagnostics["model_timing"]["chat_s"] == 0.05
        assert diagnostics["producer"] == "model"

    def test_configured_model_row_source_returns_rows_and_last_diagnostics(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "ok.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "20.00"]])
        runtime = _FakeRuntime(replies=[_reply([_entry("b", "row", "DSA")])])
        source = row_source.ModelRowSource(runtime=runtime)
        rows, diagnostics = source.parse(
            pdf, _NoRules(), statement_type="credit_card")
        assert len(rows) == 1
        assert source.last_diagnostics == (rows, diagnostics)
        assert source.producer_name == "model"

    def test_log_privacy_failure_and_skipped_lines_and_logs_carry_no_statement_text(
            self, tmp_path, caplog):
        secret = "SECRET MERCHANT"
        pdf = _write_pdf(tmp_path / "private.pdf", [
            ["Credit", "Card"],
            ["2025-11-05", secret, "NAME", "20.00"],
            ["2025-11-08", "BOOKS", "15.00"],
        ])
        caplog.set_level(logging.DEBUG)
        # A sloppy entry: the skipped line must name the rule and the line id,
        # never the statement words.
        runtime = _FakeRuntime(replies=[_reply([
            _entry("b", "row", "DSSSA"),
            _entry("c", "row", "DS"),
        ])])
        rows, diagnostics = extract_with_model(
            pdf, _NoRules(), runtime, statement_type="credit_card",
            notify=lambda message: None)
        assert len(rows) == 1
        skipped_text = json.dumps(diagnostics["skipped_lines"])
        assert "SECRET" not in skipped_text
        assert "MERCHANT" not in skipped_text
        assert "BOOKS" not in skipped_text
        assert "15.00" not in skipped_text
        # A whole-reply failure: the detail and the user message are free of
        # statement text.
        runtime2 = _FakeRuntime(replies=[
            '{"date_order":"dmy","rows":[],"confidence":1}',
            '{"date_order":"dmy","rows":[],"confidence":2}'])
        with pytest.raises(ModelFailure) as caught:
            extract_with_model(pdf, _NoRules(), runtime2,
                               statement_type="credit_card",
                               notify=lambda message: None)
        assert "SECRET" not in caught.value.detail
        assert "MERCHANT" not in caught.value.detail
        assert "SECRET" not in str(caught.value)
        assert "SECRET" not in json.dumps(caught.value.diagnostics)
        # Only the model modules' own log records are judged; pdfminer emits
        # its own debug trace of the PDF objects while reading the file.
        logged = "\n".join(
            record.getMessage() for record in caplog.records
            if record.name.startswith(("model_extract", "model_runtime",
                                       "row_source")))
        assert "SECRET" not in logged
        assert "MERCHANT" not in logged
        assert "20.00" not in logged
        # The prompt itself carries the source text (it must); the reply never
        # appears in diagnostics.
        assert "SECRET MERCHANT" in runtime.calls[0]["user"]
        assert "confidence" not in json.dumps(diagnostics)


def _profile_ids(*, roles, pdf_path, tmp_path, name, extra_reply=None):
    """Run one scripted model profile through the real worksheet and return
    (id set, description, amount) under the existing fingerprint formula."""
    reply_rows = [_entry("b", "row", roles)]
    if extra_reply:
        reply_rows.extend(extra_reply)
    runtime = _FakeRuntime(replies=[_reply(reply_rows)])
    source = row_source.ModelRowSource(runtime=runtime)
    gl = GeneralLedger(str(tmp_path / f"{name}.db"), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    try:
        data = prepare_worksheet(
            [str(pdf_path)], gl, row_source=source,
            statement_type="credit_card")
    finally:
        gl.close()
    return (
        {row.imported_id for row in data.rows},
        [row.tx["description"] for row in data.rows],
        [row.tx["amount"] for row in data.rows],
    )


class TestFingerprintProfiles:
    def test_two_profiles_with_the_same_date_and_amount_words_share_ids(
            self, tmp_path):
        pdf = _write_pdf(tmp_path / "profile.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "SHOP", "20.00"]])
        # Same row line, same D word and same A word; only the role letters
        # inside the description span differ (S S vs I I).
        ids_s, desc_s, amount_s = _profile_ids(
            roles="DSSA", pdf_path=pdf, tmp_path=tmp_path, name="profile_s")
        ids_i, desc_i, amount_i = _profile_ids(
            roles="DIIA", pdf_path=pdf, tmp_path=tmp_path, name="profile_i")
        assert desc_s == desc_i == ["COFFEE SHOP"]
        assert amount_s == amount_i == [D("20.00")]
        assert len(ids_s) == 1
        assert ids_s == ids_i
        # The id is the existing formula: file_key::date::desc[:40]::amount::occurrence.
        file_key = hashlib.sha256(Path(pdf).read_bytes()).hexdigest()[:16]
        expected = f"{file_key}::2025-11-05::COFFEE SHOP::20.00::0"
        assert ids_s == {expected}

    def test_a_profile_selecting_a_different_amount_word_changes_the_id(
            self, tmp_path):
        # A card row with two money-shaped words: A on the first (20.00) vs
        # on the second (5.00) changes the amount, the description extent and
        # therefore the id (R4).  (The card layout's sign rule accepts it.)
        pdf = _write_pdf(tmp_path / "different.pdf", [
            ["Credit", "Card"], ["2025-11-05", "COFFEE", "SHOP", "20.00", "5.00"]])
        ids_first, desc_first, amount_first = _profile_ids(
            roles="DSSAI", pdf_path=pdf, tmp_path=tmp_path,
            name="first")
        ids_second, desc_second, amount_second = _profile_ids(
            roles="DSSIA", pdf_path=pdf, tmp_path=tmp_path,
            name="second")
        assert desc_first == ["COFFEE SHOP"]
        assert amount_first == [D("20.00")]
        assert desc_second == ["COFFEE SHOP 20.00"]
        assert amount_second == [D("5.00")]
        assert ids_first != ids_second


class TestSignLoopEquivalence:
    """Feed the same raw rows through the positional engine and the duplicated
    model sign/balance loop; ``balance_check`` and the worksheet states must
    agree."""

    def _model_reply(self, pdf):
        lines = pe.read_document_lines(pdf)
        entries = []
        for index, line in enumerate(lines):
            words = [word["text"] for word in line["words"]]
            text = line["text"]
            identifier = line_id(index)
            if text.startswith("Opening balance"):
                entries.append(_entry(
                    identifier, "opening", "I" * (len(words) - 1) + "A"))
            elif text.startswith("Closing balance"):
                entries.append(_entry(
                    identifier, "closing", "I" * (len(words) - 1) + "A"))
            elif words and DATE_RE.match(words[0]):
                description_count = len(words) - 3
                entries.append(_entry(
                    identifier, "row",
                    "D" + "S" * description_count + "AB"))
        return entries

    def _run_case(self, tmp_path, name, *, rows, opening, closing):
        pdf = _write_columns_pdf(
            tmp_path / f"{name}.pdf",
            title="Bank Statement",
            header=[("date", "Date"), ("description", "Description"),
                    ("amount", "Amount"), ("balance", "Balance")],
            rows=rows, opening=opening, closing=closing)
        # Positional engine: template-less inference (title -> BANK, balance
        # column -> balance_chain, opening balance present/absent).
        positional_rows, positional_diag = pe.extract_statement(
            pdf, _NoRules(), template=None, statement_type="auto", bank=None)

        # Model path: the same document lines, selected with the same rows.
        lines = pe.read_document_lines(pdf)
        entries = self._model_reply(pdf)
        parsed = parse_reply(_reply(entries, "ymd"), lines)
        model_rows, model_diag = resolve_selection(
            lines, parsed, ledger=_NoRules(), statement_type="auto", bank=None)

        # Same raw row outcomes: amount, balance, balance_check, detail.
        assert len(model_rows) == len(positional_rows) == len(rows)
        for model_row, positional_row in zip(model_rows, positional_rows):
            for key in ("date", "amount", "description", "direction",
                        "contra_account", "balance_check",
                        "balance_check_detail", "statement_balance"):
                assert model_row[key] == positional_row[key], (name, key)
        for key in ("opening_balance", "closing_balance", "declared_total",
                    "oracle"):
            assert model_diag[key] == positional_diag[key], (name, key)
        assert len(model_diag["balance_mismatches"]) == len(
            positional_diag["balance_mismatches"])
        for model_mm, positional_mm in zip(
                model_diag["balance_mismatches"],
                positional_diag["balance_mismatches"]):
            assert model_mm == positional_mm

        # Same worksheet states through the unchanged prepare_worksheet.
        positional_data = _prepare(
            pdf, positional_rows, positional_diag, tmp_path, f"{name}_pos")
        model_data = _prepare(
            pdf, model_rows, model_diag, tmp_path, f"{name}_model")
        assert [row.state for row in model_data.rows] == [
            row.state for row in positional_data.rows]
        assert [row.tx["amount"] for row in model_data.rows] == [
            row.tx["amount"] for row in positional_data.rows]
        assert [row.tx["balance_check"] for row in model_data.rows] == [
            row.tx["balance_check"] for row in positional_data.rows]
        return model_data, positional_data, model_diag, positional_diag

    def test_consistent_balance_chain_agrees_and_is_ready(self, tmp_path):
        model_data, _positional, model_diag, positional_diag = self._run_case(
            tmp_path, "chain_ok",
            rows=[
                {"date": "2025-11-05", "description": "COFFEE SHOP",
                 "amount": "20.00", "balance": "980.00"},
                {"date": "2025-11-08", "description": "PAYROLL DEPOSIT",
                 "amount": "30.00", "balance": "1,010.00"},
            ],
            opening="Opening balance 1,000.00",
            closing="Closing balance 1,010.00")
        assert model_diag["oracle"] == positional_diag["oracle"] == "balance_chain"
        assert [row.state for row in model_data.rows] == [READY, READY]
        assert [row.tx["amount"] for row in model_data.rows] == [
            D("-20.00"), D("30.00")]

    def test_mismatched_balance_chain_agrees_and_is_needs_check(self, tmp_path):
        model_data, _positional, model_diag, _positional_diag = self._run_case(
            tmp_path, "chain_mismatch",
            rows=[
                {"date": "2025-11-05", "description": "COFFEE SHOP",
                 "amount": "20.00", "balance": "980.00"},
                {"date": "2025-11-08", "description": "PAYROLL DEPOSIT",
                 "amount": "30.00", "balance": "1,020.00"},
            ],
            opening="Opening balance 1,000.00",
            closing="Closing balance 1,020.00")
        assert model_diag["oracle"] == "balance_chain"
        assert len(model_diag["balance_mismatches"]) == 1
        assert [row.state for row in model_data.rows] == [READY, NEEDS_CHECK]
        assert model_data.rows[1].tx["amount"] == D("30.00")

    def test_no_opening_balance_agrees_and_is_unverified(self, tmp_path):
        model_data, _positional, model_diag, positional_diag = self._run_case(
            tmp_path, "chain_no_opening",
            rows=[
                {"date": "2025-11-05", "description": "COFFEE SHOP",
                 "amount": "20.00", "balance": "980.00"},
            ],
            opening=None,
            closing="Closing balance 980.00")
        assert model_diag["oracle"] == positional_diag["oracle"] == "none"
        assert [row.state for row in model_data.rows] == [UNVERIFIED]
        # Without an opening balance the chain does not resolve the sign: both
        # implementations keep the printed positive amount and Unverified.
        assert model_data.rows[0].tx["amount"] == D("20.00")


def test_import_order_positional_row_source_model_extract_works():
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
        "import positional_extract\n"
        "import row_source\n"
        "import model_extract\n"
        "assert model_extract.PROMPT_VERSION == '2'\n"
        "from row_source import build_model_row_source, build_row_source\n"
        "assert build_model_row_source is not None\n"
        "print('import-order-ok')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=str(REPO_ROOT),
        capture_output=True, text=True,
        env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})
    assert result.returncode == 0, result.stderr
    assert "import-order-ok" in result.stdout
