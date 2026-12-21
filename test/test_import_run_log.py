"""Local AI Slice 1: the JSON-lines import run log (Qt-free).

Covers the design's "Tests and seams" list for ``import_run_log.py``: record
fields, append, the 500-line cap, a swallowed write failure, no amounts or
descriptions in the line, ``data=None``/``post=None`` defaults,
``rows_on_document`` null on a mixed-oracle run, posted-includes-declined and
accepted-is-total-intended, merged-is-successful-merges-only, and the sandboxed
``config.IMPORT_RUN_LOG_PATH``.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from decimal import Decimal as D

import config
import import_run_log
from import_run_log import append_import_run, build_run_record
from worksheet import (
    ALREADY_IMPORTED,
    POSSIBLE_MATCH,
    READY,
    REJECTED,
    FileRecord,
    PostSummary,
    StagedRow,
    WorksheetData,
    merge_summaries,
)

EXPECTED_KEYS = {
    "schema_version",
    "timestamp",
    "app_version",
    "run_id",
    "files",
    "rows_parsed",
    "rows_on_document",
    "lines_skipped",
    "accepted",
    "posted",
    "rejected",
    "already_imported",
    "suggested_matches",
    "rejected_match_posts",
    "merged",
    "outcome",
    "prepare_ms",
    "post_ms",
}


def _row(key, state, dropped=False):
    return StagedRow(
        row_key=key, file_index=0, file_name="a.pdf", tx={}, parsed_tx={},
        imported_id=f"id-{key}", state=state, dropped=dropped)


def _data(files=None, rows=None, skipped=None, run_id="run-1", prepare_ms=12):
    return WorksheetData(
        run_id=run_id,
        files=files if files is not None else [],
        rows=rows if rows is not None else [],
        skipped_lines=skipped if skipped is not None else [],
        balance_mismatches=[],
        prepare_ms=prepare_ms,
    )


# ---------------------------------------------------------------------------
# record fields
# ---------------------------------------------------------------------------

def test_record_fields_and_counts():
    data = _data(
        files=[
            FileRecord(0, "a.pdf", "aa" * 32, None, rows_parsed=5,
                       rows_on_document=6, lines_skipped=1, shortfall=1,
                       oracle="balance_chain"),
            FileRecord(1, "b.pdf", None, None, rows_parsed=2,
                       rows_on_document=2, lines_skipped=0, shortfall=0,
                       oracle="none"),
        ],
        rows=[
            _row("0:0", READY),
            _row("0:1", READY),
            _row("0:2", REJECTED),
            _row("0:3", REJECTED, dropped=True),   # dropped: not counted/logged
            _row("0:4", ALREADY_IMPORTED),
            _row("0:5", POSSIBLE_MATCH),
        ],
        skipped=[{"file": "a.pdf", "line": "x", "reason": "y"}],
        run_id="run-1",
        prepare_ms=12,
    )
    post = PostSummary(
        run_id="run-1", accepted=4, imported=3,
        refused=[{"file": "a.pdf", "row_key": "0:2", "date": "2026-01-05",
                  "description": "nope", "reason": "ledger said no"}],
        rejected_match_posts=1, cancelled=False, post_ms=7,
    )

    record = build_run_record(
        "posted",
        files=[{"name": "a.pdf", "sha256": "aa" * 32},
               {"name": "b.pdf", "sha256": None}],
        data=data, post=post, merged=2,
    )

    assert set(record) == EXPECTED_KEYS
    assert record["schema_version"] == 1
    assert record["app_version"] == config.APP_VERSION
    assert record["run_id"] == "run-1"
    assert record["outcome"] == "posted"
    assert record["files"] == [
        {"name": "a.pdf", "sha256": "aa" * 32},
        {"name": "b.pdf", "sha256": None},
    ]
    assert record["rows_parsed"] == 7
    assert record["rows_on_document"] == 8
    assert record["lines_skipped"] == 1
    assert record["accepted"] == 4
    assert record["posted"] == 3
    assert record["rejected"] == 1        # the dropped Cannot post row is not counted
    assert record["already_imported"] == 1
    assert record["suggested_matches"] == 1
    assert record["rejected_match_posts"] == 1
    assert record["merged"] == 2
    assert record["prepare_ms"] == 12
    assert record["post_ms"] == 7

    # UTC ISO 8601 timestamp.
    parsed = datetime.fromisoformat(record["timestamp"])
    assert parsed.utcoffset() is not None
    assert parsed.utcoffset().total_seconds() == 0


def test_merged_is_the_successful_merge_count_only():
    data = _data(files=[FileRecord(0, "a.pdf", "aa" * 32, None, 1, 1, 0, 0, "none")],
                 rows=[_row("0:0", READY)])
    zero = build_run_record("duplicates_only", [], data=data, post=None, merged=0)
    two = build_run_record("duplicates_only", [], data=data, post=None, merged=2)

    assert zero["merged"] == 0
    assert two["merged"] == 2
    # Merge errors are a summary concern, not a log field.
    assert "merge_errors" not in zero and "errors" not in zero


def test_posted_includes_declined_match_posts_and_accepted_is_total_intended():
    base = PostSummary("run-9", accepted=2, imported=2, refused=[],
                       rejected_match_posts=0, cancelled=False, post_ms=3)
    declined = PostSummary("run-9", accepted=3, imported=1,
                           refused=[{"file": "a.pdf", "row_key": "0:7",
                                     "date": "2026-01-06", "description": "d",
                                     "reason": "refused"}],
                           rejected_match_posts=1, cancelled=False, post_ms=4)
    merged_post = merge_summaries(base, declined)
    data = _data(
        files=[FileRecord(0, "a.pdf", "aa" * 32, None, 2, 2, 0, 0, "none")],
        rows=[_row("0:0", READY), _row("0:1", POSSIBLE_MATCH)],
        run_id="run-9",
    )

    record = build_run_record(
        "posted", files=[{"name": "a.pdf", "sha256": "aa" * 32}],
        data=data, post=merged_post, merged=0)

    # accepted is the total intended (worksheet batch 2 + declined keys 3);
    # posted includes the declined-match post; rejected_match_posts is its
    # portion of posted.
    assert record["accepted"] == 5
    assert record["posted"] == 3
    assert record["rejected_match_posts"] == 1
    assert record["merged"] == 0


# ---------------------------------------------------------------------------
# missing data / post defaults
# ---------------------------------------------------------------------------

def test_data_none_and_post_none_defaults():
    record = build_run_record(
        "parse_failed", files=[{"name": "bad.pdf", "sha256": None}])

    assert set(record) == EXPECTED_KEYS
    assert record["outcome"] == "parse_failed"
    assert record["files"] == [{"name": "bad.pdf", "sha256": None}]
    assert record["rows_parsed"] == 0
    assert record["rows_on_document"] is None
    assert record["lines_skipped"] == 0
    assert record["accepted"] == 0
    assert record["posted"] == 0
    assert record["rejected"] == 0
    assert record["already_imported"] == 0
    assert record["suggested_matches"] == 0
    assert record["rejected_match_posts"] == 0
    assert record["merged"] == 0
    assert record["prepare_ms"] is None
    assert record["post_ms"] is None
    # A fresh uuid4 hex run id is generated when there is no data or post.
    assert re.fullmatch(r"[0-9a-f]{32}", record["run_id"]), record["run_id"]


def test_data_only_and_post_only_defaults():
    data = _data(
        files=[FileRecord(0, "a.pdf", "aa" * 32, None, 3, 3, 2, 0, "none")],
        rows=[_row("0:0", READY)], run_id="data-run", prepare_ms=5)
    data_only = build_run_record("nothing_to_post", [], data=data)
    assert data_only["run_id"] == "data-run"
    assert data_only["rows_parsed"] == 3
    assert data_only["rows_on_document"] == 3
    assert data_only["lines_skipped"] == 2
    assert data_only["accepted"] == 0
    assert data_only["posted"] == 0
    assert data_only["prepare_ms"] == 5
    assert data_only["post_ms"] is None

    post = PostSummary("post-run", accepted=2, imported=1, refused=[],
                       rejected_match_posts=0, cancelled=False, post_ms=4)
    post_only = build_run_record("posted", [], post=post, merged=1)
    assert post_only["run_id"] == "post-run"
    assert post_only["rows_parsed"] == 0
    assert post_only["rows_on_document"] is None
    assert post_only["lines_skipped"] == 0
    assert post_only["accepted"] == 2
    assert post_only["posted"] == 1
    assert post_only["prepare_ms"] is None
    assert post_only["post_ms"] == 4


def test_rows_on_document_null_on_a_mixed_oracle_run():
    mixed = _data(
        files=[
            FileRecord(0, "bank.pdf", "aa" * 32, None, 5, 5, 0, 0, "balance_chain"),
            FileRecord(1, "card.pdf", "bb" * 32, None, 3, None, 0, None, "none"),
        ],
        rows=[_row("0:0", READY)],
    )
    record = build_run_record("posted", [], data=mixed)
    assert record["rows_on_document"] is None
    assert record["rows_parsed"] == 8

    all_known = _data(
        files=[
            FileRecord(0, "a.pdf", "aa" * 32, None, 5, 5, 0, 0, "balance_chain"),
            FileRecord(1, "b.pdf", "bb" * 32, None, 3, 4, 1, 1, "balance_chain"),
        ],
        rows=[_row("0:0", READY)],
    )
    known = build_run_record("posted", [], data=all_known)
    assert known["rows_on_document"] == 9
    assert known["rows_parsed"] == 8
    assert known["lines_skipped"] == 1


# ---------------------------------------------------------------------------
# append, cap, failure and privacy
# ---------------------------------------------------------------------------

def test_append_import_run_appends_json_lines(tmp_path):
    path = tmp_path / "import_runs.jsonl"
    records = [
        build_run_record("no_rows", [{"name": "a.pdf", "sha256": None}]),
        build_run_record("cancelled_at_dialog", [{"name": "b.pdf", "sha256": "bb"}],
                         post=PostSummary("run-x", 0, 0, [], 0, False, 0)),
    ]

    assert append_import_run(path, records[0]) is True
    assert append_import_run(path, records[1]) is True

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert [json.loads(line) for line in lines] == records


def test_append_import_run_caps_at_500_lines_and_keeps_the_newest(tmp_path):
    path = tmp_path / "import_runs.jsonl"
    for index in range(505):
        record = build_run_record(
            "nothing_to_post", [{"name": "a.pdf", "sha256": None}],
            data=_data(run_id=f"run-{index}"))
        assert append_import_run(path, record) is True

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 500
    kept = [json.loads(line)["run_id"] for line in lines]
    assert kept == [f"run-{index}" for index in range(5, 505)]

    # A smaller cap keeps only the newest max_lines lines.
    small = tmp_path / "small.jsonl"
    for index in range(5):
        record = build_run_record(
            "nothing_to_post", [], data=_data(run_id=f"small-{index}"))
        assert append_import_run(small, record, max_lines=3) is True
    small_kept = [json.loads(line)["run_id"]
                  for line in small.read_text(encoding="utf-8").splitlines()]
    assert small_kept == ["small-2", "small-3", "small-4"]


def test_append_import_run_swallows_and_logs_a_write_failure(tmp_path, caplog):
    record = build_run_record("no_rows", [{"name": "a.pdf", "sha256": None}])
    missing_dir = tmp_path / "does-not-exist" / "import_runs.jsonl"

    with caplog.at_level(logging.WARNING, logger="import_run_log"):
        assert append_import_run(missing_dir, record) is False

    assert any(record_.name == "import_run_log" for record_ in caplog.records)
    assert "could not write" in caplog.text

    # A directory path is not a writable file either: swallowed, not raised.
    with caplog.at_level(logging.WARNING, logger="import_run_log"):
        assert append_import_run(tmp_path, record) is False
    assert any(record_.name == "import_run_log" for record_ in caplog.records)


def test_the_log_line_carries_no_amounts_or_descriptions(tmp_path):
    data = _data(
        files=[FileRecord(0, "stmt.pdf", "a" * 64, None, 1, 1, 0, 0, "balance_chain")],
        rows=[
            StagedRow(
                row_key="0:0", file_index=0, file_name="stmt.pdf",
                tx={"description": "SECRET MERCHANT", "amount": D("123.45")},
                parsed_tx={"description": "SECRET MERCHANT",
                           "amount": D("123.45")},
                imported_id="id", state=READY),
        ],
        run_id="run-privacy",
    )
    post = PostSummary("run-privacy", accepted=1, imported=1, refused=[],
                       rejected_match_posts=0, cancelled=False, post_ms=2)
    record = build_run_record(
        "posted", [{"name": "stmt.pdf", "sha256": "a" * 64}],
        data=data, post=post, merged=0)
    path = tmp_path / "privacy.jsonl"
    assert append_import_run(path, record) is True
    line = path.read_text(encoding="utf-8")

    assert "SECRET MERCHANT" not in line
    assert "123.45" not in line
    loaded = json.loads(line)
    assert set(loaded) == EXPECTED_KEYS
    for forbidden in ("amount", "amounts", "description", "account",
                      "account_name", "errors", "merge_errors"):
        assert forbidden not in loaded


# ---------------------------------------------------------------------------
# conftest sandbox
# ---------------------------------------------------------------------------

def test_import_run_log_path_points_inside_the_sandbox():
    # conftest patches config.IMPORT_RUN_LOG_PATH to the sandbox's
    # security dir; the real user log under SystemState/ must never be hit.
    assert config.IMPORT_RUN_LOG_PATH.name == "import_runs.jsonl"
    assert config.IMPORT_RUN_LOG_PATH.parent == config.SECURITY_DIR
    assert config.IMPORT_RUN_LOG_PATH.parent.exists()
