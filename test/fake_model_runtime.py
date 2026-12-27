"""Scripted OpenAI-compatible fake local runtime for Local AI Slice 3a tests.

This is a *test helper*, not product code: a stdlib-only child process that
speaks the small OpenAI-compatible surface the local-model runtime expects
(``GET /v1/models`` and ``POST /v1/chat/completions``) and implements a
deterministic selection policy over the prompt's ``DOCUMENT LINES:`` payload.

Policy (``--mode normal``, the default): every line with a date-shaped token
and a money-shaped token is selected as a transaction row -- the date word(s)
get ``D``, the first money word gets ``A``, a second money word gets ``B``, the
words strictly between the date and the first ``A``/``B`` word get ``S`` and
everything else (CR/DR markers, category words) gets ``I``.  Opening / closing
/ total summary lines get ``I`` everywhere except a single ``A`` on their money
word; title, footer and other summary lines are ignored; a word-only line after
a row is a description continuation (all ``S``).  The reply is JSON with
``date_order: "dmy"`` (evidence decides where the document has unambiguous
dates; the hint is used on the ambiguous slashed-date document).  No digit is
ever written into the reply.

Scripted modes (``--mode``):
  normal, digit, malformed, sloppy, omitted, wrong_amount, slow, hog, crash,
  bind_all, redirect, json_400, http_400, http_413, http_500

``--log PATH`` appends one JSON object per event (``serve``, ``models``,
``chat``, ``redirect_target``) so tests can count requests and inspect the
prompt size without reading the child's stdout; ``--pidfile PATH`` records the
child PID (the Job Object parent-kill test); ``--delay``, ``--hog-mb`` and
``--hog-chunk-mb`` tune the ``slow``/``hog`` modes.

Run the script as a child, for example::

    python test/fake_model_runtime.py --host 127.0.0.1 --port 12345 \\
        --weights <ignored> --mode normal --log <tmp>/fake.log
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
_DATE_WORD_RE = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}"
    r"|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}"
    r"|\d{1,2}-(?:" + MONTHS + r")[a-z]*-\d{2,4})$",
    re.IGNORECASE,
)
_MONTH_WORD_RE = re.compile(r"^(?:" + MONTHS + r")[a-z]*$", re.IGNORECASE)
_DAY_WORD_RE = re.compile(r"^\d{1,2},?$")
_YEAR_WORD_RE = re.compile(r"^\d{4}$")
_MONEY_WORD_RE = re.compile(
    r"^[-+(]?\s*(?:US\$|C\$|[$€£])?\s*\d[\d.,]*[.,]\d{2}\s*\)?"
    r"(?:\s*(?:CR|DR))?$",
    re.IGNORECASE,
)
_CR_DR_WORD_RE = re.compile(r"^(?:CR|DR)\.?$", re.IGNORECASE)
_FOOTER_RE = re.compile(r"\bpage\s+\d+\s+of\s+\d+\b", re.IGNORECASE)
_CARD_RE = re.compile(r"\bcard\s+number\b", re.IGNORECASE)

OPENING_PHRASES = ("opening balance", "balance brought forward")
CLOSING_PHRASES = ("closing balance", "balance carried forward", "new balance")
TOTAL_PHRASES = ("total purchases", "total amount", "total due", "total for")
OTHER_SUMMARY_PHRASES = (
    "payment due", "minimum payment", "previous balance", "statement period",
    "amount due", "total payments",
)

#: Lines of the prompt are rendered as ``<id>: <words joined by spaces>``.
_LINE_RE = re.compile(r"^([a-z]+): (.*)$")


# ---------------------------------------------------------------------------
# selection policy
# ---------------------------------------------------------------------------

def parse_prompt_lines(user_text: str) -> list[tuple[str, list[str]]]:
    """The ``(line_id, words)`` pairs of the prompt's DOCUMENT LINES payload."""
    lines: list[tuple[str, list[str]]] = []
    in_payload = False
    for raw in str(user_text or "").splitlines():
        if raw.strip() == "DOCUMENT LINES:":
            in_payload = True
            continue
        if not in_payload:
            continue
        match = _LINE_RE.match(raw)
        if match:
            lines.append((match.group(1), match.group(2).split()))
    return lines


def _date_indices(words: list[str]) -> list[int]:
    for index, word in enumerate(words):
        if _DATE_WORD_RE.match(word):
            return [index]
        if _MONTH_WORD_RE.match(word) and index + 1 < len(words):
            if (
                index + 2 < len(words)
                and _DAY_WORD_RE.match(words[index + 1])
                and _YEAR_WORD_RE.match(words[index + 2])
            ):
                return [index, index + 1, index + 2]
            if _DAY_WORD_RE.match(words[index + 1]):
                return [index, index + 1]
    return []


def _money_indices(words: list[str]) -> list[int]:
    return [
        index for index, word in enumerate(words)
        if _MONEY_WORD_RE.match(word)
    ]


def _is_cr_dr(word: str) -> bool:
    return bool(_CR_DR_WORD_RE.match(word))


def _norm(words: list[str]) -> str:
    return " ".join(words).lower()


def _classify_summary(words: list[str]) -> str | None:
    """``opening`` / ``closing`` / ``total`` / ``skip`` / ``None`` for a line."""
    text = _norm(words)
    if any(phrase in text for phrase in OPENING_PHRASES):
        return "opening"
    if any(phrase in text for phrase in CLOSING_PHRASES):
        return "closing"
    if any(phrase in text for phrase in TOTAL_PHRASES):
        return "total"
    if _FOOTER_RE.search(text) or _CARD_RE.search(text):
        return "skip"
    if any(phrase in text for phrase in OTHER_SUMMARY_PHRASES):
        return "skip"
    # A bare "total" first word with no other alphabetic word before the first
    # money token (the D6 rule) is a total line; "TOTAL FITNESS 05/11/2025
    # 20.00" is not.
    if words and re.sub(r"[^a-z]", "", words[0].lower()) == "total":
        money = _money_indices(words)
        first_money = money[0] if money else len(words)
        alphabetic_before = [
            word for word in words[:first_money]
            if re.search(r"[A-Za-z]", word)
        ]
        if len(alphabetic_before) <= 1:
            return "total"
    return None


def _validation_entry(line_id: str, words: list[str], kind: str) -> dict | None:
    money = _money_indices(words)
    if not money:
        return None
    chosen = money[-1]
    roles = ["I"] * len(words)
    roles[chosen] = "A"
    return {"line": line_id, "kind": kind, "roles": "".join(roles)}


def _row_entry(line_id: str, words: list[str], date_idx: list[int]) -> dict | None:
    last_date = max(date_idx)
    money = [index for index in _money_indices(words) if index > last_date]
    if not money:
        return None
    amount_index = money[0]
    balance_index = money[1] if len(money) > 1 else None
    roles = ["I"] * len(words)
    for index in date_idx:
        roles[index] = "D"
    roles[amount_index] = "A"
    if balance_index is not None:
        roles[balance_index] = "B"
    first_ab = amount_index if balance_index is None else min(
        amount_index, balance_index)
    for index in range(last_date + 1, first_ab):
        if not _is_cr_dr(words[index]):
            roles[index] = "S"
    return {"line": line_id, "kind": "row", "roles": "".join(roles)}


def select_entries(
    lines: list[tuple[str, list[str]]],
) -> list[dict]:
    """The deterministic selection over the prompt's lines."""
    entries: list[dict] = []
    rows_seen = False
    for line_id, words in lines:
        if not words:
            continue
        summary = _classify_summary(words)
        if summary in ("opening", "closing", "total"):
            entry = _validation_entry(line_id, words, summary)
            if entry is not None:
                entries.append(entry)
            continue
        if summary == "skip":
            continue
        date_idx = _date_indices(words)
        if date_idx:
            entry = _row_entry(line_id, words, date_idx)
            if entry is not None:
                entries.append(entry)
                rows_seen = True
                continue
        if rows_seen and not _money_indices(words):
            # A word-only line after a row is a description continuation.
            entries.append({
                "line": line_id, "kind": "cont",
                "roles": "S" * len(words) if words else "",
            })
            continue
    return entries


# ---------------------------------------------------------------------------
# modes
# ---------------------------------------------------------------------------

def _swap_amount_and_balance(entries: list[dict]) -> bool:
    swapped = False
    for entry in entries:
        if entry.get("kind") != "row":
            continue
        roles = entry.get("roles", "")
        if "A" in roles and "B" in roles:
            chars = list(roles)
            amount = chars.index("A")
            balance = chars.index("B")
            chars[amount], chars[balance] = chars[balance], chars[amount]
            entry["roles"] = "".join(chars)
            swapped = True
    return swapped


def _extra_summary_row(
    lines: list[tuple[str, list[str]]], entries: list[dict],
) -> bool:
    """Mis-select the first dated summary line as an extra row (wrong amount)."""
    selected = {entry["line"] for entry in entries}
    for line_id, words in lines:
        if line_id in selected:
            continue
        date_idx = _date_indices(words)
        if not date_idx:
            continue
        last_date = max(date_idx)
        money = [index for index in _money_indices(words) if index > last_date]
        if not money:
            continue
        first_money = money[0]
        roles = ["I"] * len(words)
        for index in date_idx:
            roles[index] = "D"
        roles[first_money] = "A"
        for index in range(last_date + 1, first_money):
            if not _is_cr_dr(words[index]):
                roles[index] = "S"
        entries.append({
            "line": line_id, "kind": "row", "roles": "".join(roles),
        })
        return True
    return False


def _drop_last_row(entries: list[dict]) -> None:
    for index in range(len(entries) - 1, -1, -1):
        if entries[index].get("kind") == "row":
            del entries[index:]
            return


def build_reply(user_text: str, mode: str = "normal") -> str:
    """The assistant content for ``user_text`` under ``mode``."""
    lines = parse_prompt_lines(user_text)
    entries = select_entries(lines)
    if mode == "digit":
        return json.dumps(
            {"date_order": "dmy", "rows": entries, "confidence": 1},
            separators=(",", ":"))
    if mode == "malformed":
        return "I could not express the selection as JSON"
    if mode == "sloppy":
        for entry in entries:
            if entry["kind"] == "row":
                entry["roles"] = entry["roles"][:-1]
                break
    elif mode == "omitted":
        _drop_last_row(entries)
    elif mode == "wrong_amount":
        if not _swap_amount_and_balance(entries):
            _extra_summary_row(lines, entries)
    elif mode in ("slow", "hog", "crash", "http_400", "http_413", "http_500",
                  "json_400", "redirect", "bind_all"):
        pass
    else:
        # normal (and anything unknown) returns the plain selection
        pass
    return json.dumps({"date_order": "dmy", "rows": entries},
                      separators=(",", ":"))


# ---------------------------------------------------------------------------
# HTTP child
# ---------------------------------------------------------------------------

def _append_log(log_path: str | None, record: dict) -> None:
    if not log_path:
        return
    try:
        with open(log_path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError:
        pass


def _make_handler(state: dict):
    log_path = state["log"]
    mode = state["mode"]
    port = state["port"]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # noqa: A002 - stdlib signature
            return  # keep the child quiet (stdout/stderr go to DEVNULL anyway)

        def _send(self, status: int, payload: bytes = b"",
                  content_type: str = "application/json",
                  headers: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if payload:
                self.wfile.write(payload)

        def do_GET(self):  # noqa: N802 - stdlib naming
            if self.path == "/v1/models":
                _append_log(log_path, {"event": "models"})
                body = json.dumps({
                    "object": "list",
                    "data": [{"id": "fake-model", "object": "model"}],
                }).encode("utf-8")
                self._send(200, body)
                return
            if self.path == "/v1/redirect-target":
                _append_log(log_path, {"event": "redirect_target"})
                self._send(200, b'{"ok": true}')
                return
            self._send(404, b'{"error": "not found"}')

        def do_POST(self):  # noqa: N802 - stdlib naming
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                request = json.loads(raw.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                request = {}
            messages = request.get("messages") or []
            user_text = ""
            for message in messages:
                if isinstance(message, dict) and message.get("role") == "user":
                    user_text = str(message.get("content") or "")
            constrained = "response_format" in request
            lines = parse_prompt_lines(user_text)
            _append_log(log_path, {
                "event": "chat",
                "mode": mode,
                "lines": len(lines),
                "prompt_chars": len(user_text),
                "response_format": constrained,
            })

            if mode == "crash":
                os._exit(1)
            if mode == "crash_once":
                # Crash the first child on its first request; a fresh child on
                # the next start finds the marker and answers normally.
                marker = Path(str(log_path or "") + ".crashed")
                if not marker.exists():
                    try:
                        marker.write_text("crashed", encoding="utf-8")
                    except OSError:
                        pass
                    os._exit(1)
            if mode == "redirect":
                target = f"http://127.0.0.1:{port}/v1/redirect-target"
                self._send(
                    302, b"",
                    headers={"Location": target},
                )
                return
            if mode == "http_413":
                self._send(413, b'{"error": "fake-body-marker"}')
                return
            if mode == "http_500":
                self._send(500, b'{"error": "fake-body-marker"}')
                return
            if mode == "http_400":
                self._send(400, b'{"error": "fake-body-marker"}')
                return
            if mode == "json_400" and constrained:
                self._send(400, b'{"error": "fake-body-marker"}')
                return
            if mode == "slow":
                time.sleep(float(state["delay"]))
            if mode == "hog":
                _hog(state)

            reply = build_reply(user_text, mode)
            body = json.dumps({
                "id": "chatcmpl-fake",
                "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": reply},
                    "finish_reason": "stop",
                }],
            }).encode("utf-8")
            self._send(200, body)

    return Handler


def _hog(state: dict) -> None:
    """Grow private commit + working set in chunks until killed or done."""
    target_mb = int(state["hog_mb"])
    chunk_mb = max(1, int(state["hog_chunk_mb"]))
    stored: list[bytearray] = []
    allocated = 0
    while allocated < target_mb:
        size = min(chunk_mb, target_mb - allocated)
        block = bytearray(size * 1024 * 1024)
        # Touch the pages so the working set grows with the private commit.
        block[::4096] = b"\x01" * len(block[::4096])
        stored.append(block)
        allocated += size
        time.sleep(0.04)
    # Hold the memory until the parent kills the child.
    time.sleep(30)


def build_server(host: str, port: int, mode: str, log_path: str | None,
                 delay: float = 5.0, hog_mb: int = 500,
                 hog_chunk_mb: int = 20):
    bind_host = "0.0.0.0" if mode == "bind_all" else host
    state = {
        "mode": mode, "log": log_path, "port": port,
        "delay": delay, "hog_mb": hog_mb, "hog_chunk_mb": hog_chunk_mb,
    }
    handler = _make_handler(state)
    server = ThreadingHTTPServer((bind_host, port), handler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--mode", default="normal")
    parser.add_argument("--weights", default="")
    parser.add_argument("--log", default=None)
    parser.add_argument("--pidfile", default=None)
    parser.add_argument("--delay", type=float, default=5.0)
    parser.add_argument("--hog-mb", type=int, default=500)
    parser.add_argument("--hog-chunk-mb", type=int, default=20)
    args, _unknown = parser.parse_known_args(argv)

    server = build_server(
        args.host, args.port, args.mode, args.log,
        delay=args.delay, hog_mb=args.hog_mb,
        hog_chunk_mb=args.hog_chunk_mb)
    if args.pidfile:
        try:
            Path(args.pidfile).write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass
    _append_log(args.log, {
        "event": "serve", "mode": args.mode, "pid": os.getpid(),
        "port": args.port,
    })
    try:
        server.serve_forever(poll_interval=0.05)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.server_close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
