# import_manager.py
"""
import_manager.py ver 1.0
For CogniFinance ver 0.9.73
Encapsulates all import/export logic, background thread management,
progress dialogs, and the Suggested Matches review UI.
"""
import os
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QFileDialog, QMessageBox, QProgressDialog, QDialog,
    QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QHBoxLayout, QDialogButtonBox, QTreeWidget, QTreeWidgetItem, QPushButton, QTreeWidgetItemIterator
)
from PySide6.QtCore import Qt, QObject, Signal
from PySide6.QtGui import QColor

from ledger import GeneralLedger, MERCHANT_MEMORY_PROMOTE_THRESHOLD, MERCHANT_MEMORY_SUGGEST_THRESHOLD
from currency import format_money
import config
from pdf_import import PdfWorksheetThread, PdfPostThread, normalize_statement_date
from import_worksheet_dialog import ImportWorksheetDialog
from worksheet import (
    POSSIBLE_MATCH, PostSummary, build_review_dict, merge_summaries,
)
from import_run_log import build_run_record, append_import_run
from ofx_import import OFXImportThread, record_merchant_learning_for_last_transaction, lines_with_fx, category_leg_index
from merchant_normalization import normalize_merchant

import simple_mode

logger = logging.getLogger(__name__)

class SuggestedMatchesDialog(QDialog):
    """Dialog for reviewing fuzzy matches between imported and existing transactions."""
    def __init__(self, matches: List[Dict[str, Any]], ledger: GeneralLedger, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review Suggested Matches")
        self.resize(1100, 650)
        self.matches = matches
        self.ledger = ledger

        self.is_dark_mode = getattr(parent, 'is_dark_mode', False)
        # The persisted presentation, not a defaulted parent attribute: a Simple
        # Mode user must get the pooled lookup, and defaulting to False would send
        # them down the Pro branch without an error.
        self.is_simple_mode = simple_mode.is_simple_mode()

        layout = QVBoxLayout(self)
        info = QLabel(
            "The following imported transactions closely match existing entries.\n"
            "Expand each imported transaction to compare details and choose an action."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        # 1. CREATE THE TREE WIDGET (6 Columns)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(6)
        self.tree.setHeaderLabels(["Status", "Date", "Description", "Amount", "Account", "Action"])

        # 2. CONFIGURE THE HEADER
        header = self.tree.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tree.setColumnWidth(0, 120)  # Status (Dot + Text)
        self.tree.setColumnWidth(1, 100)  # Date
        self.tree.setColumnWidth(2, 360)  # Description
        self.tree.setColumnWidth(3, 125)  # Amount
        self.tree.setColumnWidth(4, 160)  # Account
        self.tree.setColumnWidth(5, 70)  # Action (Dropdown)

        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)

        layout.addWidget(self.tree)

        self._populate_tree()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _create_tier_indicator(self, tier: str, tooltip: str) -> QWidget:
        """Restored: Creates the colored dot indicator for match confidence."""
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        label = QLabel()
        label.setFixedSize(18, 18)
        label.setToolTip(tooltip)

        if tier == "green":
            label.setStyleSheet("background-color: #10B981; border-radius: 9px;")
        elif tier == "yellow":
            label.setStyleSheet("background-color: #f9a825; border-radius: 9px;")
        else:
            label.setStyleSheet("background-color: #c62828; border-radius: 9px;")

        layout.addWidget(label)
        return container

    def _create_confidence_tag(self, merchant_key: str, merchant_display: str, category: str) -> QWidget:
        """
        Parent-row Account cell, extended to also carry merchant-memory
        confidence -- point 9's default "color-coded cell/tag" view.
        Reuses the dupe-dot's green/yellow palette but as a background
        tint on THIS cell rather than a dot, and at a different screen
        position than the Status column's dot -- so nothing is ambiguous
        about which "confidence" a given colored element refers to.
        Hover reveals the read-only numbers; click opens the full
        interactive view (rating + promote), since rating controls need
        to be reliably clickable in a way a hover tooltip can't support.
        """
        # Match the parent row's existing teal/dark background so the
        # embedded widget doesn't paint over it with its own default
        # palette -- setBackground() on the QTreeWidgetItem itself has no
        # effect on a widget placed via setItemWidget.
        row_bg = "#22262E" if self.is_dark_mode else "#e0f7fa"
        row_fg = "#F3F4F6" if self.is_dark_mode else "#111827"

        container = QWidget()
        container.setStyleSheet(f"background-color: {row_bg};")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(4, 2, 4, 2)

        if self.is_simple_mode:
            pooled = self._pooled_pattern(merchant_display, category)
            pattern = pooled
        else:
            pattern = self.ledger.get_pattern(merchant_key, category) if merchant_key else None

        btn = QPushButton(category)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)

        if pattern is None:
            # Below the occurrence floor, blacklisted, or never seen --
            # nothing to show, plain untinted text per point 4.
            btn.setStyleSheet(
                f"text-align: left; border: none; background: transparent; color: {row_fg};"
            )
            btn.setEnabled(False)
        else:
            if pattern.get("final_confidence") is not None:
                # Pro mode: granular confidence decimal (model artifact).
                if pattern["final_confidence"] >= MERCHANT_MEMORY_PROMOTE_THRESHOLD:
                    tint = "rgba(16, 185, 129, 60)"
                elif pattern["final_confidence"] >= MERCHANT_MEMORY_SUGGEST_THRESHOLD:
                    tint = "rgba(249, 168, 37, 60)"
                else:
                    tint = "transparent"
                tooltip_text = (
                    f"{pattern['occurrences']} of {pattern['count_total']} times for this merchant "
                    f"({pattern.get('consistency_ratio', 0) * 100:.0f}% consistent)\n"
                    f"Confidence: {pattern['final_confidence'] * 100:.0f}%\n"
                    f"Click to rate or promote to a rule."
                )
            else:
                # Simple mode: counts the user is entitled to see,
                # never just a colour. A colour alone would look
                # identical on a 2-of-2 and a 20-of-20 pattern.
                tint = "rgba(16, 185, 129, 60)" if pattern.get("rating") == "green" else (
                    "rgba(249, 168, 37, 60)" if pattern.get("rating") == "yellow" else "transparent"
                )
                tooltip_text = (
                    f"Categorized as {category} {pattern['occurrences']} of "
                    f"{pattern['count_total']} times.\n"
                    f"Click to review."
                )

            btn.setStyleSheet(
                f"text-align: left; border: none; border-radius: 4px; "
                f"background-color: {tint}; padding: 2px 6px; color: {row_fg};"
            )
            btn.setToolTip(tooltip_text)
            btn.clicked.connect(lambda checked=False, mk=merchant_key, md=merchant_display, cat=category: self._expand_pattern(mk, md, cat))

        layout.addWidget(btn)
        return container

    def _pooled_patterns(self):
        if not hasattr(self, '_pooled_cache') or self._pooled_cache is None:
            self._pooled_cache = {}
            for row in self.ledger.get_merchant_patterns(mode="simple"):
                self._pooled_cache[(row["merchant_display"], row["category"])] = row
        return self._pooled_cache

    def _pooled_pattern(self, merchant_display: str, category: str):
        return self._pooled_patterns().get((merchant_display, category))

    def _expand_pattern(self, merchant_key: str, merchant_display: str, category: str):
        if self.is_simple_mode:
            self._expand_pattern_simple(merchant_key, merchant_display, category)
        else:
            self._expand_pattern_pro(merchant_key, category)

    def _expand_pattern_pro(self, merchant_key: str, category: str):
        """
        Click-to-expand view -- point 9 chose click over hover here
        specifically because rating controls need to be stable/clickable.
        Shows the actual numbers plus Green/Yellow/Red and, once
        confidence clears the higher bar, Promote to Rule.
        """
        pattern = self.ledger.get_pattern(merchant_key, category)
        if pattern is None:
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("Merchant Pattern")
        layout = QVBoxLayout(dlg)

        info = QLabel(
            f"<b>{merchant_key}</b> &rarr; {category}<br><br>"
            f"Seen {pattern['occurrences']} of {pattern['count_total']} times for this merchant "
            f"({pattern['consistency_ratio'] * 100:.0f}% consistent)<br>"
            f"Current rating: {pattern['rating'].capitalize()}<br>"
            f"Confidence: {pattern['final_confidence'] * 100:.0f}%"
        )
        info.setTextFormat(Qt.TextFormat.RichText)
        info.setWordWrap(True)
        layout.addWidget(info)

        btn_row = QHBoxLayout()
        btn_green = QPushButton("Green (vouch)")
        btn_yellow = QPushButton("Yellow (neutral)")
        btn_red = QPushButton("Red (wrong, blacklist)")
        btn_row.addWidget(btn_green)
        btn_row.addWidget(btn_yellow)
        btn_row.addWidget(btn_red)
        layout.addLayout(btn_row)

        btn_promote = QPushButton("Promote to Rule…")
        btn_promote.setEnabled(pattern["can_promote"])
        if not pattern["can_promote"]:
            btn_promote.setToolTip(f"Needs {MERCHANT_MEMORY_PROMOTE_THRESHOLD * 100:.0f}% confidence to promote.")
        layout.addWidget(btn_promote)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(dlg.reject)
        layout.addWidget(close_box)

        def do_rate(rating: str):
            ok, msg = self.ledger.rate_pattern(merchant_key, category, rating, mode="pro")
            if ok:
                dlg.accept()
                self._populate_tree()  # refresh tags so the new confidence shows immediately
            else:
                QMessageBox.warning(self, "Rating failed", msg)

        def do_reject():
            ok, msg = self.ledger.reject_pattern(merchant_key, category, mode="pro")
            if ok:
                dlg.accept()
                self._populate_tree()
            else:
                QMessageBox.warning(self, "Blacklist failed", msg)

        def do_promote():
            defaults = self.ledger.build_promotion_rule_defaults(merchant_key, category, mode="pro")
            if not defaults:
                QMessageBox.warning(self, "Promote failed", "Pattern not found.")
                return
            ok, msg = self.ledger.add_category_rule(
                defaults["keyword"], defaults["category"],
                defaults["case_sensitive"], defaults["enabled"],
            )
            if not ok:
                QMessageBox.warning(self, "Promote failed", msg)
                return
            new_rule = self.ledger.category_rules[-1]  # add_category_rule just appended it
            self.ledger.promote_pattern(merchant_key, category, new_rule.id, mode="pro")
            dlg.accept()
            QMessageBox.information(self, "Promoted", f"Created a Category Rule for '{defaults['keyword']}'.")

        btn_green.clicked.connect(lambda: do_rate("green"))
        btn_yellow.clicked.connect(lambda: do_rate("yellow"))
        btn_red.clicked.connect(do_reject)
        btn_promote.clicked.connect(do_promote)

        dlg.exec()

    def _expand_pattern_simple(self, merchant_key: str, merchant_display: str, category: str):
        pooled = self._pooled_pattern(merchant_display, category)
        if pooled is None:
            return
        scope = pooled.get("pooled_count", 1)
        mode = simple_mode.ledger_mode(True)

        dlg = QDialog(self)
        dlg.setWindowTitle("Merchant Pattern")
        layout = QVBoxLayout(dlg)

        info = QLabel(
            f"<b>{merchant_display}</b> &rarr; {category}<br><br>"
            f"Categorized as {category} {pooled['occurrences']} of "
            f"{pooled['count_total']} times."
        )
        info.setTextFormat(Qt.TextFormat.RichText)
        info.setWordWrap(True)
        layout.addWidget(info)

        # Disclosure: the user must know the scope before they click.
        if scope > 1:
            scope_label = QLabel(
                f"Your answer applies to all {scope} locations of {merchant_display}."
            )
        else:
            scope_label = QLabel("Your answer applies to this one location.")
        scope_label.setWordWrap(True)
        scope_label.setStyleSheet("color: #6B7280; font-size: 11px;")
        layout.addWidget(scope_label)

        btn_row = QHBoxLayout()
        btn_green = QPushButton("Looks right")
        btn_green.setToolTip(f"Remember {merchant_display} as {category}.")
        btn_red = QPushButton("Not right")
        btn_red.setToolTip(f"Stop suggesting {merchant_display} as {category}.")
        btn_row.addWidget(btn_green)
        btn_row.addWidget(btn_red)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Advanced controls (Pro verbs) behind a reveal.
        advanced = QWidget()
        advanced_layout = QVBoxLayout(advanced)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        adv_label = QLabel(
            "Advanced: set a neutral rating, create a category rule, "
            "or rate a single location separately."
        )
        adv_label.setWordWrap(True)
        adv_label.setStyleSheet("color: #6B7280; font-size: 11px;")
        advanced_layout.addWidget(adv_label)

        adv_btn_row = QHBoxLayout()
        btn_yellow = QPushButton("Yellow (neutral)")
        btn_promote = QPushButton("Promote to Rule…")
        btn_promote.setEnabled(pooled.get("can_promote", False))
        if not pooled.get("can_promote", False):
            btn_promote.setToolTip(
                f"Needs {MERCHANT_MEMORY_PROMOTE_THRESHOLD * 100:.0f}% confidence to promote."
            )
        adv_btn_row.addWidget(btn_yellow)
        adv_btn_row.addWidget(btn_promote)
        adv_btn_row.addStretch()
        advanced_layout.addLayout(adv_btn_row)

        # Un-pool: the individual granular locations behind the pool.
        if scope > 1:
            advanced_layout.addWidget(QLabel("Locations behind this pattern:"))
            locations = QTreeWidget()
            locations.setColumnCount(3)
            locations.setHeaderLabels(["Location", "Seen", "Rate this one"])
            locations.setRootIsDecorated(False)
            locations.setHeaderHidden(True)
            keys = sorted(pooled.get("merchant_keys", []))
            for key in keys:
                child = QTreeWidgetItem(locations)
                child.setText(0, key)
                detail = self.ledger.get_pattern(key, category)
                child.setText(
                    1,
                    f"{detail['occurrences']} of {detail['count_total']}"
                    if detail else "—",
                )
                btn_one = QPushButton("Rate this one…")
                btn_one.clicked.connect(
                    lambda _checked=False, k=key: self._expand_pattern_pro(k, category)
                )
                locations.setItemWidget(child, 2, btn_one)
            advanced_layout.addWidget(locations)

        advanced.setVisible(False)
        layout.addWidget(advanced)

        btn_advanced = QPushButton("Show advanced")
        btn_advanced.setFlat(True)
        btn_advanced.setStyleSheet("text-align: left; color: #10B981; padding: 2px;")
        layout.addWidget(btn_advanced)

        def toggle_advanced():
            showing = not advanced.isVisible()
            advanced.setVisible(showing)
            btn_advanced.setText("Hide advanced" if showing else "Show advanced")

        btn_advanced.clicked.connect(toggle_advanced)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(dlg.reject)
        layout.addWidget(close_box)

        def do_rate(rating: str):
            ok, msg = self.ledger.rate_pattern(merchant_key, category, rating, mode=mode)
            if ok:
                dlg.accept()
                self._pooled_cache = None
                self._populate_tree()
                # After-the-fact disclosure: confirm the scope.
                QMessageBox.information(
                    self, "Remembered",
                    f"{merchant_display} is now remembered as {category}"
                    + (f" across {scope} locations." if scope > 1 else ".")
                    + "\n\nTo change a single location, open this pattern "
                      "and choose 'Show advanced'.",
                )
            else:
                QMessageBox.warning(self, "Rating failed", msg)

        def do_reject():
            ok, msg = self.ledger.reject_pattern(merchant_key, category, mode=mode)
            if ok:
                dlg.accept()
                self._pooled_cache = None
                self._populate_tree()
                QMessageBox.information(
                    self, "Removed",
                    f"{merchant_display} will no longer be suggested as "
                    f"{category}" + (f" ({scope} locations)." if scope > 1 else ".")
                    + "\n\nThis can be undone in Category Rules -> "
                      "Blacklisted Patterns, one location at a time.",
                )
            else:
                QMessageBox.warning(self, "Blacklist failed", msg)

        def do_promote():
            defaults = self.ledger.build_promotion_rule_defaults(merchant_key, category, mode=mode)
            if not defaults:
                QMessageBox.warning(self, "Promote failed", "Pattern not found.")
                return
            ok, msg = self.ledger.add_category_rule(
                defaults["keyword"], defaults["category"],
                defaults["case_sensitive"], defaults["enabled"],
            )
            if not ok:
                QMessageBox.warning(self, "Promote failed", msg)
                return
            new_rule = self.ledger.category_rules[-1]
            self.ledger.promote_pattern(merchant_key, category, new_rule.id, mode=mode)
            dlg.accept()
            self._pooled_cache = None
            self._populate_tree()
            QMessageBox.information(
                self, "Promoted",
                f"Created a Category Rule for '{defaults['keyword']}'. It "
                f"applies to every transaction from {merchant_display}.",
            )

        btn_green.clicked.connect(lambda: do_rate("green"))
        btn_red.clicked.connect(do_reject)
        btn_yellow.clicked.connect(lambda: do_rate("yellow"))
        btn_promote.clicked.connect(do_promote)

        dlg.exec()

    def _populate_tree(self):
        self.tree.clear()
        from collections import defaultdict
        from ui_helpers import get_transaction_display_amount

        # Group matches by the imported transaction's unique properties
        grouped = defaultdict(list)
        for m in self.matches:
            p_tx = m["parsed_tx"]
            key = (p_tx.get("date"), p_tx.get("description"), str(p_tx.get("amount", 0)))
            grouped[key].append(m)

        for key, match_list in grouped.items():
            p_tx = match_list[0]["parsed_tx"]

            # --- PARENT ROW: The Imported Transaction ---
            parent_item = QTreeWidgetItem(self.tree)
            parent_item.setText(0, "▼ IMPORTED")
            parent_item.setText(1, p_tx.get("date", ""))
            parent_item.setText(2, p_tx.get("description", ""))

            # Safely get amount
            amount = p_tx.get("amount", 0)
            if (amount == 0 or amount is None) and "lines" in p_tx:
                try:
                    amount = sum(float(line[1]) for line in p_tx["lines"] if len(line) >= 3)
                except Exception:
                    amount = 0

            parent_item.setText(3, format_money(abs(amount), self.ledger.base_currency))

            category = (p_tx.get("category_account")
                        or p_tx.get("contra_account", "Unknown"))
            merchant_key, merchant_display = normalize_merchant(p_tx.get("description", ""))
            self.tree.setItemWidget(parent_item, 4, self._create_confidence_tag(merchant_key, merchant_display, category))

            # Style parent to stand out (Teal background)
            font = parent_item.font(0)
            font.setBold(True)
            if self.is_dark_mode:
                bg_color = QColor("#22262E")  # Dark mode Surface 2
                fg_color = QColor("#F3F4F6")  # Dark mode off-white text
            else:
                bg_color = QColor("#e0f7fa")  # Light mode teal
                fg_color = QColor("#111827")  # Light mode dark gray text

            for col in range(6):
                parent_item.setFont(col, font)
                parent_item.setBackground(col, bg_color)
                parent_item.setForeground(col, fg_color) # Ensures text is always readable


            parent_item.setExpanded(True)

            # --- CHILD ROWS: Potential Duplicates ---
            for m in match_list:
                existing_tx = next((t for t in self.ledger.transactions if t.id == m["pending_id"]), None)
                if not existing_tx:
                    continue

                child_item = QTreeWidgetItem(parent_item)

                tier = m.get("tier", "yellow")
                date_diff = m.get("date_diff_days", 0)
                merchant_sim = m.get("merchant_similarity", 0.0)
                merchant_pct = f"{merchant_sim * 100:.0f}%"

                # 1. Col 0: Status (Restored Colored Dot)
                if tier == "green":
                    tooltip = f"GREEN MATCH\nExact amount, Date diff: {date_diff}d, Merchant: {merchant_pct}"
                else:
                    reasons = []
                    if date_diff > 1: reasons.append(f"Date is {date_diff} days apart")
                    if merchant_sim < 0.80: reasons.append(f"Merchant name similarity is only {merchant_pct}")
                    reason_text = ", ".join(reasons) if reasons else "Borderline match"
                    tooltip = f"YELLOW MATCH\nExact amount, but: {reason_text}"

                dot_widget = self._create_tier_indicator(tier, tooltip)
                self.tree.setItemWidget(child_item, 0, dot_widget)

                # 2. Cols 1-4: Data
                child_item.setText(1, existing_tx.date)
                child_item.setText(2, existing_tx.description)

                tx_amount = get_transaction_display_amount(self.ledger, existing_tx)
                child_item.setText(3, format_money(abs(tx_amount), self.ledger.base_currency))

                acc_name = existing_tx.lines[0].account_name if existing_tx.lines else "Unknown"
                child_item.setText(4, acc_name)

                # 3. Col 5: Action (Restored Dropdown)
                combo = QComboBox()
                combo.addItems(["Confirm (Merge)", "Reject (Import as New)"])
                # Default selection based on confidence
                combo.setCurrentIndex(0 if tier == "green" else 1)

                self.tree.setItemWidget(child_item, 5, combo)

                # Store reference to the match data on the item for retrieval later
                child_item.setData(0, Qt.ItemDataRole.UserRole, m)

    def get_confirmations(self):
        """Returns list of match dicts where user selected 'Confirm (Merge)'."""
        confirmations = []
        # Iterate all items in the tree
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            # Check if it's a child item (has a parent) and has our data
            if item.parent() is not None and item.data(0, Qt.ItemDataRole.UserRole):
                combo = self.tree.itemWidget(item, 5)
                if combo and combo.currentText() == "Confirm (Merge)":
                    confirmations.append(item.data(0, Qt.ItemDataRole.UserRole))
            iterator += 1
        return confirmations

    def get_rejections(self):
        """Returns list of parsed_tx dicts where user selected 'Reject (Import as New)'."""
        rejections = []
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if item.parent() is not None and item.data(0, Qt.ItemDataRole.UserRole):
                combo = self.tree.itemWidget(item, 5)
                if combo and combo.currentText() == "Reject (Import as New)":
                    match_data = item.data(0, Qt.ItemDataRole.UserRole)
                    rejections.append(match_data["parsed_tx"])
            iterator += 1
        return rejections


class ImportManager(QObject):
    """Manages all import/export operations, background threads, and progress dialogs."""
    data_imported = Signal()

    def __init__(self, ledger: GeneralLedger, parent: QWidget):
        super().__init__()
        self.gl = ledger
        self.parent = parent
        self.progress_dialog = None
        self.import_thread = None
        # The PDF import session: owned from the start of parsing until the
        # summary or cancellation completes, including the time the worksheet
        # dialog is open. Fields: phase ("parse" | "review" | "post"), thread,
        # data, post, dialog, files, started_at, merged, merge_errors. There is
        # no outcome field: the outcome is computed at each log write site.
        self._pdf_session = None

    # ------------------------------------------------------------ lifecycle
    def _active_import_thread(self):
        """The import QThread that is still running, or None."""
        thread = self.import_thread
        if thread is None:
            return None
        try:
            return thread if thread.isRunning() else None
        except RuntimeError:
            # The C++ object was already deleted after the thread finished.
            self.import_thread = None
            return None

    def is_import_running(self) -> bool:
        return (self._pdf_session is not None
                or self._active_import_thread() is not None)

    def _refuse_second_import(self) -> bool:
        """True when an import is already running (and the user was told)."""
        if not self.is_import_running():
            return False
        QMessageBox.information(
            self.parent, "Import Already Running",
            "An import is still running. Wait for it to finish before starting "
            "another one.")
        return True

    def _stop_thread(self, thread, timeout_ms: int) -> bool:
        """Ask ``thread`` to cancel and wait for it, bounded; True when stopped."""
        if thread is None:
            return True
        try:
            request_cancel = getattr(thread, "request_cancel", None)
            if callable(request_cancel):
                request_cancel()
            finished = thread.wait(int(timeout_ms))
            if not finished:
                logger.warning(
                    "Import thread did not stop within %sms; terminating it "
                    "before the ledger closes.", timeout_ms)
                try:
                    thread.terminate()
                    thread.wait(2000)
                except RuntimeError:
                    pass
            try:
                return not thread.isRunning()
            except RuntimeError:
                return True
        except RuntimeError:
            # Already deleted: nothing is running.
            return True
        except Exception as error:
            logger.warning("Could not stop the import thread cleanly: %s", error)
            return False

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """Stop the running import worker, bounded, before the ledger closes.

        A PDF import session stores its active worker (parse, worksheet post or
        declined-match post) on ``session["thread"]``; while the worksheet is in
        review, shutdown rejects the open dialog instead and lets the normal
        rejected path log ``cancelled_at_dialog`` and finish the session. OFX
        and CSV keep the ``self.import_thread`` path. The workers poll
        ``request_cancel()`` between rows, so a clean stop leaves every
        already-posted transaction durable. Returns True when the thread is no
        longer running. The caller (``BudgetApp.closeEvent``) closes the ledger
        only after this returns.
        """
        session = self._pdf_session
        if session is not None:
            dialog = session.get("dialog")
            if dialog is not None:
                try:
                    dialog.reject()
                except RuntimeError:
                    pass
                # Do not clear the session here: the dialog's exec() returns
                # and the normal rejected path logs cancelled_at_dialog and
                # calls _finish_pdf_session().
                return True
            thread = session.get("thread")
            stopped = self._stop_thread(thread, timeout_ms)
            self._finish_pdf_session()
            return stopped
        thread = self.import_thread
        self.import_thread = None
        return self._stop_thread(thread, timeout_ms)

    # ------------------------------------------------------- PDF import session
    def _finish_pdf_session(self):
        """The one teardown helper for a PDF import session.

        Closes the progress dialog if any, clears the session and
        ``self.import_thread`` and re-enables ``btn_import_pdf`` when the
        window has it. Every terminal PDF path calls it explicitly.
        """
        self._close_progress()
        self._pdf_session = None
        self.import_thread = None
        if hasattr(self.parent, "btn_import_pdf"):
            try:
                self.parent.btn_import_pdf.setEnabled(True)
            except RuntimeError:
                pass

    def _log_files(self, session, data=None):
        """The run-log ``files`` list: from data.files, else the session paths.

        No hashing happens here: a file record carries the hash computed when
        prepare read the file; a file whose hash/parse failed has ``None``.
        """
        if data is not None:
            return [{"name": record.file_name, "sha256": record.sha256}
                    for record in data.files]
        files = (session or {}).get("files") or []
        return [{"name": os.path.basename(str(path)), "sha256": None}
                for path in files]

    def _open_progress(self, label: str):
        """Show the modal progress dialog; Cancel asks the active worker to stop."""
        self.progress_dialog = QProgressDialog(
            label, "Cancel", 0, 100, self.parent)
        self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress_dialog.setAutoClose(True)
        self.progress_dialog.setMinimumDuration(500)
        self.progress_dialog.show()
        self.progress_dialog.canceled.connect(self._cancel_active_pdf_worker)

    def _close_progress(self):
        dialog = self.progress_dialog
        self.progress_dialog = None
        if dialog is not None:
            try:
                dialog.close()
            except RuntimeError:
                pass

    def _cancel_active_pdf_worker(self):
        """Progress-dialog Cancel: ask the session's active worker to stop."""
        session = self._pdf_session
        if session is None:
            return
        thread = session.get("thread")
        request_cancel = getattr(thread, "request_cancel", None)
        if callable(request_cancel):
            try:
                request_cancel()
            except RuntimeError:
                pass

    def _wire_pdf_thread(self, thread, finished_slot):
        """Connect one PDF worker's signals; progress Cancel asks it to stop."""
        thread.progress_signal.connect(self._update_progress)
        thread.finished_signal.connect(finished_slot)
        thread.error_signal.connect(self._on_pdf_error)
        # Real QThreads own their C++ object; fakes in tests need not provide
        # QThread.finished, so the deleteLater hook is optional.
        finished = getattr(thread, "finished", None)
        delete_later = getattr(thread, "deleteLater", None)
        if finished is not None and callable(delete_later):
            try:
                finished.connect(delete_later)
            except Exception:
                pass

    def _declined_match_keys(self, data, rejections):
        """Map declined-match rejections to staged Possible match row keys."""
        rejected_ids = set()
        for tx in rejections or []:
            imported_id = tx.get("imported_id") if isinstance(tx, dict) else None
            if imported_id:
                rejected_ids.add(imported_id)
        if not rejected_ids:
            return []
        return [row.row_key for row in data.rows
                if row.state == POSSIBLE_MATCH and not row.dropped
                and row.imported_id in rejected_ids]

    def start_pdf_import(self, bank: Optional[str], statement_type: str):
        if self._refuse_second_import():
            return
        files, _ = QFileDialog.getOpenFileNames(self.parent, "Import Bank Statement PDF", "", "PDF Files (*.pdf);;All Files (*)")
        if not files: return

        for name, t in [("Credit Card", "Liability"), ("Uncategorized Expense", "Expense"), ("Checking Account", "Asset")]:
            resolved, candidates = self.gl.resolve_account_name(name)
            if resolved is not None:
                # "checking Account" resolves to the seed "Checking Account".
                continue
            if candidates:
                QMessageBox.warning(
                    self.parent, "Account Ambiguous",
                    f"'{name}' matches more than one account: {', '.join(candidates)}. "
                    "Rename one of them first.")
                return
            ok, message = self.gl.create_account(name, t)
            if not ok:
                QMessageBox.warning(self.parent, "Account Not Created", message)
                return

        session = {
            "phase": "parse",
            "thread": None,
            "data": None,
            "post": None,
            "dialog": None,
            "files": list(files),
            "started_at": datetime.now(),
            "merged": 0,
            "merge_errors": [],
        }
        self._pdf_session = session

        thread = PdfWorksheetThread(
            files, self.gl, bank=bank, statement_type=statement_type)
        session["thread"] = thread
        session["phase"] = "parse"
        self._open_progress("Importing PDF Statements...")
        self._wire_pdf_thread(thread, self._on_pdf_worksheet_ready)

        if hasattr(self.parent, 'btn_import_pdf'):
            self.parent.btn_import_pdf.setEnabled(False)
        thread.start()

    def _on_pdf_worksheet_ready(self, data):
        """Parse finished: open the worksheet or log a parse cancel."""
        session = self._pdf_session
        self._close_progress()
        if session is None:
            return
        if data.cancelled:
            record = build_run_record(
                "cancelled_during_parse", self._log_files(session), data=None)
            append_import_run(config.IMPORT_RUN_LOG_PATH, record)
            self._finish_pdf_session()
            return

        session["data"] = data
        session["phase"] = "review"
        dialog = ImportWorksheetDialog(
            data, self.gl, self.parent,
            is_dark=getattr(self.parent, "is_dark_mode", False))
        session["dialog"] = dialog
        try:
            result = dialog.exec()
        finally:
            session["dialog"] = None
        if self._pdf_session is None:
            # An error while the dialog was open already finished the session.
            return
        if result != QDialog.DialogCode.Accepted:
            self._on_pdf_dialog_closed(data)
            return

        action, action_keys = dialog.action()
        if action == "post":
            session["phase"] = "post"
            thread = PdfPostThread(data, action_keys, self.gl)
            session["thread"] = thread
            self._open_progress("Posting PDF transactions...")
            self._wire_pdf_thread(thread, self._on_pdf_posted)
            thread.start()
        elif action in ("review", "done"):
            # No post worker: the empty summary is stored on the session and
            # _on_pdf_finished runs the merge dialog (Review) or summary (Done).
            empty = PostSummary(data.run_id, 0, 0, [], 0, False, 0)
            session["post"] = empty
            self._on_pdf_finished(0, build_review_dict(data, empty))
        else:
            self._on_pdf_dialog_closed(data)

    def _on_pdf_dialog_closed(self, data):
        """The worksheet was closed without a primary action: nothing posts."""
        session = self._pdf_session
        if session is None:
            return
        has_rows = bool(data.rows) if data is not None else False
        has_error = bool(data is not None and any(
            record.error for record in data.files))
        if not has_rows:
            outcome = "parse_failed" if has_error else "no_rows"
        else:
            outcome = "cancelled_at_dialog"
        record = build_run_record(
            outcome, self._log_files(session, data), data=data)
        append_import_run(config.IMPORT_RUN_LOG_PATH, record)
        self._finish_pdf_session()

    def _on_pdf_posted(self, post):
        """The worksheet post worker finished: store the summary and continue."""
        self._close_progress()
        session = self._pdf_session
        if session is None:
            return
        session["post"] = post
        data = session.get("data")
        if data is None:
            return
        self._on_pdf_finished(post.imported, build_review_dict(data, post))

    def _on_pdf_declined_finished(self, declined_post):
        """The declined-match post worker finished: merge summaries and finish."""
        self._close_progress()
        session = self._pdf_session
        if session is None:
            return
        data = session.get("data")
        post = session.get("post")
        if data is None or post is None:
            return
        self._complete_pdf_summary(
            data, post,
            declined=declined_post,
            merged=session.get("merged", 0) or 0,
            merge_errors=list(session.get("merge_errors", []) or []),
        )

    def _on_pdf_error(self, message):
        """A PDF worker raised an unexpected error: log, clean up, show the box."""
        session = self._pdf_session
        self._close_progress()
        if session is None:
            self.import_thread = None
            if hasattr(self.parent, "btn_import_pdf"):
                try:
                    self.parent.btn_import_pdf.setEnabled(True)
                except RuntimeError:
                    pass
            QMessageBox.critical(self.parent, "Import Error", message)
            return
        dialog = session.get("dialog")
        if dialog is not None:
            try:
                dialog.reject()
            except RuntimeError:
                pass
            session["dialog"] = None
        outcome = "post_failed" if session.get("phase") == "post" else "parse_failed"
        data = session.get("data")
        record = build_run_record(
            outcome, self._log_files(session, data), data=data,
            post=session.get("post"))
        append_import_run(config.IMPORT_RUN_LOG_PATH, record)
        self._finish_pdf_session()
        QMessageBox.critical(self.parent, "Import Error", message)

    def _complete_pdf_summary(self, data, post, declined, merged, merge_errors):
        """The single summary/log layer after the merge decision.

        ``declined`` is the second worker's summary (or None); this is the only
        layer that calls ``merge_summaries``. The outcome follows Decision 22
        on the merged summary; the log is written before the summary box.
        """
        session = self._pdf_session
        merged_post = merge_summaries(post, declined) if declined is not None else post
        final_posted = merged_post.imported
        possible = sum(1 for row in data.rows
                       if row.state == POSSIBLE_MATCH and not row.dropped)
        if merged_post.cancelled:
            outcome = "cancelled_during_post"
        elif final_posted > 0:
            outcome = "posted"
        elif merged_post.accepted > 0:
            outcome = "post_failed"
        elif possible > 0:
            outcome = "duplicates_only"
        else:
            outcome = "nothing_to_post"

        merged_count = merged or 0
        merge_error_list = list(merge_errors or [])
        record = build_run_record(
            outcome, self._log_files(session, data), data=data,
            post=merged_post, merged=merged_count)
        append_import_run(config.IMPORT_RUN_LOG_PATH, record)

        review = build_review_dict(data, merged_post)
        title, summary, needs_review, detail_lines, warn = self._compose_pdf_summary(
            review=review,
            final_posted=final_posted,
            cancelled=merged_post.cancelled,
            accepted=merged_post.accepted,
            merged=merged_count,
            merge_errors=merge_error_list,
        )
        self._show_pdf_summary(title, summary, needs_review, detail_lines, warn)
        self._finish_pdf_session()
        self.data_imported.emit()

    def _compose_pdf_summary(self, review, final_posted, cancelled, accepted,
                             merged, merge_errors):
        """Decision 18 copy and the box title for any final posted count.

        Shared by the session path and direct callers of ``_on_pdf_finished``.
        The leading sentence is never "Imported 0 transactions successfully.";
        a cancelled or merges-only sentence never mentions already-imported
        rows; the old "Skipped N line(s) already imported" append only applies
        when rows were actually posted.
        """
        skipped = review.get("skipped_lines", []) or []
        mismatches = review.get("balance_mismatches", []) or []
        unverified = review.get("unverified_count", 0) or 0
        rejected = review.get("rejected_by_ledger", []) or []
        not_posted = review.get("not_posted", []) or []
        duplicates = review.get("skipped_duplicates", 0) or 0
        merge_errors = list(merge_errors or [])

        if final_posted > 0:
            if cancelled:
                total_intended = accepted if accepted is not None else final_posted
                summary = (
                    f"Posted {final_posted} of {total_intended} rows before "
                    "cancelling.")
            else:
                summary = f"Imported {final_posted} transactions successfully."
        else:
            if cancelled:
                summary = "Nothing was posted; the import was cancelled."
            elif merged > 0:
                if merged == 1:
                    summary = ("Nothing was posted. 1 possible duplicate was "
                               "merged into existing rows.")
                else:
                    summary = (f"Nothing was posted. {merged} possible "
                               "duplicates were merged into existing rows.")
            elif duplicates > 0:
                summary = (
                    f"Nothing new was posted. Skipped {duplicates} line(s) "
                    "already imported from this statement (duplicate statement id).")
            else:
                summary = "Nothing was posted."

        if duplicates and final_posted > 0:
            summary += (
                f"\n\nSkipped {duplicates} line(s) already imported from this "
                "statement (duplicate statement id).")

        needs_review = bool(
            skipped or mismatches or unverified or not_posted or rejected
            or merge_errors)
        if needs_review:
            parts = []
            if skipped:
                parts.append(f"{len(skipped)} line(s) could not be parsed as transactions")
            if mismatches:
                parts.append(f"{len(mismatches)} transaction(s) failed a balance sanity check")
            if unverified:
                parts.append(f"{unverified} transaction(s) could not be balance-checked")
            if not_posted:
                parts.append(f"{len(not_posted)} row(s) were not posted")
            if rejected:
                parts.append(f"{len(rejected)} transaction(s) were rejected by the ledger")
            if merge_errors:
                parts.append(f"{len(merge_errors)} suggested merge(s) could not be applied")
            summary += ("\n\nHowever, " + "; ".join(parts)
                        + ". Please review before trusting this import.")

        if needs_review:
            title = "Import Complete - Review Needed"
        elif final_posted > 0 and not cancelled:
            title = "Success"
        else:
            title = "Import Complete"

        detail_lines = []
        if not_posted:
            detail_lines.append("=== Rows not posted ===")
            for item in not_posted[:50]:
                detail_lines.append(
                    f"[{item.get('file', '')}] {item.get('date', '')} - "
                    f"{item.get('description', '')}: {item.get('reason', '')}")
            if len(not_posted) > 50:
                detail_lines.append(f"... and {len(not_posted) - 50} more")
            detail_lines.append("")
        if skipped:
            detail_lines.append("=== Lines that could not be parsed ===")
            for item in skipped[:50]:
                detail_lines.append(
                    f"[{item['file']}] {item['reason']}\n    {item['line']}")
            if len(skipped) > 50:
                detail_lines.append(f"... and {len(skipped) - 50} more")
            detail_lines.append("")
        if mismatches:
            detail_lines.append("=== Transactions that failed the balance check ===")
            for item in mismatches[:50]:
                detail_lines.append(
                    f"[{item['file']}] {item['date']} - {item['description']}: "
                    f"{item['detail']}")
            if len(mismatches) > 50:
                detail_lines.append(f"... and {len(mismatches) - 50} more")
            detail_lines.append("")
        if rejected:
            detail_lines.append("=== Transactions rejected by the ledger ===")
            for item in rejected[:50]:
                detail_lines.append(
                    f"[{item['file']}] {item['date']} - {item['description']}: "
                    f"{item['reason']}")
            if len(rejected) > 50:
                detail_lines.append(f"... and {len(rejected) - 50} more")
            detail_lines.append("")
        if merge_errors:
            detail_lines.append("=== Suggested merges that could not be applied ===")
            detail_lines.extend(f"- {message}" for message in merge_errors)
            detail_lines.append("")

        warn = bool(skipped or mismatches or merge_errors)
        return title, summary, needs_review, detail_lines, warn

    def _show_pdf_summary(self, title, summary, needs_review, detail_lines, warn):
        """The no-review branch is the static information box; only the
        needs-review branch builds a QMessageBox instance."""
        if needs_review:
            box = QMessageBox(self.parent)
            box.setIcon(
                QMessageBox.Icon.Warning if warn else QMessageBox.Icon.Information)
            box.setWindowTitle(title)
            box.setText(summary)
            if detail_lines:
                box.setDetailedText("\n".join(detail_lines))
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.exec()
        else:
            QMessageBox.information(self.parent, title, summary)

    def _on_pdf_finished_direct(self, imported_count: int, review: dict):
        """The direct-caller path (no PDF session): old summary flow, no log.

        The merge dialog still runs ``_process_confirmed_matches`` and the
        ``_process_rejected_matches`` fallback; the leading sentence and box
        title follow Decision 18 like the session path.
        """
        self.import_thread = None
        self._close_progress()
        if hasattr(self.parent, "btn_import_pdf"):
            try:
                self.parent.btn_import_pdf.setEnabled(True)
            except RuntimeError:
                pass

        suggested_matches = review.get("suggested_matches", [])
        merge_errors: List[str] = []
        merged = 0
        if suggested_matches:
            dialog = SuggestedMatchesDialog(suggested_matches, self.gl, self.parent)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                confirmations = dialog.get_confirmations()
                merge_errors = self._process_confirmed_matches(confirmations)
                merged = len(confirmations) - len(merge_errors)
                rejected_count = self._process_rejected_matches(
                    dialog.get_rejections(), source="pdf")
                imported_count += rejected_count

        cancelled = bool(review.get("cancelled", False))
        accepted = review.get("accepted")
        if accepted is None:
            accepted = imported_count
        title, summary, needs_review, detail_lines, warn = self._compose_pdf_summary(
            review=review,
            final_posted=imported_count,
            cancelled=cancelled,
            accepted=accepted,
            merged=merged,
            merge_errors=merge_errors,
        )
        self._show_pdf_summary(title, summary, needs_review, detail_lines, warn)
        self.data_imported.emit()

    def start_ofx_import(self):
        if self._refuse_second_import():
            return
        files, _ = QFileDialog.getOpenFileNames(self.parent, "Import OFX/QFX Bank Feed", "", "Bank Feeds (*.ofx *.qfx);;All Files (*)")
        if not files: return

        self.progress_dialog = QProgressDialog("Importing OFX/QFX...", "Cancel", 0, 100, self.parent)
        self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress_dialog.setAutoClose(True)
        self.progress_dialog.setMinimumDuration(500)
        self.progress_dialog.show()

        self.import_thread = OFXImportThread(files, self.gl)
        self.import_thread.progress_signal.connect(self._update_progress)
        self.import_thread.finished_signal.connect(self._on_ofx_finished)
        self.import_thread.error_signal.connect(self._on_import_error)
        self.import_thread.finished.connect(self.import_thread.deleteLater)
        self.import_thread.start()

    def export_ledger_csv(self):
        path, _ = QFileDialog.getSaveFileName(self.parent, "Export Ledger CSV", "", "CSV Files (*.csv);;All Files (*)")
        if not path: return
        try:
            self.gl.export_journal_csv(path)
            QMessageBox.information(self.parent, "Export complete", f"Ledger exported to:\n{path}")
        except Exception as e:
            QMessageBox.critical(self.parent, "Export failed", str(e))

    def import_ledger_csv(self):
        if self._refuse_second_import():
            return
        files, _ = QFileDialog.getOpenFileNames(self.parent, "Import Ledger CSV", "", "CSV Files (*.csv);;All Files (*)")
        if not files: return
        total = 0
        for path in files:
            try:
                n = self.gl.import_ledger_csv(path)
                total += n
            except Exception as e:
                QMessageBox.warning(self.parent, "Import error", f"Failed to import {os.path.basename(path)}:\n{e}")
        QMessageBox.information(self.parent, "Import complete", f"Imported {total} transactions from CSV.")
        self.data_imported.emit()

    def _update_progress(self, percent: int, message: str):
        dialog = self.progress_dialog
        if dialog is not None:
            try:
                dialog.setValue(percent)
                dialog.setLabelText(message)
            except (RuntimeError, AttributeError):
                # RuntimeError catches "wrapped C++ object is deleted"
                # AttributeError catches if it somehow becomes None
                pass

    def _on_import_error(self, error_message: str):
        self.import_thread = None
        if self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog = None
        if hasattr(self.parent, 'btn_import_pdf'):
            self.parent.btn_import_pdf.setEnabled(True)
        QMessageBox.critical(self.parent, "Import Error", error_message)

    def _on_pdf_finished(self, imported_count: int, review: dict):
        """Summary / SuggestedMatchesDialog logic for PDF runs.

        With an active PDF session it uses the session's ``data`` and ``post``
        and routes through ``_complete_pdf_summary`` (log, summary, finish,
        ``data_imported``). Direct callers without a session keep the old
        summary path and the ``_process_rejected_matches`` fallback.
        """
        session = self._pdf_session
        if session is None:
            self._on_pdf_finished_direct(imported_count, review)
            return
        data = session.get("data")
        post = session.get("post")
        if data is None or post is None:
            self._on_pdf_finished_direct(imported_count, review)
            return

        # A cancelled worksheet post skips the merge dialog and the declined
        # worker entirely: nothing more may be posted after a cancel.
        if post.cancelled:
            self._complete_pdf_summary(
                data, post, declined=None, merged=0, merge_errors=[])
            return

        suggested_matches = review.get("suggested_matches", [])
        if suggested_matches:
            dialog = SuggestedMatchesDialog(suggested_matches, self.gl, self.parent)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._complete_pdf_summary(
                    data, post, declined=None, merged=0, merge_errors=[])
                return
            confirmations = dialog.get_confirmations()
            rejections = dialog.get_rejections()
            merge_errors = self._process_confirmed_matches(confirmations)
            merged = len(confirmations) - len(merge_errors)
            declined_keys = self._declined_match_keys(data, rejections)
            if declined_keys:
                # Declined Possible matches post in a second worker through the
                # same writer; the merge counts ride on the session because the
                # worker's finished_signal carries only its PostSummary.
                session["merged"] = merged
                session["merge_errors"] = merge_errors
                session["phase"] = "post"
                thread = PdfPostThread(
                    data, declined_keys, self.gl, allow_possible_match=True)
                session["thread"] = thread
                self._open_progress("Posting declined matches...")
                self._wire_pdf_thread(thread, self._on_pdf_declined_finished)
                thread.start()
                return
            self._complete_pdf_summary(
                data, post, declined=None, merged=merged,
                merge_errors=merge_errors)
            return

        self._complete_pdf_summary(
            data, post, declined=None, merged=0, merge_errors=[])

    def _on_ofx_finished(self, imported_count: int, review: dict):
        self.import_thread = None
        if self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog = None

        suggested_matches = review.get("suggested_matches", [])
        total_skipped = review.get("skipped_count", 0)
        duplicate_skips = review.get("skipped_duplicates", 0)
        new_accounts = review.get("new_accounts", [])
        merge_errors: List[str] = []

        if new_accounts:
            names = ", ".join([f"{n} ({t})" for n, t in new_accounts])
            logger.info(f"OFX Import: Auto-created accounts: {names}")

        if suggested_matches:
            dialog = SuggestedMatchesDialog(suggested_matches, self.gl, self.parent)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                merge_errors = self._process_confirmed_matches(dialog.get_confirmations())
                rejected_count = self._process_rejected_matches(dialog.get_rejections(), source="ofx")
                imported_count += rejected_count

        summary_msg = f"Successfully imported {imported_count} transaction(s).\n"
        # A partial failure still commits the rows posted before it stopped and
        # reports the reason on review["error"]; a plain success box would hide
        # both the committed count and the reason from the user.
        import_error = review.get("error")
        if import_error:
            summary_msg = (
                f"The import stopped after {imported_count} transaction(s) were "
                f"committed; those rows are already in the ledger.\n\n"
                f"Reason: {import_error}\n\n")
        if total_skipped > 0: summary_msg += f"Skipped/Rejected by Ledger: {total_skipped}.\n"
        if duplicate_skips > 0:
            summary_msg += (f"{duplicate_skips} transaction(s) were already imported from this "
                            "account (duplicate FITID) and were skipped.\n")
        if merge_errors:
            summary_msg += f"\n{len(merge_errors)} suggested merge(s) could not be applied:\n"
            summary_msg += "\n".join(f"  - {message}" for message in merge_errors) + "\n"
        needs_review = review.get("needs_review", [])
        if needs_review:
            summary_msg += f"\n{len(needs_review)} transaction(s) need review:\n"
            for item in needs_review[:5]:
                summary_msg += f"  {item['date']} {item['description']}: {item['reason']}\n"
        for warning in review.get("balance_warnings", []):
            summary_msg += (
                f"\nBalance check for {warning['account']}: statement says "
                f"{warning['statement_balance']}, ledger has {warning['ledger_balance']} "
                f"as of {warning['end_date']}. Check for missing or duplicate rows.\n")
        summary_msg += "\nNote: Transactions are currently categorized as 'Uncategorized'. Please review them in the Transactions tab or set up Category Rules."
        clearing_transfers = review.get("clearing_account_transfers", 0)
        if clearing_transfers:
            summary_msg += (
                f"\n\nClearing account: {clearing_transfers} imported transaction(s) were posted "
                "against 'Uncategorized Transfer', an Asset clearing account. That account keeps "
                "a negative balance until you recategorize each of those transactions against the "
                "account the money actually came from (or split the transaction across it).\n")
        if import_error:
            QMessageBox.warning(
                self.parent, "Import Stopped - Review Needed", summary_msg)
        else:
            QMessageBox.information(self.parent, "Import Complete", summary_msg)

        self.data_imported.emit()

    def _process_confirmed_matches(self, confirmations: List[Dict[str, Any]]) -> List[str]:
        """Apply the merges the user confirmed in the suggested-matches dialog.

        Returns one human-readable message per merge that could not be applied,
        so the caller can show it instead of reporting success. A bank_to_bank
        merge removes the statement line's existing duplicate row; if that row
        cannot be voided (it is reconciled, or locked) the merge is refused
        BEFORE the pending row is edited, because reconciling the merged row
        anyway would leave two reconciled rows for the same money.
        """
        errors: List[str] = []
        for conf in confirmations:
            pending_id = conf["pending_id"]
            p_tx = conf["parsed_tx"]
            match_type = conf.get("match_type", "mobile_to_bank")
            bank_date = p_tx.get("date")
            if "statement_balance" in p_tx:
                bank_date = normalize_statement_date(bank_date) or datetime.now().strftime("%Y-%m-%d")
            bank_desc = p_tx.get("description", "")
            incoming_imp_id = p_tx.get("imported_id")
            tx = next((t for t in self.gl.transactions if t.id == pending_id), None)
            if tx is None:
                message = (f"Merge skipped: pending transaction {pending_id} "
                           "no longer exists.")
                logger.error(message)
                errors.append(message)
                continue

            if match_type == "bank_to_bank" and incoming_imp_id:
                # The statement line already reached the ledger through another
                # import; that duplicate row is what this merge consolidates.
                # Never target the pending row itself (a re-import of the same
                # statement matches its own row).
                duplicate_tx = next(
                    (t for t in self.gl.transactions
                     if t.imported_id == incoming_imp_id and not t.is_voided
                     and t.id != pending_id),
                    None)
                if duplicate_tx is not None:
                    if duplicate_tx.reconciled:
                        message = (
                            f"Merge failed for transaction {pending_id}: the duplicate "
                            f"transaction {duplicate_tx.id} for statement id "
                            f"'{incoming_imp_id}' is reconciled and cannot be voided. "
                            "Unreconcile it first; nothing was merged.")
                        logger.error(message)
                        errors.append(message)
                        continue
                    void_ok, void_msg = self.gl.void_transaction(duplicate_tx.id)
                    if not void_ok:
                        message = (
                            f"Merge failed for transaction {pending_id}: could not void "
                            f"the duplicate transaction {duplicate_tx.id} "
                            f"({void_msg}). Nothing was merged.")
                        logger.error(message)
                        errors.append(message)
                        continue

            # l.fx keeps a foreign-currency line's native amount and rate through the edit.
            existing_lines = [(l.id, l.account_name, l.dr, l.cr, l.fx) for l in tx.lines]
            # Record the incoming statement's fitid on the merged row. Without
            # it the merge keeps the pending row's old id, and re-parsing the
            # same statement sees an unknown fitid and imports a duplicate.
            ok, msg, new_tx_id = self.gl.edit_transaction(
                pending_id, bank_date, bank_desc, existing_lines,
                imported_id=incoming_imp_id)
            if not ok:
                message = f"Failed to merge match {pending_id}: {msg}"
                logger.error(message)
                errors.append(message)
                continue
            if new_tx_id is not None:
                self.gl.mark_reconciled(new_tx_id, True)
        return errors

    def _process_rejected_matches(self, rejected_txs: List[Dict[str, Any]], source: str):
        imported = 0
        for tx in rejected_txs:
            date_str = tx.get("date")
            if source == "pdf":
                date_str = normalize_statement_date(date_str) or datetime.now().strftime("%Y-%m-%d")
            desc = tx.get("description", "")
            lines = lines_with_fx(tx)
            imp_id = tx.get("imported_id")
            if not imp_id and source == "pdf":
                amount = tx.get("amount", 0)
                file_key = tx.get("file_key")
                # A rejected match has no fitid of its own here. The id still
                # has to be statement-specific: without the file fingerprint
                # the same date/description/amount rejected from two different
                # PDFs collides, and the second re-post is refused as a
                # duplicate imported_id.
                if file_key:
                    imp_id = f"rejected::{file_key}::{date_str}::{desc[:40]}::{amount}"
                else:
                    imp_id = f"rejected::{date_str}::{desc[:40]}::{amount}"
            ok, msg = self.gl.record_transaction(date_str, desc, lines, imported_id=imp_id, persist=True, surface="import")
            if ok:
                imported += 1
                record_merchant_learning_for_last_transaction(
                    self.gl, desc,
                    merchant_key=tx.get("merchant_key"),
                    merchant_display=tx.get("merchant_display"),
                    category_suggested=tx.get("category_suggested"),
                    category_line_index=category_leg_index(tx),
                )
                if source == "pdf" and tx.get("statement_balance") is not None:
                    self.gl.record_statement_balance(tx["contra_account"], date_str, tx["statement_balance"], source="rejected_match")
        return imported
