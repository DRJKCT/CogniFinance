"""
ui_config.py
For CogniFinance -- tiny read-modify-write helper for ui_config.json
(config.UI_CONFIG_PATH, i.e. ...\\CogniSuite\\SystemState\\ui_config.json).

That one file is shared: ui_main.py keeps "theme", "window_width" and
"window_height" in it, and SettingsTab keeps the rest under "settings".
Every writer must read the whole file, change only its own keys, and
write the whole file back -- never replace it with just its own keys.
Writes go through config.atomic_secure_write_json, so a crash mid-write
can't leave a half-written (corrupt) file.
"""
import json
import logging
import os

from config import UI_CONFIG_PATH, atomic_secure_write_json

logger = logging.getLogger(__name__)


def _legacy_ui_config_path(path: str) -> str:
    """The pre-upgrade location of the same file: old BudgetData directory.

    The current file is ``<base>/SystemState/ui_config.json``; before the
    move it was ``<base>/BudgetData/ui_config.json``. Deriving the old path
    from whichever path is configured keeps a test-sandboxed config
    sandboxed instead of reaching the developer's real file.
    """
    base = os.path.dirname(os.path.dirname(os.path.abspath(str(path))))
    return os.path.join(base, "BudgetData", "ui_config.json")


def load_ui_config(path=None) -> dict:
    """Whole config as a dict; {} if missing, unreadable or not a JSON object.

    When no explicit path is given and the current file is absent, the
    pre-upgrade copy in the old BudgetData directory is read instead, so a
    theme or setting saved before the move is not silently lost. The legacy
    file is only read; the next write merges it into the current file.
    An explicit ``path`` reads exactly that file.
    """
    explicit_path = path is not None
    path = str(path or UI_CONFIG_PATH)
    if not explicit_path and not os.path.exists(path):
        legacy = _legacy_ui_config_path(path)
        if os.path.exists(legacy):
            path = legacy
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning(f"ui_config: could not read {path}: {e}")
        return {}


def update_ui_config(updates: dict, path=None) -> None:
    """Merge top-level keys into the config. Raises on write failure so the
    caller can tell the user instead of claiming success."""
    data = load_ui_config(path)
    data.update(updates)
    atomic_secure_write_json(path or UI_CONFIG_PATH, data)


def load_section(section: str) -> dict:
    value = load_ui_config().get(section, {})
    return value if isinstance(value, dict) else {}


def update_section(section: str, values: dict) -> None:
    """Merge keys into one nested section (e.g. "settings"), leaving every
    other top-level key (theme, window size, ...) untouched."""
    data = load_ui_config()
    current = data.get(section, {})
    if not isinstance(current, dict):
        current = {}
    current.update(values)
    data[section] = current
    atomic_secure_write_json(UI_CONFIG_PATH, data)


def theme_mode_from_combo_text(text: str) -> str:
    """Map a Theme combo label to the mode ui_main applies and stores.

    Unknown labels fall back to "light" so a renamed combo item can never
    leave the app without a theme.
    """
    if "Dark" in text:
        return "dark"
    if "System" in text:
        return "system"
    return "light"


# ---------------------------------------------------------------------------
# Auto-lock and the OS keyring
#
# The keyring may open the app on a normal launch, but it must never satisfy
# an auto-lock: a lock the keyring can answer is not a lock. The setting
# below is the user's switch for that rule, and the marker records that the
# app was locked when it last stopped, so a relaunch cannot skip the prompt.
# ---------------------------------------------------------------------------

#: Settings key (inside "settings"): an auto-lock always needs the passphrase.
AUTO_LOCK_PASSPHRASE_KEY = "auto_lock_requires_passphrase"

#: Top-level key: true while the app is locked; cleared by a real unlock.
LEDGER_LOCKED_KEY = "ledger_locked"


def auto_lock_requires_passphrase(settings: dict) -> bool:
    """The secure default: when the key is absent, the lock wins."""
    return bool(settings.get(AUTO_LOCK_PASSPHRASE_KEY, True))


def should_use_keyring(settings: dict, locked: bool) -> bool:
    """Whether app start may open the ledger from the OS keyring.

    Only when the app was not left locked, or the user turned the strict
    option off.
    """
    return not (auto_lock_requires_passphrase(settings) and bool(locked))


def set_ledger_locked(locked: bool) -> None:
    """Record that the app is (or is no longer) locked."""
    update_ui_config({LEDGER_LOCKED_KEY: bool(locked)})


def is_ledger_locked() -> bool:
    return bool(load_ui_config().get(LEDGER_LOCKED_KEY, False))
