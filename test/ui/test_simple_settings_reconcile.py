"""Slice 3 #13: the Simple Show Reconciliation toggle is wired and persisted."""
import ui_config
from ledger import GeneralLedger
from simple_settings_tab import SimpleSettingsTab


def _fresh(tmp_path):
    gl = GeneralLedger(str(tmp_path / "settings.db"), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def test_toggle_emits_and_is_collected(qapp, tmp_path):
    tab = SimpleSettingsTab(_fresh(tmp_path))
    heard = []
    tab.show_reconcile_changed.connect(heard.append)
    try:
        tab.show_reconcile_check.setChecked(False)
        assert heard == [False]
        assert tab._collect_widgets()["show_reconcile"] is tab.show_reconcile_check
    finally:
        tab.deleteLater()


def test_saved_value_is_loaded(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(ui_config, "load_section",
                        lambda section: {"show_reconcile": False})
    tab = SimpleSettingsTab(_fresh(tmp_path))
    try:
        assert tab.show_reconcile_check.isChecked() is False
    finally:
        tab.deleteLater()
