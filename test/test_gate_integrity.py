"""Gate-integrity ratchet.

The changed surfaces must be collected, and the known legacy debt must match an
explicit allowlist exactly. A new import-time skip or a changed quarantine list
fails the gate instead of silently shrinking coverage.
"""
import re
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent

IMPORT_TIME_SKIP_ALLOWLIST = {
    "test_carryforward.py",
    "test_category_map_sign.py",
    "test_cg_module.py",
    "test_corporate_actions.py",
    "test_crypto_rewards.py",
    "test_csv_actions.py",
    "test_engines.py",
    "test_fx.py",
    "test_pdf.py",
    "test_profile_persistence.py",
    "test_self_employment.py",
}

QUARANTINE_ALLOWLIST = {
    "test_dialogs.py",
    "test_home_tab.py",
    "test_imports.py",
    "test_posters.py",
}

CHANGED_SURFACE = {
    "test_engine_posting.py",
    "test_ofx_import_legacy_port.py",
    "test_pdf_import_rejections.py",
    "test_simple_home_rendering.py",
}


def _import_time_skips():
    needle = "allow_module_level" + "=True"
    return {
        path.name
        for path in TEST_DIR.glob("test_*.py")
        if needle in path.read_text(encoding="utf-8")
    }


def _quarantined():
    text = (TEST_DIR / "conftest.py").read_text(encoding="utf-8")
    match = re.search(r"collect_ignore\s*=\s*\[(.*?)\]", text, re.S)
    assert match, "collect_ignore list not found in test/conftest.py"
    return set(re.findall(r"[\"']([^\"']+\.py)[\"']", match.group(1)))


def test_no_new_import_time_skips():
    assert _import_time_skips() == IMPORT_TIME_SKIP_ALLOWLIST


def test_quarantine_list_is_explicit():
    assert _quarantined() == QUARANTINE_ALLOWLIST


def test_changed_surface_modules_are_runnable():
    assert CHANGED_SURFACE.isdisjoint(_import_time_skips())
    assert CHANGED_SURFACE.isdisjoint(_quarantined())
    for name in CHANGED_SURFACE:
        assert (TEST_DIR / name).exists(), name
