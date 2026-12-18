"""
test_theme_preview.py -- choosing a theme previews it immediately.

Only "Save Settings" commits it. Leaving the Settings page without saving
reverts to the last committed theme, and "System Default" is persisted as
"system" rather than as whatever scheme happened to be active.
"""
import types

import pytest

import ui_config
import ui_main
import settings_tab


class ComboStub:
    """Just enough of ThemedComboBox for the revert path's signal-blocked reset."""

    def __init__(self, text):
        self.text = text
        self.blocked = []

    def blockSignals(self, flag):
        self.blocked.append(bool(flag))

    def currentText(self):
        return self.text

    def setCurrentText(self, text):
        self.text = text


def test_theme_mode_mapping():
    assert ui_config.theme_mode_from_combo_text("Dark Mode") == "dark"
    assert ui_config.theme_mode_from_combo_text("System Default") == "system"
    assert ui_config.theme_mode_from_combo_text("Light Mode") == "light"
    # A renamed or unexpected label must never leave the app themeless.
    assert ui_config.theme_mode_from_combo_text("nonsense") == "light"


def test_combo_change_previews_without_committing(qapp):
    tab = settings_tab.SettingsTab(gl=None)
    previews, commits = [], []
    tab.theme_preview.connect(previews.append)
    tab.theme_changed.connect(commits.append)

    tab.theme_combo.setCurrentText("Dark Mode")

    assert previews == ["dark"]
    assert commits == []


def test_save_still_commits(qapp, monkeypatch):
    tab = settings_tab.SettingsTab(gl=None)
    monkeypatch.setattr(tab, "_apply_base_currency", lambda: True)
    monkeypatch.setattr(ui_config, "update_section", lambda *a, **k: None)
    monkeypatch.setattr(
        settings_tab.QMessageBox, "information", staticmethod(lambda *a, **k: None)
    )

    commits = []
    tab.theme_changed.connect(commits.append)
    tab.theme_combo.setCurrentText("Dark Mode")
    tab._save_settings()

    assert commits == ["dark"]


def _app_stub(saved):
    return types.SimpleNamespace(
        is_dark_mode=None,
        _theme_shown=None,
        _theme_committed=None,
        _save_theme_preference=lambda mode: saved.append(mode),
        _detect_system_theme=lambda: "dark",
    )


def test_preview_apply_does_not_persist(qapp):
    saved = []
    app = _app_stub(saved)

    ui_main.BudgetApp._apply_theme(app, "dark", persist=False)

    assert app.is_dark_mode is True
    assert app._theme_shown == "dark"
    assert saved == []


def test_system_default_persists_as_system(qapp):
    saved = []
    app = _app_stub(saved)

    ui_main.BudgetApp._apply_theme(app, "system", persist=True)

    assert app.is_dark_mode is True   # resolved for display
    assert saved == ["system"]        # requested mode persisted, not "dark"


def _revert_stub(applied):
    app = _app_stub([])
    app._apply_theme = lambda mode, persist=True: applied.append((mode, persist))
    # Bind the real helper: the stub only replaces the stylesheet apply,
    # so the combo-reset logic under test is the shipped one.
    app._sync_theme_combos = types.MethodType(
        ui_main.BudgetApp._sync_theme_combos, app)
    app.tab_settings = types.SimpleNamespace(theme_combo=ComboStub("Dark Mode"))
    app.tab_simple_settings = types.SimpleNamespace(theme_combo=ComboStub("Dark Mode"))
    return app


def test_revert_restores_committed_theme(qapp):
    applied = []
    app = _revert_stub(applied)
    app._theme_shown = "dark"
    app._theme_committed = "light"

    changed = ui_main.BudgetApp._revert_theme_preview(app)

    assert changed is True
    assert applied == [("light", False)]
    assert app.tab_settings.theme_combo.currentText() == "Light Mode"
    assert app.tab_simple_settings.theme_combo.currentText() == "Light Mode"


def test_revert_is_noop_when_nothing_was_previewed(qapp):
    applied = []
    app = _revert_stub(applied)
    app._theme_shown = "light"
    app._theme_committed = "light"

    assert ui_main.BudgetApp._revert_theme_preview(app) is False
    assert applied == []


class PageStub:
    """A tab page with no layout, which _on_tab_changed tolerates."""

    def layout(self):
        return None


class StackStub:
    """A stacked widget with the handful of methods _on_tab_changed uses."""

    def __init__(self, *pages):
        self.pages = list(pages)
        self._current = self.pages[0]

    def currentWidget(self):
        return self._current

    def setCurrentIndex(self, index):
        self._current = self.pages[index]

    def widget(self, index):
        return self.pages[index]


def _shell_stub(pages, reverted, pro_settings, simple_settings):
    app = types.SimpleNamespace(
        stacked_widget=StackStub(*pages),
        tab_settings=pro_settings,
        tab_simple_settings=simple_settings,
        _update_mode_banner=lambda: None,
        _refresh_current_tab=lambda index: None,
        _revert_theme_preview=lambda: reverted.append(True),
    )
    return app


def test_leaving_the_settings_page_reverts_the_preview(qapp):
    settings_page, other_page = PageStub(), PageStub()
    reverted = []
    app = _shell_stub([settings_page, other_page], reverted, settings_page, None)

    ui_main.BudgetApp._on_tab_changed(app, 1)

    assert reverted == [True]


def test_switching_between_the_two_settings_pages_keeps_the_preview(qapp):
    pro_settings, simple_settings = PageStub(), PageStub()
    reverted = []
    app = _shell_stub(
        [pro_settings, simple_settings], reverted, pro_settings, simple_settings)

    ui_main.BudgetApp._on_tab_changed(app, 1)

    assert reverted == []


def test_saved_theme_preference_round_trips(tmp_path, monkeypatch):
    path = tmp_path / "ui_config.json"
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", path)

    ui_main.BudgetApp._save_theme_preference(None, "system")

    import json
    assert json.loads(path.read_text())["theme"] == "system"

    applied = []
    app = types.SimpleNamespace(
        tab_settings=types.SimpleNamespace(theme_combo=ComboStub("Light Mode")),
        _apply_theme=lambda mode, persist=True: applied.append((mode, persist)),
    )
    app._sync_theme_combos = types.MethodType(
        ui_main.BudgetApp._sync_theme_combos, app)
    ui_main.BudgetApp._load_saved_theme(app)

    assert applied == [("system", False)]
    assert app.tab_settings.theme_combo.currentText() == "System Default"
