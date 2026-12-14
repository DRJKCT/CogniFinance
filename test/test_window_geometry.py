"""Slice 2 #8: window geometry reads and writes the same UI config file."""
import json

import main
import ui_config
import ui_main


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_save_uses_the_atomic_writer_and_preserves_other_keys(tmp_path, monkeypatch):
    path = tmp_path / "ui.json"
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", path)
    _write(path, {"theme": "dark", "ledger_locked": True})

    ui_main._save_window_geometry(1234, 777)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["window_width"] == 1234
    assert saved["window_height"] == 777
    assert saved["theme"] == "dark"
    assert saved["ledger_locked"] is True


def test_load_prefers_the_system_state_path(tmp_path, monkeypatch):
    current = tmp_path / "state.json"
    _write(current, {"window_width": 1000, "window_height": 700})
    _write(tmp_path / "ui_config.json", {"window_width": 1, "window_height": 1})
    monkeypatch.setattr(main, "UI_CONFIG_PATH", current)
    monkeypatch.setattr(main, "DB_DIR", str(tmp_path))

    assert main._load_saved_geometry() == (1000, 700)


def test_load_falls_back_to_the_legacy_budget_file(tmp_path, monkeypatch):
    _write(tmp_path / "ui_config.json", {"window_width": 900, "window_height": 600})
    monkeypatch.setattr(main, "UI_CONFIG_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(main, "DB_DIR", str(tmp_path))

    assert main._load_saved_geometry() == (900, 600)
