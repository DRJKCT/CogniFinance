# main.py ver 0.1
# For CogniFinance ver 0.9.73

import os
import sys
import json
import math
import time
import logging
import traceback
from typing import Optional
from PySide6.QtGui import QGuiApplication
from crypto_envelope import (
    load_envelope, create_new_envelope, unlock_with_primary,
    unlock_with_recovery, passphrase_candidates, ENVELOPE_PATH
)

if "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
    os.environ.setdefault("QT_QPA_PLATFORMTHEME", "kde")

from PySide6.QtCore import QTimer, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from sqlcipher3 import dbapi2 as sqlite3

from ui_main import BudgetApp
from passphrase_recovery import (
    estimate_strength,
    meets_minimum,
    generate_recovery_passphrase,
    escrow_exists,
    write_recovery_escrow,
    reset_after_recovery,
    RecoveryResetError,
)
from passphrase_recovery_dialogs import RecoveryKeyDisplayDialog, RecoveryUnlockDialog
from config import atomic_secure_write_json

from config import (
    ensure_directories, BUDGET_DIR, DB_PATH,
    UNLOCK_LOCKOUT_PATH, SECURITY_DIR, UI_CONFIG_PATH,
)
import ui_config

from qt_material import apply_stylesheet

try:
    import keyring
except Exception:
    keyring = None

DB_DIR = str(BUDGET_DIR)


def _coerce_window_dimension(value):
    """Return a positive int window dimension, or None for anything malformed.

    ``ui_config.json`` is user-editable and may hold strings, nulls, booleans or
    non-finite floats; handing any of those to the startup ``min``/``max``
    arithmetic raises TypeError. Only finite positive numbers are accepted.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value <= 0:
        return None
    return int(value)


def _load_saved_geometry():
    """Saved (width, height) from the UI config.

    Reads through ui_config, which also falls back to the pre-upgrade file,
    so the window size survives the same move as the theme and settings.
    Values that are not finite positive numbers come back as None so the
    caller falls back to the screen-derived defaults instead of crashing on
    a string.
    """
    cfg = ui_config.load_ui_config()
    return (_coerce_window_dimension(cfg.get("window_width")),
            _coerce_window_dimension(cfg.get("window_height")))

LOCKOUT_STATE_PATH = str(UNLOCK_LOCKOUT_PATH)

# Keyring service/key names. Namespaced by DB_DIR so switching between
# data directories (via COGNIFINANCE_DATA_DIR) doesn't fetch a cached
# passphrase that belongs to a different ledger.
KEYRING_SERVICE_NAME = "CogniFinance"
KEYRING_KEY_NAME = f"ledger_db::{os.path.abspath(DB_DIR)}"


def load_lockout_state() -> dict:
    """
    Load persisted failed-attempt/lockout state so restarting the app
    can't be used to reset the backoff timer. Missing/corrupt state is
    treated as "no prior attempts".
    """
    try:
        with open(LOCKOUT_STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {
                "attempts": int(data.get("attempts", 0)),
                "locked_until": float(data.get("locked_until", 0)),
            }
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError):
        return {"attempts": 0, "locked_until": 0}


def save_lockout_state(attempts: int, locked_until: float) -> None:
    try:
        atomic_secure_write_json(
            LOCKOUT_STATE_PATH,
            {"attempts": attempts, "locked_until": locked_until},
        )
    except OSError:
        # Best-effort only -- a failure to persist shouldn't crash the app
        pass


def clear_lockout_state() -> None:
    try:
        os.remove(LOCKOUT_STATE_PATH)
    except OSError:
        pass


_STRENGTH_LEVELS = ["weak", "fair", "good", "strong"]
_STRENGTH_COLORS = {
    "weak": "#c0392b",
    "fair": "#d68910",
    "good": "#2e7d32",
    "strong": "#1b5e20",
}


class SetPassphraseDialog(QDialog):
    """
    Collects and validates a new primary passphrase -- used both for
    first-run setup and for setting a fresh passphrase after a recovery
    (via "reset_mode=True", which only changes the on-screen copy).

    Uses a length-favoring strength check (passphrase_recovery.estimate_strength)
    rather than character-composition rules: a long memorable phrase is
    treated as strong even without a mix of upper/lower/digit/symbol,
    while short or trivially repetitive passphrases are rejected
    regardless of what character classes they contain.
    """

    def __init__(self, reset_mode: bool = False):
        super().__init__()
        self.passphrase = ""
        self.save_to_keyring = False

        if reset_mode:
            self.setWindowTitle("Set a New Passphrase")
            intro = "Choose a new passphrase for your database."
        else:
            self.setWindowTitle("Create Database Passphrase")
            intro = "Welcome! Create a passphrase for your new database."

        self.status_label = QLabel(intro)
        self.status_label.setWordWrap(True)

        self.passphrase_edit = QLineEdit()
        self.passphrase_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.passphrase_edit.setPlaceholderText("New Passphrase")
        self.passphrase_edit.textChanged.connect(self.validate_inputs)

        self.confirm_edit = QLineEdit()
        self.confirm_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_edit.setPlaceholderText("Confirm Passphrase")
        self.confirm_edit.textChanged.connect(self.validate_inputs)

        # Visual strength meter, backed by estimate_strength's length-favoring logic
        self.strength_bar = QProgressBar()
        self.strength_bar.setRange(0, len(_STRENGTH_LEVELS) - 1)
        self.strength_bar.setValue(0)
        self.strength_bar.setTextVisible(False)
        self.strength_bar.setFixedHeight(10)

        self.strength_label = QLabel("Strength: -")

        # Defaults to OFF: caching your passphrase in the OS keyring
        # trades "gated by a memorized secret" for "gated by your OS
        # session" -- a real change to the security model, not a purely
        # cosmetic convenience, so it should be an active opt-in rather
        # than a silent default.
        self.save_wallet_cb = QCheckBox("Save passphrase to OS keyring (Keychain/KWallet/etc.)")
        self.save_wallet_cb.setChecked(False)

        if keyring is None:
            self.save_wallet_cb.setEnabled(False)
            self.save_wallet_cb.setToolTip("Python keyring is not available on this system.")

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._on_accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)

        form = QFormLayout()
        form.addRow("Passphrase:", self.passphrase_edit)
        form.addRow("Strength:", self.strength_bar)
        form.addRow("", self.strength_label)
        form.addRow("Confirm:", self.confirm_edit)
        form.addRow("", self.save_wallet_cb)

        layout = QVBoxLayout(self)
        layout.addWidget(self.status_label)
        layout.addLayout(form)
        layout.addWidget(self.buttons)

    def validate_inputs(self):
        pwd = self.passphrase_edit.text()
        conf = self.confirm_edit.text()

        level, message = estimate_strength(pwd)
        self.strength_bar.setValue(_STRENGTH_LEVELS.index(level) if level in _STRENGTH_LEVELS else 0)

        color = _STRENGTH_COLORS.get(level, "#c0392b")
        text = f"<span style='color:{color}'><b>{level.title()}</b> - {message}</span>"

        is_strong_enough = meets_minimum(pwd)
        is_match = pwd == conf and bool(pwd)

        if conf and not is_match:
            text += "  <span style='color:#c0392b'>(does not match confirmation)</span>"

        self.strength_label.setText(text)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(is_strong_enough and is_match)

    def _on_accept(self):
        # Server-side backstop, not just the button's enabled state: the
        # dialog will not close as "accepted" unless both checks pass,
        # no matter how accept() ends up triggered (e.g. Enter key).
        pwd = self.passphrase_edit.text()
        conf = self.confirm_edit.text()

        if not meets_minimum(pwd) or pwd != conf or not pwd:
            self.validate_inputs()
            return

        self.passphrase = pwd
        self.save_to_keyring = self.save_wallet_cb.isChecked()
        self.passphrase_edit.clear()
        self.confirm_edit.clear()
        self.accept()


class UnlockDialog(QDialog):
    def __init__(self, legacy_mode=False):
        super().__init__()
        self.used_recovery = False
        self.setWindowTitle("Unlock CogniFinance")

        state = load_lockout_state()
        self.attempts = state["attempts"]
        self.locked = False
        self.base_lock_seconds = 5
        self.passphrase = ""
        self.save_to_keyring = False
        self.remaining_seconds = 0
        self.used_recovery = False

        # Countdown timer for updating the UI every second
        self.countdown_timer = QTimer(self)
        self.countdown_timer.timeout.connect(self.update_countdown)

        self.status_label = QLabel("Enter your database passphrase.")

        self.passphrase_edit = QLineEdit()
        self.passphrase_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.passphrase_edit.setPlaceholderText("Passphrase")

        self.save_wallet_cb = QCheckBox("Save passphrase to OS keyring (Keychain/KWallet/etc.)")
        self.save_wallet_cb.setChecked(False)

        if keyring is None:
            self.save_wallet_cb.setEnabled(False)
            self.save_wallet_cb.setToolTip("Python keyring is not available on this system.")

        self.forgot_button = QPushButton("Forgot passphrase?")
        self.forgot_button.setFlat(True)
        self.forgot_button.clicked.connect(self._on_forgot_passphrase)

        # A lockout paces the unlock attempts; it must never trap the user in
        # a dialog with no way out. Quit stays enabled throughout.
        self.quit_button = QPushButton("Quit")
        self.quit_button.setToolTip("Close CogniFinance without unlocking.")
        self.quit_button.clicked.connect(self._quit)

        if not ENVELOPE_PATH.exists():
            self.forgot_button.setEnabled(False)
            self.forgot_button.setToolTip("No recovery key was ever set up for this database.")

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.addButton(self.quit_button,
                               QDialogButtonBox.ButtonRole.ActionRole)

        form = QFormLayout()
        form.addRow(self.status_label)
        form.addRow("Passphrase:", self.passphrase_edit)
        form.addRow("", self.save_wallet_cb)

        forgot_row = QHBoxLayout()
        forgot_row.addStretch()
        forgot_row.addWidget(self.forgot_button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(forgot_row)
        layout.addWidget(self.buttons)

        self.passphrase_edit.returnPressed.connect(self.accept)

        # Resume any lockout that was already in progress before the app
        # was closed/restarted, so quitting and relaunching can't be used
        # to bypass the backoff.
        remaining = state["locked_until"] - time.time()
        if remaining > 0:
            self.remaining_seconds = int(remaining) + 1
            self.status_label.setText(
                f"Wrong passphrase. Try again in {self.remaining_seconds} seconds."
            )
            self.start_lockout()

    def _quit(self):
        """Close the app even while a lockout is running.

        The lockout deliberately blocks Cancel/reject so it cannot be escaped
        into an immediate retry -- but it must not leave the user trapped with
        no way to stop the app. Quit closes the dialog as rejected, so main()
        exits without the ledger ever being opened.
        """
        self.countdown_timer.stop()
        QDialog.reject(self)

    def reject(self):
        if self.locked:
            return
        super().reject()

    def accept(self):
        if self.locked:
            return

        typed = self.passphrase_edit.text()
        if typed == "":
            self.status_label.setText("Passphrase cannot be empty.")
            return

        self.status_label.setText("Checking passphrase...")
        success = False
        matched = None
        used_recovery = False

        for candidate in passphrase_candidates(typed):
            if not candidate:
                continue
            try:
                unlock_with_primary(candidate)
                matched, used_recovery = candidate, False
                success = True
                break
            except Exception:
                pass
            try:
                unlock_with_recovery(candidate)
                matched, used_recovery = candidate, True
                success = True
                break
            except Exception:
                pass

        if success:
            self.passphrase = matched
            self.save_to_keyring = self.save_wallet_cb.isChecked()
            self.used_recovery = used_recovery
            self.passphrase_edit.clear()
            clear_lockout_state()
            super().accept()
            return

        self.passphrase_edit.clear()
        self.attempts += 1
        self.remaining_seconds = self.base_lock_seconds * self.attempts
        locked_until = time.time() + self.remaining_seconds
        save_lockout_state(self.attempts, locked_until)
        self.status_label.setText(f"Wrong passphrase. Try again in {self.remaining_seconds} seconds.")
        self.start_lockout()

    def start_lockout(self):
        self.locked = True
        self.passphrase_edit.setEnabled(False)
        self.forgot_button.setEnabled(False)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setEnabled(False)
        # Start the 1-second interval ticker
        self.countdown_timer.start(1000)

    def update_countdown(self):
        self.remaining_seconds -= 1
        if self.remaining_seconds > 0:
            self.status_label.setText(f"Wrong passphrase. Try again in {self.remaining_seconds} seconds.")
        else:
            # Timer finished, unlock inputs for a new attempt
            self.countdown_timer.stop()
            self.locked = False
            self.passphrase_edit.setEnabled(True)
            self.forgot_button.setEnabled(escrow_exists(DB_PATH))
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
            self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setEnabled(True)
            self.status_label.setText("Enter your database passphrase.")
            self.passphrase_edit.setFocus()

    def _on_forgot_passphrase(self):
        if self.locked:
            return

        recovery_dialog = RecoveryUnlockDialog(DB_PATH)
        if recovery_dialog.exec() != QDialog.DialogCode.Accepted:
            return

        recovered = recovery_dialog.recovered_passphrase

        # A successful recovery always sets this. As a branch condition it would be
        # dead; as a precondition it stops the silent skip that leaves the escrow
        # pointing at the old passphrase. Checked before anything is changed.
        if not recovery_dialog.recovery_passphrase_used:
            QMessageBox.warning(
                self, "Recovery Key Missing",
                "The recovery key used for this attempt is not available, so no "
                "passphrase was changed and the recovery file was left alone. "
                "Start the recovery again from your saved recovery key."
            )
            return

        # Double-check the recovered passphrase actually still unlocks
        # this database's envelope -- it normally will, but this guards
        # against a stale escrow file (e.g. the passphrase was changed
        # by some other means without regenerating the recovery key).
        # NOTE: this must check the modern envelope (unlock_with_primary),
        # not test_passphrase_legacy -- a DEK/KEK-envelope database is
        # keyed with the raw DEK, never with a human passphrase directly,
        # so the legacy check would fail here even on a fully successful
        # recovery.

        try:
            unlock_with_primary(recovered)
        except Exception:
            QMessageBox.warning(
                self, "Recovery Failed",
                "Your recovery key was valid, but the recovered passphrase no longer "
                "opens this database. It may be out of date."
            )
            return

        choice = QMessageBox.question(
            self, "Access Recovered",
            "Access recovered successfully. Would you like to set a new passphrase now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )

        final_passphrase = recovered
        save_to_keyring = False

        if choice == QMessageBox.StandardButton.Yes:
            reset_dialog = SetPassphraseDialog(reset_mode=True)
            if reset_dialog.exec() == QDialog.DialogCode.Accepted:
                try:
                    # One sequence owns the ordering: the envelope changes, the new
                    # escrow is written to a temporary file, and that file is swapped
                    # into place. A failure after the passphrase has changed leaves it
                    # in force and says plainly that the recovery file was not updated.
                    reset_after_recovery(
                        DB_PATH,
                        recovered,
                        reset_dialog.passphrase,
                        recovery_dialog.recovery_passphrase_used,
                    )
                except RecoveryResetError as error:
                    if error.passphrase_changed:
                        # The new passphrase is already the primary one: carry it
                        # through this session and tell the user what to fix.
                        final_passphrase = reset_dialog.passphrase
                        save_to_keyring = reset_dialog.save_to_keyring
                        QMessageBox.warning(self, "Recovery File Not Updated", str(error))
                    else:
                        QMessageBox.warning(self, "Could Not Change Passphrase", str(error))
                else:
                    final_passphrase = reset_dialog.passphrase
                    save_to_keyring = reset_dialog.save_to_keyring
                    QMessageBox.information(self, "Success", "Passphrase changed successfully.")

        self.passphrase = final_passphrase
        self.save_to_keyring = save_to_keyring
        clear_lockout_state()
        super().accept()

def _offer_welcome(window):
    """First run only: ask for the view and offer its tutorial, once.

    The choice and its persistence live in welcome.py; this wrapper exists
    only so a welcome failure can never stop the app from opening. Declining
    or closing is remembered in ui_config, so this never appears again
    automatically; both tutorials stay available in Settings.
    """
    try:
        from welcome import offer_onboarding

        offer_onboarding(window)
    except Exception as error:
        # A welcome screen must never stop the app from opening.
        logging.warning(f"Welcome screen could not be shown: {error}")


# The three on-disk startup states, as returned by _classify_startup.
STARTUP_FIRST_RUN = "first_run"
STARTUP_MODERN = "modern"
STARTUP_LEGACY_OR_ORPHANED = "legacy_or_orphaned"


def _classify_startup(db_exists: bool, envelope_exists: bool) -> str:
    """Classify the on-disk startup state without touching Qt or the database.

    - ``first_run``: neither the database nor the envelope exists; create both.
    - ``modern``: the envelope exists; unlock normally (keyring or passphrase).
    - ``legacy_or_orphaned``: the database exists but the envelope does not.
      It cannot be unlocked in this state, so startup has to say so instead of
      falling through to a silent non-zero exit.
    """
    if not db_exists and not envelope_exists:
        return STARTUP_FIRST_RUN
    if envelope_exists:
        return STARTUP_MODERN
    return STARTUP_LEGACY_OR_ORPHANED


def _abort_missing_envelope() -> None:
    """Explain a database whose envelope is gone, then exit after dismissal.

    The SQLCipher database is present but the DEK/KEK envelope needed to
    derive its key is missing, so nothing here can unlock it. That is not
    recoverable from inside the app; a bare ``sys.exit(1)`` would look like a
    crash, so the user gets a blocking message naming the file to restore
    first, and only after dismissing it does the process close.
    """
    envelope_path = str(ENVELOPE_PATH)
    database_path = str(DB_PATH)
    logging.error(
        "Startup aborted: the database exists at %s but its encryption "
        "envelope is missing at %s, so the database cannot be unlocked.",
        database_path, envelope_path,
    )
    QMessageBox.critical(
        None,
        "Database cannot be unlocked",
        "The ledger database is present:\n\n"
        f"    {database_path}\n\n"
        "but its encryption envelope is missing:\n\n"
        f"    {envelope_path}\n\n"
        "The database cannot be unlocked without that envelope file, so "
        "CogniFinance cannot open your books.\n\n"
        "Restore the envelope from a backup to the path above, then start "
        "CogniFinance again. If this database is no longer wanted, move it "
        "aside to start with a new ledger.\n\n"
        "The application will close when you dismiss this message.",
    )
    sys.exit(1)


def main():
    ensure_directories()
    os.makedirs(DB_DIR, exist_ok=True)
    os.chmod(DB_DIR, 0o700)

    app = QApplication(sys.argv)

    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("cognifinance.cognifinance.1")
    except Exception:
        pass

    #setup stylesheet
    apply_stylesheet(app, theme='light_teal_500.xml')

    base_dir = os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(base_dir, "icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    db_exists = os.path.exists(DB_PATH)
    envelope_exists = ENVELOPE_PATH.exists()
    startup_state = _classify_startup(db_exists, envelope_exists)
    first_run = startup_state == STARTUP_FIRST_RUN

    dek_hex = None
    save_to_keyring = False
    # The plaintext PRIMARY passphrase, only ever populated when the user
    # has opted in via a checkbox, and only ever used to write it to the
    # OS keyring below -- never logged, never cached anywhere else, and
    # cleared as soon as we're done with it.
    passphrase_to_cache: Optional[str] = None

    # =========================================================================
    # SCENARIO A: First Run (No DB, No Envelope)
    # =========================================================================
    if startup_state == STARTUP_FIRST_RUN:
        setup_dialog = SetPassphraseDialog(reset_mode=False)
        if setup_dialog.exec() != QDialog.DialogCode.Accepted:
            sys.exit(0)

        primary_pwd = setup_dialog.passphrase
        save_to_keyring = setup_dialog.save_to_keyring
        passphrase_to_cache = primary_pwd if save_to_keyring else None

        # Generate recovery key and show it to the user
        recovery_key = generate_recovery_passphrase()
        key_dialog = RecoveryKeyDisplayDialog(recovery_key)
        key_dialog.exec()

        # Create envelope and get DEK
        dek_bytes, _ = create_new_envelope(primary_pwd, recovery_key)
        dek_hex = dek_bytes.hex()

        # Escrow the primary passphrase under the recovery key, so
        # "Forgot passphrase?" has something to actually recover later.
        write_recovery_escrow(DB_PATH, primary_pwd, recovery_key)

        # Initialize the empty DB with the raw DEK. The explicit bootstrap
        # owns the ledger schema and the lazily-created engine tables, so no
        # second BudgetApp (and its timers/handlers) is needed.
        from bootstrap import initialize_database
        initialize_database(DB_PATH, dek_hex)

    # =========================================================================
    # SCENARIO B: Modern Setup (Envelope Exists)
    # =========================================================================
    elif startup_state == STARTUP_MODERN:
        # Try the OS keyring first -- unless the app was left locked and the
        # strict option is on: then the cached passphrase is deliberately
        # ignored, because a lock the keyring can answer is not a lock.
        settings = ui_config.load_section("settings")
        if ui_config.should_use_keyring(settings, ui_config.is_ledger_locked()):
            if keyring is not None:
                try:
                    cached_pwd = keyring.get_password(KEYRING_SERVICE_NAME, KEYRING_KEY_NAME)
                    if cached_pwd:
                        dek_hex = unlock_with_primary(cached_pwd).hex()
                    else:
                        logging.info("Keyring lookup returned no cached passphrase (service=%s, username=%s).", KEYRING_SERVICE_NAME, KEYRING_KEY_NAME)
                except Exception as e:
                    logging.warning(f"Keyring lookup/unlock failed, falling back to manual unlock: {e!r}")
        else:
            logging.info("The app was locked when it last stopped; the OS keyring "
                         "is ignored until the passphrase is entered.")

        if not dek_hex:
            # Prompt user for Primary Passphrase
            dialog = UnlockDialog() # We will need to tweak UnlockDialog slightly, see below
            if dialog.exec() != QDialog.DialogCode.Accepted:
                sys.exit(0)

            if dialog.used_recovery:
                # Deliberately never cache the recovery passphrase itself --
                # it's meant to stay a break-glass secret, not a day-to-day
                # cached credential.
                dek_hex = unlock_with_recovery(dialog.passphrase).hex()
            else:
                dek_hex = unlock_with_primary(dialog.passphrase).hex()
                save_to_keyring = dialog.save_to_keyring
                passphrase_to_cache = dialog.passphrase if save_to_keyring else None

        if dek_hex:
            # The books are open now; the marker has served its purpose.
            try:
                ui_config.set_ledger_locked(False)
            except Exception as error:
                logging.warning(f"Could not clear the locked marker: {error}")

    # =========================================================================
    # SCENARIO C: Database Without Envelope (Legacy / Orphaned State)
    # =========================================================================
    else:
        # The encrypted database is on disk but the envelope that wraps its
        # DEK is gone, so nothing here can unlock it. Exiting is right; doing
        # that silently is not -- name the missing file, wait for the user to
        # acknowledge, and only then close.
        _abort_missing_envelope()

    # =========================================================================
    # COMPUTE WINDOW SIZE FROM SCREEN LOGICAL GEOMETRY
    # =========================================================================

    # Pick the primary screen
    primary_screen = QGuiApplication.primaryScreen()
    geometry = primary_screen.availableGeometry()  # logical pixels, excludes taskbar

    # Default: 85% of available logical area
    frac = 0.85
    win_w = int(geometry.width() * frac)
    win_h = int(geometry.height() * frac)

    # Clamp minimum so the UI never breaks on tiny screens
    win_w = max(win_w, 960)
    win_h = max(win_h, 600)

    # Cap maximum to avoid absurdly wide windows on ultrawide monitors
    win_w = min(win_w, 2200)
    win_h = min(win_h, 1400)

    # Try to load last saved geometry for continuity across restarts.
    last_w, last_h = _load_saved_geometry()

    if last_w and last_h:
        # Use saved size, but clamp to availableGeometry so the window
        # never exceeds the current monitor's bounds (e.g. user was on
        # a larger dual-monitor setup and moved to a laptop).
        win_w = max(min(last_w, geometry.width()), 960)
        win_h = max(min(last_h, geometry.height()), 600)

    if not dek_hex:
        sys.exit(1)

    try:
        win = BudgetApp(DB_PATH, dek_hex, target_width=win_w, target_height=win_h)
        dek_hex = "" # Clear from memory

        if save_to_keyring and keyring is not None and passphrase_to_cache:
            try:
                keyring.set_password(KEYRING_SERVICE_NAME, KEYRING_KEY_NAME, passphrase_to_cache)
            except Exception as e:
                logging.warning(f"Failed to save passphrase to OS keyring: {e}")
                QMessageBox.warning(
                    win, "Keyring Save Failed",
                    f"Your passphrase could not be saved to the OS keyring, "
                    f"so you'll be asked for it again next time.\n\nDetails: {e}"
                )
        passphrase_to_cache = None # Clear from memory regardless of outcome

    except Exception as e:
        QMessageBox.critical(None, "Startup failed", f"Could not open the database:\n{e}")
        sys.exit(1)

    win.layout().activate()

    screen = QGuiApplication.primaryScreen().availableGeometry()

    # Never open bigger than the screen, regardless of the layout's minimum.
    # Also nudge Qt's minimum down so the user can actually shrink it later.
    max_w = screen.width()
    max_h = screen.height()

    if win_w > max_w: win_w = max_w
    if win_h > max_h: win_h = max_h

    win.resize(win_w, win_h)

    win.show()

    if first_run:
        _offer_welcome(win)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
