"""
test_ui_config_legacy_migration.py -- theme and settings survive the upgrade.

ui_config.json used to live in the BudgetData directory and now lives in
SystemState. Reads fall back to the old file when the new one is absent, so
the theme, window size and Settings written before the move are not lost; the
first write then copies everything to the new location (update reads the whole
config, merges its keys and writes the whole thing back).
"""
import json

import ui_config


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _layout(tmp_path):
    """<base>/SystemState/ui_config.json and the pre-upgrade <base>/BudgetData copy."""
    state = tmp_path / "CogniSuite" / "SystemState"
    budget = tmp_path / "CogniSuite" / "BudgetData"
    state.mkdir(parents=True)
    budget.mkdir(parents=True)
    return state / "ui_config.json", budget / "ui_config.json"


def test_theme_and_settings_survive_from_the_legacy_file(tmp_path, monkeypatch):
    current, legacy = _layout(tmp_path)
    _write(legacy, {
        "theme": "dark",
        "window_width": 1111,
        "window_height": 777,
        "settings": {"auto_lock": False, "base_currency": "GBP"},
    })
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", current)

    config = ui_config.load_ui_config()

    assert config["theme"] == "dark"
    assert config["window_width"] == 1111
    assert ui_config.load_section("settings") == {
        "auto_lock": False, "base_currency": "GBP"}


def test_the_current_file_wins_once_it_exists(tmp_path, monkeypatch):
    current, legacy = _layout(tmp_path)
    _write(legacy, {"theme": "dark", "settings": {"auto_lock": False}})
    _write(current, {"theme": "light", "settings": {"auto_lock": True}})
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", current)

    assert ui_config.load_ui_config()["theme"] == "light"
    assert ui_config.load_section("settings")["auto_lock"] is True


def test_the_first_write_copies_legacy_values_to_the_new_file(tmp_path, monkeypatch):
    current, legacy = _layout(tmp_path)
    _write(legacy, {"theme": "dark", "settings": {"auto_lock": False}})
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", current)
    assert not current.exists()

    ui_config.update_section("settings", {"auto_lock": True})

    saved = json.loads(current.read_text(encoding="utf-8"))
    assert saved["theme"] == "dark"                 # carried over
    assert saved["settings"] == {"auto_lock": True}
    # The old file is left untouched, so a rollback still finds it.
    assert json.loads(legacy.read_text(encoding="utf-8"))["theme"] == "dark"
