"""
import_run_log.py ver 0.1
For CogniFinance ver 0.9.73

The small JSON-lines import run log for the pre-write import worksheet
(Local AI Slice 1). Qt-free and outside the ledger writer.

One line records one terminal outcome. The manager builds the line from the
session's worksheet data and post summary and calls ``append_import_run`` after
the merge dialog decision and before the summary box. No amounts, descriptions
or account names are recorded: file names and SHA-256 hashes are plaintext
under ``STATE_DIR``'s owner-only permissions and are not part of the encrypted
ledger or its backups. The log has no hash chain and is not tamper-evident.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone

import config
from worksheet import ALREADY_IMPORTED, POSSIBLE_MATCH, REJECTED

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
DEFAULT_MAX_LINES = 500

__all__ = [
    "DEFAULT_MAX_LINES",
    "SCHEMA_VERSION",
    "append_import_run",
    "build_run_record",
]


def _count_state(rows, state) -> int:
    """Non-dropped rows in ``state``; dropped rows are not counted or logged."""
    return sum(1 for row in rows if row.state == state and not row.dropped)


def build_run_record(outcome, files, data=None, post=None, merged=0) -> dict:
    """Build one run-log record.

    ``files`` is ``[{"name", "sha256"}]`` (sha256 may be None) and is passed by
    the manager; no hashing happens here. Counts come from ``data``/``post``
    when present, else zero/``None``. ``posted`` is ``post.imported`` (it
    includes declined-match posts); ``accepted`` is ``post.accepted`` (the
    total intended: worksheet batch + declined keys); ``rejected_match_posts``
    is ``post.rejected_match_posts``; ``merged`` is the successful-merge count
    (confirmations minus merge errors).
    """
    file_records = list(getattr(data, "files", []) or []) if data is not None else []
    rows = list(getattr(data, "rows", []) or []) if data is not None else []

    if data is not None:
        rows_parsed = sum(int(getattr(record, "rows_parsed", 0) or 0)
                          for record in file_records)
        on_documents = [getattr(record, "rows_on_document", None)
                        for record in file_records]
        if all(value is not None for value in on_documents):
            rows_on_document = sum(int(value) for value in on_documents)
        else:
            rows_on_document = None
        lines_skipped = sum(int(getattr(record, "lines_skipped", 0) or 0)
                            for record in file_records)
        rejected = _count_state(rows, REJECTED)
        already_imported = _count_state(rows, ALREADY_IMPORTED)
        suggested_matches = _count_state(rows, POSSIBLE_MATCH)
        prepare_ms = getattr(data, "prepare_ms", None)
    else:
        rows_parsed = 0
        rows_on_document = None
        lines_skipped = 0
        rejected = 0
        already_imported = 0
        suggested_matches = 0
        prepare_ms = None

    run_id = None
    if data is not None:
        run_id = getattr(data, "run_id", None)
    if not run_id and post is not None:
        run_id = getattr(post, "run_id", None)
    if not run_id:
        run_id = uuid.uuid4().hex

    clean_files = []
    for item in files or []:
        if isinstance(item, dict):
            clean_files.append({"name": item.get("name"),
                                "sha256": item.get("sha256")})

    return {
        "schema_version": SCHEMA_VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_version": getattr(config, "APP_VERSION", None),
        "run_id": run_id,
        "files": clean_files,
        "rows_parsed": rows_parsed,
        "rows_on_document": rows_on_document,
        "lines_skipped": lines_skipped,
        "accepted": int(getattr(post, "accepted", 0) or 0) if post is not None else 0,
        "posted": int(getattr(post, "imported", 0) or 0) if post is not None else 0,
        "rejected": rejected,
        "already_imported": already_imported,
        "suggested_matches": suggested_matches,
        "rejected_match_posts": (
            int(getattr(post, "rejected_match_posts", 0) or 0)
            if post is not None else 0
        ),
        "merged": int(merged or 0),
        "outcome": outcome,
        "prepare_ms": prepare_ms,
        "post_ms": getattr(post, "post_ms", None) if post is not None else None,
    }


def append_import_run(path, record, max_lines: int = DEFAULT_MAX_LINES) -> bool:
    """Append one JSON line; truncate to the newest ``max_lines`` lines.

    Returns True on success. An ``OSError`` is logged on the ``import_run_log``
    logger and returns False: a run-log failure never fails the import.
    """
    try:
        line = json.dumps(record) + "\n"
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line)
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
        if max_lines is not None and len(lines) > max_lines:
            keep = lines[-max_lines:] if max_lines > 0 else []
            with open(path, "w", encoding="utf-8") as handle:
                handle.writelines(keep)
        return True
    except OSError as error:
        logger.warning("Import run log: could not write %s: %s", path, error)
        return False
