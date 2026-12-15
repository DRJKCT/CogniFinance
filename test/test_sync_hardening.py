"""Slice 2 #16: sync-server hardening checks."""
import dataclasses
import json

import desktop_sync_server as dss


def test_income_inference_uses_a_valid_account_type():
    patterns = dict(dss.ACCOUNT_TYPE_PATTERNS)
    assert patterns["Income:"] == "Revenue"
    assert patterns["Revenue:"] == "Revenue"
    assert patterns["Income:"] in dss.ACCOUNT_TYPES


def test_fingerprint_is_published_through_one_secure_write(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(dss, "atomic_secure_write",
                        lambda path, data: calls.append((str(path), data)))

    target = str(tmp_path / "paired.json")
    dss._save_paired_phone_fingerprint("AB:CD", target)

    assert len(calls) == 1
    assert json.loads(calls[0][1])["fingerprint"] == "AB:CD"
    assert not (tmp_path / "paired.json.tmp").exists()


def test_sync_context_declares_one_unknown_account_hook():
    names = [field.name for field in dataclasses.fields(dss.SyncContext)]
    assert names.count("on_unknown_accounts") == 1


def test_batch_dedupes_identical_and_rejects_differing_ids():
    same_a = {"transaction_id": "T1", "amount": "10"}
    same_b = {"transaction_id": "T1", "amount": "10"}
    different = {"transaction_id": "T1", "amount": "99"}
    equivalent = lambda a, b: a == b

    deduped, conflict = dss._dedupe_batch([same_a, same_b], equivalent)
    assert conflict is None and deduped == [same_a]

    _deduped, conflict = dss._dedupe_batch([same_a, different], equivalent)
    assert conflict == "T1"
