# ui_main.py ver 2.0 - Modernized with side navigation
# For CogniFinance ver 0.9.73

import os
import io
import json
import threading
import urllib.error
import urllib.request
import logging
import qrcode
import time
import html_renderers
from typing import List, Dict, Any, Optional

try:
    import keyring
except Exception:
    keyring = None

# Keyring service/key names (namespaced by DB directory)
DB_DIR = os.path.dirname(os.path.abspath(__file__))  # Will be overridden in BudgetApp
KEYRING_SERVICE_NAME = "CogniFinance"
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QTextEdit, QPushButton, QFileDialog, QMessageBox,
    QGridLayout, QLineEdit, QFormLayout, QScrollArea, QSplitter,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QDateEdit, QGroupBox, QDialog, QDialogButtonBox, QSizePolicy,
    QAbstractItemView, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem,
    QProgressDialog, QStyleOptionViewItem, QStyle, QStackedWidget, QListWidget,
    QListWidgetItem, QSpacerItem, QFrame, QCheckBox, QToolButton
)
from PySide6.QtCore import Qt, QDate, QEvent, QTimer, Signal, QSize
from PySide6.QtGui import QColor, QFont, QPixmap, QImage, QDoubleValidator, QStandardItemModel, QStandardItem, QPalette, QBrush, QIcon, QPainter, QPen, QGuiApplication
from pathlib import Path
from datetime import datetime

from ledger import GeneralLedger, Budget, ZERO
from parser_integration import parse_statement_to_transactions
from pdf_import import PDFImportThread
from decimal import Decimal
from notification_center import NotificationCenter, NotificationStore, Severity
from notification_widgets import NotificationBell
from log_tab import LogTab
from audit_tab import AuditTab
from tax_tab import TaxTab
from investments_tab import InvestmentsAndCryptoTab
from simple_investments_tab import SimpleInvestmentsTab
from simple_tax_tab import SimpleTaxTab
from ofx_import import parse_ofx_to_ledger_transactions, OFXImportThread
from TestRunnerManager import TestRunnerManager
from graphs import ChartsTab
from category_rules_tab import CategoryRulesTab
from backup_manager import BackupManager
from ui_helpers import (
    add_refresh_row, setup_table_headers, fit_table_columns,
    money_item, get_transaction_display_amount, create_account_combo,
    discard_drafts, iter_objects, rebind_ledger
)
from transaction_dialogs import AddTransactionDialog, EditTransactionDialog
from ui_transactions_tab import TransactionsTab
from budgets_tab import BudgetsTab
from add_edit_tab import AddEditTab
from import_manager import ImportManager
from sync_tab import SyncTab
from reports_tab import ReportsTab
from reconcile_tab import ReconcileTab
from config import NOTIFICATIONS_PATH, BACKUP_DIR, UI_CONFIG_PATH, APP_VERSION, actor_name
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from settings_tab import SettingsTab, BASE_CURRENCY_CHOICES
from currency import format_money as _format_money, normalize_currency
from html import escape as _html_escape
from recurring_tab import RecurringTab
import simple_mode
import shell_config
import activity_monitor
import lock_screen
from simple_home_tab import SimpleHomeTab
from simple_money_tab import SimpleMoneyTab
from simple_plans_tab import SimplePlansTab
from simple_reports_tab import SimpleReportsTab
from simple_review_tab import SimpleReviewTab
from simple_sync_tab import SimpleSyncTab
from simple_settings_tab import SimpleSettingsTab
import budget_summary
import ui_config
from crypto_envelope import unlock_with_primary, unlock_with_recovery

logger = logging.getLogger(__name__)

TAB_ICONS = {
    "Overview": "overview.svg",
    "Simple Home": "overview.svg",
    "Simple Money": "transactions.svg",
    "Plans": "budget.svg",
    "Simple Reports": "report.svg",
    "Reconciliation": "reconciliation.svg",
    "Transactions": "transactions.svg",
    "Add/Edit": "add_edit.svg",
    "Budgets": "budget.svg",
    "Recurring": "recurring.svg",
    "Investments": "investments.svg",
    "Charts": "chart.svg",
    "Reports": "report.svg",
    "Accounts": "accounts.svg",
    "Balance Sheet": "balance.svg",
    "Category Rules": "rules.svg",
    "Taxes": "taxes.svg",
    "Mobile Sync": "sync.svg",
    "Logs": "log.svg",
    "Audit Log": "audit.svg",
    "Settings": "settings.svg",
    "Simple Sync": "sync.svg",
    "Simple Settings": "settings.svg",
    "Simple Investments": "investments.svg",
    "Simple Taxes": "taxes.svg",
    "Simple Review": "reconciliation.svg",
}

# --- MASTER COLOR PALETTES ---
LIGHT_MODE_QSS = """
/* Base canvas is now a slightly darker off-white for depth */
QWidget { background-color: #F3F4F6; color: #111827; }
QMainWindow { background-color: #F3F4F6; }

/* Data loading areas (Inputs, Tables, Text Edits) use the softer off-white */
QTextEdit, QPlainTextEdit, QLineEdit, QSpinBox, QDateEdit {
    background-color: #F9FAFB; color: #111827; border: 1px solid #E5E7EB; border-radius: 6px; padding: 6px;
    selection-background-color: #10B981; selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus { border: 1px solid #10B981; }

QComboBox { background-color: #F9FAFB; color: #111827; border: 1px solid #E5E7EB; border-radius: 6px; padding: 5px 10px; }
QComboBox::drop-down { border: none; background-color: transparent; width: 24px; }
QComboBox QFrame { background-color: #F9FAFB; border: 1px solid #E5E7EB; border-radius: 6px; }
QComboBox QAbstractItemView { background-color: #F9FAFB; color: #111827; selection-background-color: #F3F4F6; selection-color: #10B981; border: none; border-radius: 6px; outline: none; padding: 2px; }

QTableWidget, QTreeWidget, QTreeView, QTableView, QListWidget {
    background-color: #F9FAFB; alternate-background-color: #FFFFFF; color: #111827; gridline-color: #E5E7EB; border: 1px solid #E5E7EB; border-radius: 6px; outline: none;
}
QHeaderView::section { background-color: #E5E7EB; color: #6B7280; border: none; border-bottom: 1px solid #D1D5DB; border-right: 1px solid #D1D5DB; padding: 6px; font-weight: bold; }

QTableWidget::item:selected, QTreeWidget::item:selected { background-color: #ECFDF5; color: #059669; }

QPushButton { background-color: #10B981; color: #FFFFFF; border: none; padding: 8px 18px; border-radius: 6px; font-weight: bold; }
QPushButton:hover { background-color: #059669; }
QPushButton:pressed { background-color: #047857; }
QPushButton:disabled { background-color: #E5E7EB; color: #9CA3AF; }

QGroupBox { border: 1px solid #E5E7EB; border-radius: 8px; margin-top: 12px; color: #111827; font-weight: bold; background-color: #F9FAFB; }
QGroupBox::title { subcontrol-origin: margin; left: 16px; padding: 0 8px; color: #10B981; }

QScrollBar:vertical { background: #F3F4F6; width: 10px; margin: 0px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #D1D5DB; min-height: 20px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #9CA3AF; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }

QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #D1D5DB; border-radius: 4px; background-color: #F9FAFB; }
QCheckBox::indicator:checked { background-color: #10B981; border: 1px solid #10B981; }

QLabel { color: #111827; background: transparent; }
"""

DARK_MODE_QSS = """
QWidget { background-color: #111318; color: #F3F4F6; }
QMainWindow { background-color: #111318; }
QTextEdit, QPlainTextEdit, QLineEdit, QSpinBox, QDateEdit {
    background-color: #1A1D24; color: #F3F4F6; border: 1px solid #2D323C; border-radius: 6px; padding: 6px;
    selection-background-color: #10B981; selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus { border: 1px solid #10B981; }
QComboBox { background-color: #1A1D24; color: #F3F4F6; border: 1px solid #2D323C; border-radius: 6px; padding: 5px 10px; }
QComboBox::drop-down { border: none; background-color: transparent; width: 24px; }
QComboBox QFrame { background-color: #1A1D24; border: 1px solid #2D323C; border-radius: 6px; }
QComboBox QAbstractItemView { background-color: #22262E; color: #F3F4F6; selection-background-color: #2A2F3A; selection-color: #10B981; border: none; border-radius: 6px; outline: none; padding: 2px; }
QTableWidget, QTreeWidget, QTreeView, QTableView, QListWidget {
    background-color: #1A1D24; alternate-background-color: #16191F; color: #F3F4F6; gridline-color: #2D323C; border: 1px solid #2D323C; border-radius: 6px; outline: none;
}
QHeaderView::section { background-color: #22262E; color: #9CA3AF; border: none; border-bottom: 1px solid #2D323C; border-right: 1px solid #2D323C; padding: 6px; font-weight: bold; }
QTableWidget::item:selected, QTreeWidget::item:selected { background-color: #2A2F3A; color: #10B981; }
QPushButton { background-color: #10B981; color: #FFFFFF; border: none; padding: 8px 18px; border-radius: 6px; font-weight: bold; }
QPushButton:hover { background-color: #059669; }
QPushButton:pressed { background-color: #047857; }
QPushButton:disabled { background-color: #2A2F3A; color: #6B7280; }
QGroupBox { border: 1px solid #2D323C; border-radius: 8px; margin-top: 12px; color: #F3F4F6; font-weight: bold; background-color: #1A1D24; }
QGroupBox::title { subcontrol-origin: margin; left: 16px; padding: 0 8px; color: #10B981; }
QScrollBar:vertical { background: #111318; width: 10px; margin: 0px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #2D323C; min-height: 20px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #3B4252; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #2D323C; border-radius: 4px; background-color: #1A1D24; }
QCheckBox::indicator:checked { background-color: #10B981; border: 1px solid #10B981; }
QLabel { color: #F3F4F6; background: transparent; }
"""


def _save_window_geometry(width: int, height: int) -> None:
    """Persist current window size to ui_config.json for the next launch."""
    try:
        ui_config.update_ui_config({"window_width": width, "window_height": height})
    except Exception:
        # Best-effort — should not block shutdown
        pass

# Account types that can hold a foreign currency. Categories (Expense/Revenue)
# and Equity are always kept in the base currency.
CURRENCY_CAPABLE_TYPES = ("Asset", "Liability")


def format_money(amount, code: str) -> str:
    """'1,234.50 USD' using the currency's own number of decimals."""
    return _format_money(amount, code, show_code=True)


class ShrinkableStack(QStackedWidget):
    def minimumSizeHint(self):
        return QSize(0, 0)

class NavigationButton(QToolButton):
    """Custom button for sidebar navigation with hover/active states."""
    def __init__(self, text: str, icon_filename: str = None, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedHeight(45)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.full_text = text
        self.target_name = text   # the screen this button opens (never relabeled)

        # FIX 1: Set objectName to bypass global qt_material theme interference
        self.setObjectName("NavButton")

        if icon_filename:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            icon_path = os.path.join(base_dir, "icons", icon_filename)
            if os.path.exists(icon_path):
                icon = QIcon(icon_path)
                self.setIcon(icon)
                self.setIconSize(QSize(24, 24))

        self.setText(text)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._update_style()

    def apply_theme_colors(self, text_color: str, hover_bg: str):
        """Updates button colors based on the global theme."""
        self._text_color = text_color
        self._hover_bg = hover_bg
        self._update_style()

    def update_colors_for_theme(self, text_color: str, hover_bg: str):
        """Called by the sidebar to update colors when theme changes."""
        self._text_color = text_color
        self._hover_bg = hover_bg
        self._update_style() # Re-apply the style with new colors

    def _update_style(self):
        text_color = getattr(self, '_text_color', '#111827')
        hover_bg = getattr(self, '_hover_bg', '#F3F4F6')
        active_bg = "#10B981"
        active_border = "#059669"
        active_hover = "#059669"

        if self.isChecked():
            self.setStyleSheet(f"""
                QToolButton {{
                    background-color: {active_bg}; color: white; border: none;
                    border-left: 4px solid {active_border}; font-weight: bold;
                    text-align: left; padding-left: 16px;
                }}
                QToolButton:hover {{ background-color: {active_hover}; color: white; }}
            """)
        else:
            self.setStyleSheet(f"""
                QToolButton {{
                    background-color: transparent; color: {text_color}; border: none;
                    border-left: 4px solid transparent; padding-left: 16px; text-align: left;
                }}
                QToolButton:hover {{ background-color: {hover_bg}; color: {text_color}; }}
            """)

    def set_label(self, text: str):
        """Change the visible label without changing which screen opens.

        Simple Mode calls the Overview screen "Home", for example. While
        the sidebar is collapsed the text stays empty and only the
        tooltip carries the label.
        """
        self.full_text = text
        if self.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly:
            self.setToolTip(text)
        else:
            self.setText(text)

    def set_collapsed(self, collapsed: bool):
        """Toggle between icon-only and icon+text modes."""
        text_color = getattr(self, '_text_color', '#111827')
        hover_bg = getattr(self, '_hover_bg', '#F3F4F6')
        active_bg = "#10B981"
        active_border = "#059669"
        active_hover = "#059669"

        if collapsed:
            self.setText("")
            self.setToolTip(self.full_text)
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            self.setStyleSheet(f"""
                QToolButton {{
                    background-color: transparent;
                    border: none;
                    border-left: 4px solid transparent;
                    padding-left: 14px;
                    text-align: center;
                }}
                QToolButton:hover {{
                    background-color: {hover_bg};
                }}
                QToolButton:checked {{
                    background-color: {active_bg};
                    border-left: 4px solid {active_border};
                    padding-left: 14px;
                }}
                QToolButton:checked:hover {{
                    background-color: {active_hover};
                }}
            """)
        else:
            self.setText(self.full_text)
            self.setToolTip("")
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self._update_style()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self._update_style()

class CollapsibleSidebar(QWidget):
    """Collapsible navigation sidebar."""
    tab_changed = Signal(int)

    def __init__(self, tab_names: List[str], parent=None):
        super().__init__(parent)
        self.setFixedWidth(220)
        self.is_collapsed = False
        self.buttons = []
        self.tab_names = tab_names

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header with collapse button
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 10, 10, 10)

        self.app_label = QLabel("CogniFinance")
        self.app_label.setStyleSheet("""
            color: #007d32;
            font-family: 'Inter', sans-serif;
            font-size: 18px;
            font-weight: bold;
        """)

        # Create collapse button with proper icon
        self.collapse_btn = QPushButton()
        self.collapse_btn.setFixedSize(30, 30)
        self.collapse_btn.setIcon(self._create_collapse_icon(False))
        self.collapse_btn.setIconSize(self.collapse_btn.size())
        self.collapse_btn.setStyleSheet("""
            QPushButton {
                background-color: #e8f5e9;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #c8e6c9;
            }
        """)
        self.collapse_btn.clicked.connect(self.toggle_collapse)

        header_layout.addWidget(self.app_label)
        header_layout.addStretch()
        header_layout.addWidget(self.collapse_btn)

        layout.addWidget(header)

        # Navigation buttons container
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_scroll.setStyleSheet("border: none; background-color: transparent;")

        self.nav_container = QWidget()
        self.nav_layout = QVBoxLayout(self.nav_container)
        self.nav_layout.setContentsMargins(0, 0, 0, 0)
        self.nav_layout.setSpacing(2)
        self.nav_layout.addStretch()

        self.nav_scroll.setWidget(self.nav_container)
        layout.addWidget(self.nav_scroll, 1)

        # Create navigation buttons with icons
        tab_icons = self._create_tab_icons()
        for i, name in enumerate(tab_names):
            icon_file = TAB_ICONS.get(name)
            btn = NavigationButton(name, icon_file)
            btn.clicked.connect(lambda checked, idx=i: self._on_button_clicked(idx))
            self.buttons.append(btn)
            self.nav_layout.insertWidget(i, btn)

        # Footer with version
        self.footer_label = QLabel(f"v{APP_VERSION}")
        self.footer_label.setStyleSheet("color: #999; padding: 10px; font-size: 11px;")
        self.footer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.footer_label)

        # Select first tab by default
        if self.buttons:
            self.buttons[0].setChecked(True)
            self.buttons[0]._update_style()

    def apply_theme(self, is_dark: bool):
        """Updates sidebar colors to match the global theme."""
        if is_dark:
            bg_color = "#111318"
            text_color = "#F3F4F6"
            hover_bg = "#2A2F3A"
            collapse_bg = "#1A1D24"
            collapse_hover = "#22262E"
        else:
            bg_color = "#FFFFFF"
            text_color = "#111827"
            hover_bg = "#F3F4F6"
            collapse_bg = "#F9FAFB"
            collapse_hover = "#E5E7EB"

        self.setStyleSheet(f"background-color: {bg_color};")
        self.app_label.setStyleSheet("color: #10B981; font-size: 22px; font-weight: bold;")

        self.collapse_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {collapse_bg}; border: none; border-radius: 4px; color: #10B981; }}
            QPushButton:hover {{ background-color: {collapse_hover}; }}
        """)

        for btn in self.buttons:
            btn.apply_theme_colors(text_color, hover_bg)

    def _create_collapse_icon(self, is_collapsed: bool) -> QIcon:
        """Create a collapse/expand icon using QPainter."""
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#10B981"), 2))

        if is_collapsed:
            # Right arrow (expand)
            painter.drawLine(8, 6, 16, 12)
            painter.drawLine(8, 18, 16, 12)
        else:
            # Left arrow (collapse)
            painter.drawLine(16, 6, 8, 12)
            painter.drawLine(16, 18, 8, 12)

        painter.end()
        return QIcon(pixmap)

    def _make_more_toggle(self, count: int) -> QToolButton:
        """A single expand/collapse row that hides the group below it."""
        toggle = QToolButton()
        toggle.setObjectName("MoreToggle")
        toggle.setCheckable(True)
        toggle.setChecked(False)
        toggle.setFixedHeight(32)
        toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle.setText(f"More ({count})  \u25be")
        toggle.setStyleSheet("""
            QToolButton {
                background: transparent;
                border: none;
                color: #9CA3AF;
                font-size: 11px;
                font-weight: bold;
                text-align: left;
                padding: 4px 16px;
            }
            QToolButton:hover {
                background: rgba(0,0,0,0.04);
                color: #6B7280;
            }
            QToolButton:checked {
                color: #10B981;
            }
        """)
        return toggle

    def _create_tab_icons(self) -> dict:
        """Create icons for each tab using Qt's built-in icons."""
        from PySide6.QtWidgets import QStyle
        icons = {}

        # Map tab names to Qt standard pixmaps
        icon_map = {
            "Overview": QStyle.StandardPixmap.SP_ComputerIcon,
            "Reconciliation": QStyle.StandardPixmap.SP_DialogApplyButton,
            "Transactions": QStyle.StandardPixmap.SP_ArrowForward,
            "Add/Edit": QStyle.StandardPixmap.SP_FileDialogNewFolder,
            "Budgets": QStyle.StandardPixmap.SP_DialogSaveButton,
            "Charts": QStyle.StandardPixmap.SP_FileDialogDetailedView,
            "Reports": QStyle.StandardPixmap.SP_FileDialogContentsView,
            "Accounts": QStyle.StandardPixmap.SP_DirIcon,
            "Balance Sheet": QStyle.StandardPixmap.SP_FileDialogInfoView,
            "Category Rules": QStyle.StandardPixmap.SP_ArrowDown,
            "Taxes": QStyle.StandardPixmap.SP_FileDialogListView,
            "Mobile Sync": QStyle.StandardPixmap.SP_BrowserReload,
            "Logs": QStyle.StandardPixmap.SP_FileDialogDetailedView,
            "Audit Log": QStyle.StandardPixmap.SP_DialogResetButton,
            "Settings": QStyle.StandardPixmap.SP_FileDialogDetailedView
        }

        app = QApplication.instance()
        style = app.style() if app else None

        for name, pixmap_type in icon_map.items():
            if style:
                icon = style.standardIcon(pixmap_type)
                icons[name] = icon

        return icons

    def _on_button_clicked(self, index: int):
        """Handle button click."""
        for i, btn in enumerate(self.buttons):
            if i == index:
                btn.setChecked(True)
            else:
                btn.setChecked(False)
            btn._update_style()
        self.tab_changed.emit(index)

    def toggle_collapse(self):
        """Toggle sidebar collapse state."""
        self.is_collapsed = not self.is_collapsed

        if self.is_collapsed:
            self.setFixedWidth(60)
            self.collapse_btn.setIcon(self._create_collapse_icon(True))
            self.app_label.setVisible(False)
            self.footer_label.setVisible(False)
            for btn in self.buttons:
                btn.set_collapsed(True)
        else:
            self.setFixedWidth(220)
            self.collapse_btn.setIcon(self._create_collapse_icon(False))
            self.app_label.setVisible(True)
            self.footer_label.setVisible(True)
            for btn in self.buttons:
                btn.set_collapsed(False)
        self._sync_headings()

    def apply_entries(self, entries):
        """Show these screens, in this order, and hide every other button.

        ``entries`` is an ordered list of (stack_index, label, group,
        heading). Button i always opens stack page i, exactly as before;
        only visibility, order and label change. A heading (or a thin
        divider when the heading is empty) is drawn wherever the group
        changes.
        """
        for widget in getattr(self, "_group_widgets", []):
            self.nav_layout.removeWidget(widget)
            widget.deleteLater()
        self._group_widgets = []
        self._heading_labels = []

        for btn in self.buttons:
            self.nav_layout.removeWidget(btn)
            btn.setVisible(False)

        position = 0
        last_group = None
        more_toggle = None
        more_members = []

        for stack_index, label, group, heading in entries:
            # Insert a separator whenever the group changes.
            if last_group is not None and group != last_group:
                if group == "more" and more_toggle is None:
                    # Count how many entries belong to the "more" group.
                    more_count = sum(
                        1 for _, _, g, _ in entries if g == "more"
                    )
                    toggle = self._make_more_toggle(more_count)
                    self.nav_layout.insertWidget(position, toggle)
                    self._group_widgets.append(toggle)
                    more_toggle = toggle
                    position += 1
                elif heading:
                    spacer = QLabel(heading.upper())
                    spacer.setStyleSheet(
                        "color: #9CA3AF; font-size: 10px; font-weight: bold; "
                        "padding: 10px 16px 2px 16px;")
                    spacer.setVisible(not self.is_collapsed)
                    self._heading_labels.append(spacer)
                    self.nav_layout.insertWidget(position, spacer)
                    self._group_widgets.append(spacer)
                    position += 1
                else:
                    spacer = QFrame()
                    spacer.setFrameShape(QFrame.Shape.HLine)
                    spacer.setStyleSheet("color: #E5E7EB; margin: 6px 12px;")
                    self.nav_layout.insertWidget(position, spacer)
                    self._group_widgets.append(spacer)
                    position += 1

            last_group = group
            btn = self.buttons[stack_index]
            btn.set_label(label)
            self.nav_layout.insertWidget(position, btn)
            btn.setVisible(True)
            if group == "more":
                btn.setVisible(False)      # hidden until the toggle is checked
                more_members.append(btn)
            position += 1

        if more_toggle is not None:
            def _toggle(checked, members=more_members, t=more_toggle):
                for b in members:
                    b.setVisible(checked)
                t.setText(
                    f"More ({len(members)})  "
                    f"{'\u25b4' if checked else '\u25be'}"
                )
            more_toggle.toggled.connect(_toggle)

    def _sync_headings(self):
        for label in getattr(self, "_heading_labels", []):
            label.setVisible(not self.is_collapsed)
        for widget in getattr(self, "_group_widgets", []):
            if isinstance(widget, QToolButton):
                widget.setVisible(not self.is_collapsed)

    def visible_stack_indexes(self):
        return [i for i, b in enumerate(self.buttons) if b.isVisibleTo(self)]

    def set_current_index(self, index: int):
        """Programmatically set the current tab."""
        if 0 <= index < len(self.buttons):
            self._on_button_clicked(index)

def _forget_live_dek(shell):
    """Clear the DEK from a shell's ledger and every cached consumer.

    Module-level so the lock path works on any object that carries the same
    attributes (the unit tests drive ``_lock_now`` with a stub shell), and so
    no consumer can quietly keep the key after the books are closed.
    """
    for ledger_owner in (getattr(shell, "gl", None),
                         getattr(shell, "_retired_gl", None)):
        if ledger_owner is None:
            continue
        try:
            ledger_owner.dek_hex = None
        except Exception:
            pass
    reader = getattr(getattr(shell, "tab_audit", None), "reader", None)
    if reader is not None:
        try:
            reader.dek_hex = None
        except Exception:
            pass
    runner = getattr(shell, "test_manager", None)
    if runner is not None:
        try:
            runner.dek_hex = None
        except Exception:
            pass
        # The audit checkers are parentless QObjects (outside the shell's Qt
        # tree), so the object walk never reaches them: clear each one
        # explicitly, including the child's plaintext key file.
        for attr in ("deep_checker", "weekly_checker", "supply_chain_auditor"):
            checker = getattr(runner, attr, None)
            if checker is None:
                continue
            try:
                checker.dek_hex = None
            except Exception:
                pass
            clear_key_file = getattr(checker, "_clear_passphrase_file", None)
            if callable(clear_key_file):
                try:
                    clear_key_file()
                except Exception:
                    pass


def _audit_is_running(shell):
    """True while the audit runner still has a child process working.

    Module-level for the same stub-shell reason as ``_forget_live_dek``.
    """
    runner = getattr(shell, "test_manager", None)
    probe = getattr(runner, "is_audit_running", None)
    if not callable(probe):
        return False
    try:
        return bool(probe())
    except Exception:
        logger.warning("Could not tell whether an integrity audit is running",
                       exc_info=True)
        return False


def _perform_unlock(shell, passphrase, used_recovery):
    """The unlock body: derive the DEK, reopen, rebind every consumer.

    A module-level function (rather than ``BudgetApp`` method) so the body
    itself never has to be a Qt slot: the slot wrapper above owns the failure
    policy, and the tests drive this exact body with a stub shell.
    """
    if used_recovery:
        dek_bytes = unlock_with_recovery(passphrase)
    else:
        dek_bytes = unlock_with_primary(passphrase)
    dek_hex = dek_bytes.hex()
    shell._stored_dek_hex = dek_hex
    retired_gl = shell.gl

    # Re-open the ledger
    from schema_migrations import MigrationError
    while True:
        try:
            shell.gl = GeneralLedger(shell.gl.db_path, dek_hex)
            break
        except MigrationError as error:
            answer = QMessageBox.critical(
                shell, "Upgrade Could Not Complete",
                f"{error}\n\nA pre-upgrade backup is in your backups folder. "
                "Retry once the lock clears, or close the app and restore that backup.",
                QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Close,
                QMessageBox.StandardButton.Retry)
            if answer != QMessageBox.StandardButton.Retry:
                raise

    shell._retired_gl = retired_gl
    try:
        # Refresh all tabs with new ledger reference
        shell._rebind_ledger_to_tabs(dek_hex)
    finally:
        shell._retired_gl = None

    shell._is_locked = False
    shell._set_ledger_locked(False)

    # The box is only offered when the user opted out of the strict lock.
    # A recovery passphrase is never cached: it is the break-glass credential
    # and main.py deliberately refuses to save it too.
    if (not used_recovery
            and getattr(shell._lock_screen, 'save_to_keyring', False)
            and keyring is not None):
        try:
            db_dir = os.path.dirname(shell.gl.db_path)
            keyring_key = f"ledger_db::{os.path.abspath(db_dir)}"
            keyring.set_password(KEYRING_SERVICE_NAME, keyring_key, passphrase)
        except Exception:
            pass

    shell._reset_auto_lock_timer()


class BudgetApp(QMainWindow):
    def __init__(self, db_path: str, dek_hex: str, target_width: Optional[int] = None, target_height: Optional[int] = None):
        super().__init__()
        self.setWindowTitle("CogniFinance")
        base_dir = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(base_dir, "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        from schema_migrations import MigrationError
        while True:
            try:
                self.gl = GeneralLedger(db_path, dek_hex)
                break
            except MigrationError as error:
                answer = QMessageBox.critical(
                    self, "Upgrade Could Not Complete",
                    f"{error}\n\nA pre-upgrade backup is in your backups folder. "
                    "Retry once the lock clears, or close the app and restore that backup.",
                    QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Close,
                    QMessageBox.StandardButton.Retry)
                if answer != QMessageBox.StandardButton.Retry:
                    raise
        # Simple Mode: presentation policy loaded before any tab is
        # built so the first render of every tab is in the right mode.
        self.is_simple_mode = simple_mode.load_simple_mode()
        self._tx_table_id_map = {}
        self.db_dir = os.path.dirname(self.gl.db_path)
        self._default_width = target_width
        self._default_height = target_height
        store_path = NOTIFICATIONS_PATH
        self.notifications = NotificationCenter(NotificationStore(store_path))
        self.notifications.clear_resolved()
        self.backup_manager = BackupManager(self.db_dir)
        self.import_manager = ImportManager(self.gl, self)
        self.import_manager.data_imported.connect(self._refresh_all_data)

        avail = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        w = target_width or 1200
        h = target_height or 750
        self.resize(min(w, int(avail.width() * 0.95)),
                    min(h, int(avail.height() * 0.95)))
        self.setMinimumSize(min(900, avail.width()), min(600, avail.height()))

        # Create central widget with horizontal layout
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Define tab names
        tab_names = [
            "Overview", "Reconciliation", "Transactions", "Add/Edit",
            "Budgets", "Recurring", "Investments", "Charts", "Reports", "Accounts", "Balance Sheet",
            "Category Rules", "Taxes", "Mobile Sync", "Logs", "Audit Log", "Settings",
            "Simple Home",   # appended last so every earlier index is unchanged
            "Simple Money",
            "Plans",
            "Simple Reports",
            "Simple Sync",
            "Simple Settings",
            "Simple Investments",
            "Simple Taxes",
            "Simple Review",   # appended last so every earlier index is unchanged
        ]
        self._tab_names = list(tab_names)

        # Create sidebar
        self.sidebar = CollapsibleSidebar(tab_names)
        self.sidebar.tab_changed.connect(self._on_tab_changed)
        root.addWidget(self.sidebar)

        # Create stacked widget for pages
        self.stacked_widget = ShrinkableStack()
        # self.stacked_widget.setStyleSheet("background-color: white;")
        # A one-line note above the pages, used in Simple Mode when a
        # full Pro screen is standing in for a simpler one.
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.mode_banner = QLabel("")
        self.mode_banner.setWordWrap(True)
        self.mode_banner.setStyleSheet(
            "color: #6B7280; font-size: 11px; padding: 6px 12px;")
        self.mode_banner.setVisible(False)
        content_layout.addWidget(self.mode_banner)
        content_layout.addWidget(self.stacked_widget)
        root.addWidget(content, 1)

        # Create all tabs
        self.tab_overview = QWidget()
        self.tab_reconcile = ReconcileTab(self.gl)
        self.tab_transactions = TransactionsTab(self.gl)
        self.tab_transactions2 = AddEditTab(self.gl)
        self.tab_budgets = BudgetsTab(self.gl)
        self.tab_recurring = RecurringTab(self.gl)
        self.tab_investments = InvestmentsAndCryptoTab(self.gl)
        self.tab_charts = ChartsTab(self.gl)
        self.tab_reports = ReportsTab(self.gl)
        self.tab_accounts = QWidget()
        self.tab_balance = QWidget()
        self.tab_rules = CategoryRulesTab(self.gl)
        self.tab_taxes = TaxTab(self.gl)
        self.tab_sync = SyncTab(self.gl)
        self.tab_log = LogTab()
        self.tab_audit = AuditTab(db_path=self.gl.db_path, dek_hex=self.gl.dek_hex,
                                  ledger=self.gl)
        self.tab_settings = SettingsTab(gl=self.gl)
        # The three screens BudgetApp renders itself read their figures from
        # here, not from self.gl, so the tour swap can point them at the
        # practice ledger like every other tab. refresh is the entry the swap
        # and the unlock path call.
        self.tab_overview.ledger = self.gl
        self.tab_accounts.ledger = self.gl
        self.tab_balance.ledger = self.gl
        self.tab_overview.refresh = self.refresh_overview
        self.tab_accounts.refresh = self.refresh_accounts_table
        self.tab_balance.refresh = self.refresh_balance_sheet
        self.tab_simple_home = SimpleHomeTab(self.gl)
        # Money brings in files through the same ImportManager Pro uses. The
        # lambdas look it up when clicked, and pass what Pro passes when its
        # bank picker is left on "Auto Detect".
        self.tab_simple_money = SimpleMoneyTab(self.gl, import_actions={
            "Bank file (OFX / QFX)": lambda: self.import_manager.start_ofx_import(),
            "Statement (PDF)": lambda: self.import_manager.start_pdf_import(None, "auto"),
            "Ledger CSV": lambda: self.import_manager.import_ledger_csv(),
        })
        self.tab_simple_plans = SimplePlansTab(self.gl)
        self.tab_simple_reports = SimpleReportsTab(self.gl)
        self.tab_simple_sync = SimpleSyncTab(self.gl)
        self.tab_simple_settings = SimpleSettingsTab(self.gl, gl=self.gl)
        self.tab_simple_investments = SimpleInvestmentsTab(self.gl)
        self.tab_simple_taxes = SimpleTaxTab(self.gl)
        self.tab_simple_review = SimpleReviewTab(self.gl)

        self.tab_settings.theme_changed.connect(self._apply_theme)  # Connect settings signals
        self.tab_simple_settings.theme_changed.connect(self._apply_theme)
        self.tab_settings.theme_preview.connect(self._on_theme_preview)
        self.tab_simple_settings.theme_preview.connect(self._on_theme_preview)
        self.tab_simple_settings.simple_mode_changed.connect(self._apply_simple_mode)
        self.tab_simple_settings.base_currency_changed.connect(self._on_base_currency_changed)
        self.tab_simple_sync.data_synced.connect(self._refresh_all_data)
        self.tab_simple_sync.data_modified.connect(self._refresh_all_data)
        self.tab_simple_settings.data_modified.connect(self._refresh_all_data)
        self.tab_simple_settings.tour_requested.connect(self._on_tour_requested)
        self.tab_settings.tutorials_requested.connect(self.open_pro_tutorials)
        self.tab_settings.onboarding_test_requested.connect(self.open_onboarding_test)
        self.tab_simple_settings.onboarding_test_requested.connect(self.open_onboarding_test)
        self._load_saved_theme() # Load saved theme on startup
        self._setup_system_theme_listener()  # Listen for system theme changes

        # Add all tabs to stacked widget
        self.stacked_widget.addWidget(self.tab_overview)
        self.stacked_widget.addWidget(self.tab_reconcile)
        self.stacked_widget.addWidget(self.tab_transactions)
        self.stacked_widget.addWidget(self.tab_transactions2)
        self.stacked_widget.addWidget(self.tab_budgets)
        self.stacked_widget.addWidget(self.tab_recurring)
        self.stacked_widget.addWidget(self.tab_investments)
        self.stacked_widget.addWidget(self.tab_charts)
        self.stacked_widget.addWidget(self.tab_reports)
        self.stacked_widget.addWidget(self.tab_accounts)
        self.stacked_widget.addWidget(self.tab_balance)
        self.stacked_widget.addWidget(self.tab_rules)
        self.stacked_widget.addWidget(self.tab_taxes)
        self.stacked_widget.addWidget(self.tab_sync)
        self.stacked_widget.addWidget(self.tab_log)
        self.stacked_widget.addWidget(self.tab_audit)
        self.stacked_widget.addWidget(self.tab_settings)
        self.stacked_widget.addWidget(self.tab_simple_home)   # index 17: after every Pro screen
        self.stacked_widget.addWidget(self.tab_simple_money)  # index 18
        self.stacked_widget.addWidget(self.tab_simple_plans)  # index 19
        self.stacked_widget.addWidget(self.tab_simple_reports)  # index 20
        self.stacked_widget.addWidget(self.tab_simple_sync)  # index 21
        self.stacked_widget.addWidget(self.tab_simple_settings)  # index 22
        self.stacked_widget.addWidget(self.tab_simple_investments)  # index 23
        self.stacked_widget.addWidget(self.tab_simple_taxes)  # index 24
        self.stacked_widget.addWidget(self.tab_simple_review)  # index 25

        # Initialize individual tabs
        self._init_overview()
        self._init_accounts()
        self._init_balance_sheet()

        logging.getLogger().addHandler(self.tab_log.log_handler)

        # Setup test manager
        base_dir = os.path.dirname(os.path.abspath(__file__))
        test_dir = os.path.join(base_dir, "test")
        req_path = os.path.join(base_dir, "requirements.txt")

        self.test_manager = TestRunnerManager(self.db_dir, test_dir, req_path, self.gl.dek_hex, self)
        self.test_manager.log_output.connect(self._log_audit_message)
        self.test_manager.audit_completed.connect(self._on_audit_completed)
        self.test_manager.supply_chain_warning.connect(self._handle_supply_chain_warning)

        QTimer.singleShot(5000, self._start_audit_sequence)

        # Setup backup timer
        self.backup_timer = QTimer(self)
        self.backup_timer.timeout.connect(lambda: self._create_safety_backup("periodic"))
        self.backup_timer.start(4 * 60 * 60 * 1000)

        # Connect signals
        self.tab_transactions2.history_requested.connect(self.tab_audit.show_history_for_tx_id)
        self.tab_transactions2.data_modified.connect(self._refresh_all_data)
        self.tab_simple_home.data_modified.connect(self._refresh_all_data)
        self.tab_simple_money.data_modified.connect(self._refresh_all_data)
        self.tab_simple_plans.data_modified.connect(self._refresh_all_data)
        self.tab_simple_investments.data_modified.connect(self._refresh_all_data)
        self.tab_simple_taxes.data_modified.connect(self._refresh_all_data)
        self.tab_simple_review.data_modified.connect(self._refresh_all_data)
        self.tab_simple_home.navigate_requested.connect(self._navigate_to_target)
        self.tab_simple_money.review_requested.connect(self._navigate_to_target)
        self.tab_sync.data_synced.connect(self._refresh_all_data)
        self.tab_budgets.data_modified.connect(self.refresh_overview)
        self.tab_investments.data_modified.connect(self._refresh_all_data)
        self.tab_settings.simple_mode_changed.connect(self._apply_simple_mode)
        self.tab_settings.base_currency_changed.connect(self._on_base_currency_changed)
        self.tab_settings.settings_changed.connect(self._on_settings_changed)
        self.tab_simple_settings.settings_changed.connect(self._on_settings_changed)
        self.tab_simple_settings.show_reconcile_changed.connect(self._on_simple_show_reconcile)
        if hasattr(self.tab_settings, 'show_reconcile_check'):
            self.tab_settings.show_reconcile_check.toggled.connect(self._apply_sidebar_for_mode)
            saved_show = ui_config.load_section("settings").get("show_reconcile")
            if saved_show is not None:
                self.tab_settings.show_reconcile_check.setChecked(bool(saved_show))

        # Push the mode into every participating tab.
        self._audit_simple_mode_registration()
        self._apply_simple_mode(self.is_simple_mode, persist=False)

        # Auto-lock setup
        self._load_auto_lock_settings()

    # ------------------------------------------------------------------
    # Simple Mode (app-wide presentation policy)
    # ------------------------------------------------------------------

    def _mode_aware_tabs(self):
        return [
            self.tab_overview, self.tab_reconcile, self.tab_transactions,
            self.tab_transactions2, self.tab_budgets, self.tab_recurring,
            self.tab_investments, self.tab_charts, self.tab_reports,
            self.tab_accounts, self.tab_balance, self.tab_rules,
            self.tab_taxes, self.tab_sync, self.tab_log, self.tab_audit,
            self.tab_settings,
            self.tab_simple_home, self.tab_simple_money, self.tab_simple_plans,
            self.tab_simple_reports, self.tab_simple_sync, self.tab_simple_settings,
            self.tab_simple_investments,
            self.tab_simple_taxes,
            self.tab_simple_review,
        ]

    def _audit_simple_mode_registration(self):
        for name in shell_config.PRO_TABS:    # Simple-only screens have no Pro behaviour to declare
            if name not in simple_mode.TAB_MODE_REGISTRY:
                logger.error(
                    f"Simple Mode: tab '{name}' is not registered in "
                    "simple_mode.TAB_MODE_REGISTRY. It will ignore Simple Mode."
                )

    def _apply_simple_mode(self, simple: bool, persist: bool = True):
        self.is_simple_mode = bool(simple)
        if persist:
            try:
                simple_mode.save_simple_mode(self.is_simple_mode)
            except Exception as e:
                logger.warning(f"Could not persist simple mode: {e}")
        for tab in self._mode_aware_tabs():
            setter = getattr(tab, "set_simple_mode", None)
            if callable(setter):
                setter(self.is_simple_mode)
        self._apply_sidebar_for_mode()
        # Explicitly land on the mode's home screen when the mode is set.
        home = shell_config.HOME_TARGET["simple" if self.is_simple_mode else "pro"]
        index_of = {name: i for i, name in enumerate(self._tab_names)}
        self.sidebar.set_current_index(index_of[home])
        self._refresh_current_tab(self.stacked_widget.currentIndex())

    def _on_simple_show_reconcile(self, checked: bool) -> None:
        check = getattr(self.tab_settings, "show_reconcile_check", None)
        if check is not None and check.isChecked() != bool(checked):
            check.setChecked(bool(checked))
        self._apply_sidebar_for_mode()

    def _show_advanced_screens(self) -> bool:
        """Whether Simple Mode should list the advanced screens.

        Reads the Settings checkbox. Until that checkbox is renamed
        ("Show advanced screens"), the existing Show Reconciliation
        checkbox plays the same role.
        """
        check = (getattr(self.tab_settings, 'show_advanced_check', None)
                 or getattr(self.tab_settings, 'show_reconcile_check', None))
        return bool(check is not None and check.isChecked())

    def _apply_sidebar_for_mode(self, *_ignored):
        """Point the sidebar at the right screens for the current mode.

        Every screen already exists in the stacked widget; this only
        decides which sidebar entries show, in what order, with what
        label. Pro shows all 17 as before. Nothing is created or
        destroyed, so no signal needs rewiring.
        """
        simple = self.is_simple_mode
        entries = shell_config.sidebar_entries(simple, self._show_advanced_screens())
        index_of = {name: i for i, name in enumerate(self._tab_names)}

        payload = []
        for entry in entries:
            idx = index_of.get(entry.target)
            if idx is None:
                logger.error(f"Sidebar entry '{entry.label}' targets unknown screen "
                             f"'{entry.target}'; skipped.")
                continue
            heading = shell_config.GROUP_HEADINGS.get(entry.group, "") if simple else ""
            payload.append((idx, entry.label, entry.group, heading))
        self.sidebar.apply_entries(payload)
        if hasattr(self, 'tab_simple_home'):
            # Only offer a "See all" link whose screen is in this sidebar.
            self.tab_simple_home.set_navigable_targets({e.target for e in entries})

        shown = {item[0] for item in payload}
        current = self.stacked_widget.currentIndex()
        if current not in shown:
            home = shell_config.HOME_TARGET["simple" if simple else "pro"]
            self.sidebar.set_current_index(index_of[home])
        self._update_mode_banner()

    def _navigate_to_target(self, target: str):
        """Open a screen by name (used by Home's "See all" links)."""
        try:
            index = self._tab_names.index(target)
        except ValueError:
            logger.error(f"Cannot navigate: unknown screen '{target}'")
            return
        self.sidebar.set_current_index(index)

    # ---------------------------------------------------------------- tours
    def navigate_for_tour(self, screen: str):
        """Open a screen for the onboarding tour."""
        self._navigate_to_target(screen)

    def _on_tour_requested(self, tour_id: str):
        self.start_tour(tour_id, restore_mode=True)

    def open_onboarding_test(self):
        """Temporary Settings hook: replay the first-run onboarding screen.

        The normal first-run path is unchanged; this only lets the screen be
        exercised from Settings after it was already offered. A running tour
        owns the UI, so the hook does nothing then.
        """
        if getattr(self, "_tour_parts", None) is not None:
            return
        from PySide6.QtWidgets import QMessageBox

        try:
            from welcome import offer_onboarding

            offer_onboarding(self, force=True)
        except Exception as error:
            logger.warning(f"Onboarding test could not run: {error}")
            QMessageBox.warning(
                self, "Onboarding test failed",
                f"The onboarding test could not run:\n{error}")

    def _tour_screens(self):
        return {
            "home": self.tab_simple_home,
            "money": self.tab_simple_money,
            "plans": self.tab_simple_plans,
            "reports": self.tab_simple_reports,
            "investments": self.tab_simple_investments,
            "taxes": self.tab_simple_taxes,
            "sync": self.tab_simple_sync,
        }

    def start_tour(self, tour_id: str = "core", step_id=None, restore_mode: bool = False):
        """Run the onboarding tour against a throwaway practice ledger.

        The real books are never written: the seven Simple screens are
        pointed at the practice ledger for the duration and restored
        afterwards. If the practice ledger cannot be created, the tour
        refuses to start rather than falling back to real data.
        """
        from PySide6.QtWidgets import QMessageBox
        import tour_engine
        import tour_overlay
        import tour_practice
        import tour_runner
        import tour_steps

        if getattr(self, "_tour_parts", None) is not None:
            return

        was_simple = self.is_simple_mode
        if not was_simple:
            self._apply_simple_mode(True, persist=True)

        tour_practice.sweep_stale_sessions()
        session = tour_practice.PracticeSession()
        try:
            session.start()
            session.swap_in(self._tour_screens())
        except Exception as error:
            session.close()
            if not was_simple:
                self._apply_simple_mode(False, persist=True)
            QMessageBox.warning(
                self, "Tour unavailable",
                "The practice tour could not start, so your books were left "
                f"exactly as they were.\n\n{error}")
            return

        overlay = tour_overlay.TourOverlay(self)
        runner = tour_runner.TourRunner(
            self, overlay, tour_engine.UiConfigProgress(), tour_steps.TOURS)
        runner.finished.connect(self._on_tour_done)
        runner.exited.connect(self._on_tour_done)
        runner.full_tour_requested.connect(self._on_full_tour_requested)
        self._tour_parts = {
            "session": session,
            "overlay": overlay,
            "runner": runner,
            "restore_mode": bool(restore_mode and not was_simple),
        }
        runner.start(tour_id, step_id)
        self.sidebar.setEnabled(False)

    def _on_full_tour_requested(self):
        parts = getattr(self, "_tour_parts", None)
        if parts is not None:
            parts["runner"].start_full()

    def _on_tour_done(self, _tour_id):
        parts = getattr(self, "_tour_parts", None)
        if parts is None:
            return
        self._tour_parts = None
        self.sidebar.setEnabled(True)
        try:
            parts["overlay"].hide_overlay()
        finally:
            parts["session"].close()
        if parts.get("restore_mode"):
            self._apply_simple_mode(False, persist=True)
        else:
            refresh = getattr(self, "_refresh_all_data", None)
            if callable(refresh):
                refresh()

    # ------------------------------------------------------ Pro tutorials
    def _pro_tour_screens(self):
        return {
            "overview": self.tab_overview,
            "reconciliation": self.tab_reconcile,
            "transactions": self.tab_transactions,
            "add_edit": self.tab_transactions2,
            "budgets": self.tab_budgets,
            "recurring": self.tab_recurring,
            "pro_investments": self.tab_investments,
            "charts": self.tab_charts,
            "pro_reports": self.tab_reports,
            "accounts": self.tab_accounts,
            "balance_sheet": self.tab_balance,
            "category_rules": self.tab_rules,
            "pro_taxes": self.tab_taxes,
            "mobile_sync": self.tab_sync,
        }

    def open_pro_tutorials(self):
        """Open the Pro tutorials checklist over one practice-ledger sitting.

        The whole sitting runs on one session: the fourteen screens are swapped
        once, restored once. The checklist is the stop-and-resume surface; a
        tour starts at its first step, never from a resume point, because the
        practice ledger is freshly seeded each sitting.
        """
        from PySide6.QtWidgets import QMessageBox
        import tour_engine
        import tour_overlay
        import tour_practice
        import tour_runner
        import tour_pro
        import tour_checklist

        if self.is_simple_mode:
            QMessageBox.information(
                self, "Pro tutorials",
                "Switch to Pro Mode to take the Pro tutorials.")
            return
        if getattr(self, "_tour_parts", None) is not None:
            return

        tour_practice.sweep_stale_sessions()
        session = tour_practice.PracticeSession()
        try:
            session.start()
            session.swap_in(self._pro_tour_screens())
        except Exception as error:
            session.close()
            QMessageBox.warning(
                self, "Tutorials unavailable",
                "The tutorials could not start, so your books were left "
                f"exactly as they were.\n\n{error}")
            return

        overlay = tour_overlay.TourOverlay(self)
        runner = tour_runner.TourRunner(
            self, overlay, tour_engine.UiConfigProgress(), tour_pro.PRO_TOURS)
        runner.finished.connect(self._on_pro_tour_done)
        runner.exited.connect(self._on_pro_tour_done)
        self._tour_parts = {
            "session": session,
            "overlay": overlay,
            "runner": runner,
            "pro": True,
        }
        self.sidebar.setEnabled(False)
        self._checklist = tour_checklist.ProTutorialChecklist(self, tour_pro.PRO_ORDER)
        self._checklist.tour_chosen.connect(self._on_pro_tour_chosen)
        self._checklist.finished.connect(self._close_pro_checklist)
        self._checklist.show()

    def _on_pro_tour_chosen(self, tour_id: str):
        import tour_pro

        parts = getattr(self, "_tour_parts", None)
        if parts is None or not parts.get("pro"):
            return
        tour = tour_pro.PRO_TOURS.get(tour_id)
        if tour is None:
            return
        self._checklist.hide()
        parts["runner"].start(tour_id, tour.steps[0].id)

    def _on_pro_tour_done(self, tour_id: str):
        import tour_engine as E

        parts = getattr(self, "_tour_parts", None)
        if parts is None:
            return
        parts["overlay"].hide_overlay()
        progress = E.UiConfigProgress()
        data = progress.load()
        if not data.get(f"{tour_id}_completed"):
            data[f"{tour_id}_visited"] = True
            progress.save(data)
        if getattr(self, "_checklist", None) is not None:
            self._checklist.refresh_progress()
            QTimer.singleShot(0, self._checklist.show)

    def _close_pro_checklist(self, *_args):
        parts = getattr(self, "_tour_parts", None)
        if parts is None or not parts.get("pro"):
            return
        self._tour_parts = None
        self._checklist = None
        self.sidebar.setEnabled(True)
        try:
            parts["overlay"].hide_overlay()
        finally:
            parts["session"].close()

    def _update_mode_banner(self):
        """Show the placeholder note when a full Pro screen stands in for a
        simpler one, and nothing otherwise."""
        entry = None
        if self.is_simple_mode:
            current = self.stacked_widget.currentIndex()
            if 0 <= current < len(self._tab_names):
                entry = shell_config.entry_for_target(
                    True, self._show_advanced_screens(), self._tab_names[current])
        if entry is not None and entry.placeholder and entry.note:
            self.mode_banner.setText(entry.note)
            self.mode_banner.setVisible(True)
        else:
            self.mode_banner.setVisible(False)

    def _on_tab_changed(self, index: int):
        """Handle tab change from sidebar."""
        previous = self.stacked_widget.currentWidget()
        self.stacked_widget.setCurrentIndex(index)
        current = self.stacked_widget.currentWidget()
        settings_pages = tuple(
            page for page in (getattr(self, "tab_settings", None),
                              getattr(self, "tab_simple_settings", None))
            if page is not None
        )
        # Leaving the Settings page without saving discards the preview.
        if previous in settings_pages and current not in settings_pages:
            self._revert_theme_preview()
        widget = self.stacked_widget.widget(index)
        if widget is not None and widget.layout() is not None:
            widget.layout().activate()
        self._update_mode_banner()

        # Refresh the current tab if needed
        self._refresh_current_tab(index)

    def _detect_system_theme(self) -> str:
        """Detect the current system theme (light/dark).
        Returns 'light' or 'dark'. Falls back to 'light' if detection unavailable."""
        app = QApplication.instance()
        if not app:
            return "light"

        # Qt 6.5+ method using QStyleHints
        if hasattr(app, 'styleHints'):
            style_hints = app.styleHints()
            if hasattr(style_hints, 'colorScheme'):
                try:
                    from PySide6.QtCore import Qt
                    scheme = style_hints.colorScheme()
                    if scheme == Qt.ColorScheme.Dark:
                        return "dark"
                    elif scheme == Qt.ColorScheme.Light:
                        return "light"
                except Exception:
                    pass

        # Fallback: check palette background color
        try:
            from PySide6.QtGui import QPalette
            palette = app.palette()
            window_color = palette.color(QPalette.ColorRole.Window)
            if window_color.lightness() < 128:
                return "dark"
        except Exception:
            pass

        return "light"

    def _setup_system_theme_listener(self):
        """Connect to system theme change signal (Qt 6.5+)."""
        app = QApplication.instance()
        if not app or not hasattr(app, 'styleHints'):
            return

        style_hints = app.styleHints()
        if hasattr(style_hints, 'colorSchemeChanged'):
            style_hints.colorSchemeChanged.connect(self._on_system_theme_changed)

    def _on_system_theme_changed(self, scheme):
        """Handle system theme change — only applies if user selected System Default."""
        from PySide6.QtCore import Qt

        # Only auto-switch if current setting is "system"
        current_combo_text = self.tab_settings.theme_combo.currentText()
        if "System" not in current_combo_text:
            return

        if scheme == Qt.ColorScheme.Dark:
            self._apply_theme("system", persist=False)
        elif scheme == Qt.ColorScheme.Light:
            self._apply_theme("system", persist=False)
        # If Unknown, keep current theme

    def _apply_theme(self, mode: str, *, persist: bool = True):
        """Applies the selected theme to the entire application.

        persist=False is the preview path: it changes what is on screen
        without writing the preference, so leaving Settings can revert it.
        """
        requested = mode
        app = QApplication.instance()

        # Resolve "system" to actual theme
        if mode == "system":
            mode = self._detect_system_theme()

        if mode == "dark":
            self.is_dark_mode = True
            app.setStyleSheet(DARK_MODE_QSS)
        else:
            self.is_dark_mode = False
            app.setStyleSheet(LIGHT_MODE_QSS)

        # Notify the sidebar to update its custom colors
        if hasattr(self, 'sidebar'):
            self.sidebar.apply_theme(self.is_dark_mode)

        # An open tour bubble follows the same theme.
        parts = getattr(self, "_tour_parts", None)
        if parts is not None:
            try:
                parts["overlay"].set_dark(self.is_dark_mode)
            except Exception:
                logger.warning("Tour overlay could not follow the theme", exc_info=True)

        # Notify HTML-rendering tabs to update their inline colors
        if hasattr(self, 'tab_taxes'):
            self.tab_taxes.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_reconcile'):
            self.tab_reconcile.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'overview_text'):
            self.refresh_overview()
        if hasattr(self, 'balance_text'):
            self.refresh_balance_sheet()
        if hasattr(self, 'tab_charts'):
            self.tab_charts.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_home'):
            self.tab_simple_home.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_money'):
            self.tab_simple_money.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_plans'):
            self.tab_simple_plans.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_reports'):
            self.tab_simple_reports.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_sync'):
            self.tab_simple_sync.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_settings'):
            self.tab_simple_settings.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_investments'):
            self.tab_simple_investments.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_taxes'):
            self.tab_simple_taxes.set_dark_mode(self.is_dark_mode)
        if hasattr(self, 'tab_simple_review'):
            self.tab_simple_review.set_dark_mode(self.is_dark_mode)

        # Notify the notification bell so the popup panel matches the theme
        if hasattr(self, 'notification_bell'):
            self.notification_bell.set_dark_mode(self.is_dark_mode)
            if self.notification_bell._panel is not None:
                self.notification_bell._panel.set_dark_mode(self.is_dark_mode)

        # Notify Settings tab combo boxes to update their popup palettes
        if hasattr(self, 'tab_settings'):
            for combo_attr in ('theme_combo', 'date_format_combo', 'currency_combo',
                               'lock_timeout_combo', 'default_import_account'):
                combo = getattr(self.tab_settings, combo_attr, None)
                if combo and hasattr(combo, 'set_dark_theme'):
                    combo.set_dark_theme(self.is_dark_mode)

        self._theme_shown = requested
        if persist:
            self._theme_committed = requested
            self._save_theme_preference(requested)

    def _on_theme_preview(self, mode: str):
        """Show a theme the user is browsing without committing it."""
        self._apply_theme(mode, persist=False)

    def _revert_theme_preview(self) -> bool:
        """Undo an uncommitted preview. Returns True if the UI changed."""
        shown = getattr(self, "_theme_shown", None)
        committed = getattr(self, "_theme_committed", None)
        if shown == committed:
            return False
        self._apply_theme(committed, persist=False)
        self._sync_theme_combos(committed)
        return True

    def _sync_theme_combos(self, mode: str):
        """Point both Theme combos at mode without emitting previews."""
        label = {"dark": "Dark Mode", "system": "System Default"}.get(mode, "Light Mode")
        for attr in ("tab_settings", "tab_simple_settings"):
            combo = getattr(getattr(self, attr, None), "theme_combo", None)
            if combo is None:
                continue
            combo.blockSignals(True)
            combo.setCurrentText(label)
            combo.blockSignals(False)

    def _save_theme_preference(self, mode: str):
        """Saves the theme preference through the atomic UI-config writer."""
        try:
            ui_config.update_ui_config({"theme": mode})
        except Exception as e:
            logging.warning(f"Failed to save UI config: {e}")

    def _load_saved_theme(self):
        """Loads the theme preference on startup (including a legacy copy)."""
        mode = ui_config.load_ui_config().get("theme", "light")

        self._sync_theme_combos(mode)
        self._theme_committed = mode
        self._apply_theme(mode, persist=False)

    # ------------------------------------------------------------------
    # Auto-Lock Implementation
    # ------------------------------------------------------------------

    def _load_auto_lock_settings(self):
        """Load and apply auto-lock settings on startup or when settings change."""
        settings = ui_config.load_section("settings")
        auto_lock_enabled = settings.get("auto_lock", True)

        # Clean up any existing timer
        if hasattr(self, '_auto_lock_timer'):
            self._auto_lock_timer.stop()

        if auto_lock_enabled:
            # Create timer if not exists
            if not hasattr(self, '_auto_lock_timer'):
                self._auto_lock_timer = QTimer(self)
                self._auto_lock_timer.setSingleShot(True)
                self._auto_lock_timer.timeout.connect(self._trigger_auto_lock)

            # Activity is watched application-wide. The window-level filter
            # this replaces never saw input inside child widgets, and a
            # second eventFilter definition shadowed its activity branch
            # anyway, so the idle timer had never really been reset.
            if not hasattr(self, '_activity_monitor'):
                self._activity_monitor = activity_monitor.ActivityMonitor(
                    self._reset_auto_lock_timer, self)
            self._activity_monitor.install()

            # Keep the notification bell pinned; that filter is on the window.
            if not hasattr(self, '_window_filter_installed'):
                self.installEventFilter(self)
                self._window_filter_installed = True

            if not getattr(self, '_is_locked', False):
                self._is_locked = False
                self._stored_dek_hex = (
                    self.gl.dek_hex if hasattr(self.gl, 'dek_hex') else None)
                self._reset_auto_lock_timer()
        else:
            # Auto-lock disabled - stop watching for activity
            if hasattr(self, '_activity_monitor'):
                self._activity_monitor.uninstall()
            if hasattr(self, '_window_filter_installed'):
                self.removeEventFilter(self)
                self._window_filter_installed = False

    def _reset_auto_lock_timer(self):
        """Reset the inactivity timer. Called on user activity."""
        if getattr(self, '_is_locked', False):
            return

        settings = ui_config.load_section("settings")
        if not settings.get("auto_lock", True):
            return  # Auto-lock disabled

        timeout_text = settings.get("lock_timeout", "10 minutes")
        try:
            timeout_minutes = int(str(timeout_text).split()[0])
        except (ValueError, IndexError):
            timeout_minutes = 10
        timeout_ms = max(1, timeout_minutes) * 60 * 1000

        if hasattr(self, '_auto_lock_timer'):
            self._auto_lock_timer.start(timeout_ms)

    def changeEvent(self, event):
        """Handle window state changes (minimize, focus loss)."""
        super().changeEvent(event)

        if event.type() == QEvent.Type.WindowStateChange:
            if self.windowState() & Qt.WindowState.WindowMinimized:
                # Lock when minimized if auto-lock enabled, but defer unlock dialog
                # until the app regains focus (better UX when switching apps)
                settings = ui_config.load_section("settings")
                if settings.get("auto_lock", True) and not getattr(self, '_is_locked', False):
                    self._lock_for_minimize()

        elif event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow() and getattr(self, '_is_locked', False):
                # Being active while locked always shows the lock screen; the
                # old code relied on a single event to do it, and could miss.
                self._show_lock_screen()
            elif not self.isActiveWindow() and not getattr(self, '_is_locked', False):
                # Window lost focus - reset timer (will lock after timeout)
                self._reset_auto_lock_timer()

    def resizeEvent(self, event):
        """Keep the lock screen covering the whole window after a resize."""
        super().resizeEvent(event)
        screen = getattr(self, '_lock_screen', None)
        if screen is not None and screen.isVisible():
            screen.setGeometry(self.rect())

    def _trigger_auto_lock(self):
        """Lock the application due to inactivity."""
        self._lock_now()

    def _lock_for_minimize(self):
        """Lock the application because it was minimized."""
        self._lock_now()

    def _lock_now(self):
        """Close the books, cover the window, and demand the passphrase.

        One path for both the idle timeout and minimize, so the two can never
        drift apart again.
        """
        if getattr(self, '_is_locked', False):
            return
        if getattr(self, "_tour_parts", None) is not None:
            # A practice sitting is live; locking would close the real ledger
            # under the swapped screens.
            self._reset_auto_lock_timer()
            return

        # A live sync server still owns the open ledger. Closing the books now
        # would leave it posting into the retired instance, so defer the lock
        # (the same policy the scheduled integrity audit uses) until the
        # server has stopped; the idle timer will try again.
        active_sync = getattr(self, "_active_sync_server", None)
        if callable(active_sync) and active_sync() is not None:
            self._reset_auto_lock_timer()
            self.statusBar().showMessage(
                "Auto-lock deferred: Mobile sync currently active.", 4000)
            return

        # A running integrity audit owns a child process holding the DEK in a
        # 0600 key file (and the shell owns a copy of it). Closing the books
        # under it would keep the key live after the lock, so defer like the
        # sync guard does; the idle timer tries again.
        if _audit_is_running(self):
            self._reset_auto_lock_timer()
            self.statusBar().showMessage(
                "Auto-lock deferred: integrity audit currently running.", 4000)
            return

        self._is_locked = True

        if hasattr(self, '_auto_lock_timer'):
            self._auto_lock_timer.stop()

        # Land on the mode's home screen before anything is closed, so the
        # screen behind the lock screen is never the one left open.
        self._land_on_home()

        # Clear sensitive in-memory data
        self._clear_sensitive_data()

        # Record that the app stopped locked: a relaunch must not open the
        # books from the OS keyring while this marker is set.
        self._set_ledger_locked(True)

        # Remember the instance the screens are still pointed at, so the unlock
        # can move every reference onto the reopened ledger instance.
        self._retired_gl = self.gl

        # Close the ledger connection securely
        try:
            self.gl.checkpoint()
            self.gl.close()
        except Exception:
            pass

        # Closing the books is not enough: the key it was opened with must not
        # survive in process memory. Drop the shell's copy and every stale copy
        # a consumer retained (the retired ledger, the audit reader, the test
        # runner). The unlock re-derives the key from the fresh passphrase.
        self._stored_dek_hex = None
        _forget_live_dek(self)

        self._show_lock_screen()

    def _clear_sensitive_data(self):
        """Clear any sensitive data from memory before locking."""
        # Clear notification bell panel if open
        if hasattr(self, 'notification_bell') and getattr(self.notification_bell, '_panel', None):
            self.notification_bell._panel.close()

        # Clear any open modal dialogs
        for widget in QApplication.topLevelWidgets():
            if widget != self and widget.isModal():
                widget.close()

    def _land_on_home(self):
        """Select the mode's home screen (Overview in Pro, Home in Simple)."""
        home = shell_config.HOME_TARGET["simple" if self.is_simple_mode else "pro"]
        self._navigate_to_target(home)

    def _set_ledger_locked(self, locked: bool):
        """Record the locked state; a failed write must never unblock a lock."""
        try:
            ui_config.set_ledger_locked(bool(locked))
        except Exception as error:
            logger.warning(f"Could not record the locked state: {error}")

    def _show_lock_screen(self):
        """Cover the window with the lock screen and demand the passphrase."""
        settings = ui_config.load_section("settings")
        allow_keyring = not ui_config.auto_lock_requires_passphrase(settings)
        screen = getattr(self, '_lock_screen', None)
        if screen is None:
            screen = lock_screen.LockScreen(
                self, allow_save_to_keyring=allow_keyring)
            screen.unlocked.connect(self._on_lock_screen_unlocked)
            screen.quit_requested.connect(self._on_lock_screen_quit)
            self._lock_screen = screen
        else:
            screen.set_allow_save_to_keyring(allow_keyring)
        screen.cover()

    def _on_lock_screen_quit(self):
        QApplication.instance().quit()

    def _on_lock_screen_unlocked(self, passphrase, used_recovery):
        """Qt slot: reopen the books after the lock screen accepted a passphrase.

        Any failure here is re-covered rather than allowed to unwind: an
        exception escaping a PySide6 slot is routed to qFatal and aborts the
        process, which would leave the locked marker persisted and no way back.
        """
        try:
            _perform_unlock(self, passphrase, used_recovery)
        except Exception as error:
            logger.exception(
                "Unlock failed; the books remain closed: %s", error)
            self._is_locked = True
            self._set_ledger_locked(True)
            try:
                self._show_lock_screen()
            except Exception:
                logger.exception("Could not re-cover the lock screen")
            label = getattr(getattr(self, "_lock_screen", None),
                            "status_label", None)
            if label is not None:
                try:
                    label.setText(
                        f"Unlock failed: {error}. The books are still closed.")
                except Exception:
                    pass

    def _live_sync_servers(self):
        """Every mobile-sync server under the shell, found through the tree.

        Both presentations own a SyncTab, and Simple Mode's SyncTab is embedded
        inside SimpleSyncTab. Walking the object tree means a future surface is
        covered without another hand-maintained list.
        """
        servers = []
        seen = set()
        for obj in iter_objects(self):
            server = getattr(obj, "sync_server", None)
            if server is None or id(server) in seen:
                continue
            seen.add(id(server))
            servers.append(server)
        return servers

    def _active_sync_server(self):
        """The mobile-sync server the app is running right now, if any."""
        finder = getattr(self, "_live_sync_servers", None)
        if not callable(finder):
            return None
        try:
            servers = finder()
        except Exception:
            return None
        return servers[0] if servers else None

    def _retired_ledger(self):
        """The ledger instance the screens are still pointed at, if any."""
        retired = getattr(self, "_retired_gl", None)
        if retired is not None and retired is not self.gl:
            return retired

        # Fallback for callers that did not come through the lock path: the one
        # distinct ledger every consumer under the shell still holds.
        found = []

        def remember(value):
            if value is None or value is self.gl:
                return
            if all(value is not seen for seen in found):
                found.append(value)

        for obj in iter_objects(self):
            for attr in ("ledger", "gl"):
                try:
                    remember(getattr(obj, attr))
                except Exception:
                    continue
        import_manager = getattr(self, "import_manager", None)
        if import_manager is not None:
            remember(getattr(import_manager, "gl", None))
        for server in self._live_sync_servers():
            context = getattr(server, "sync_context", None)
            if context is not None:
                remember(getattr(context, "gl", None))
        return found[0] if len(found) == 1 else None

    def _rebind_ledger_to_tabs(self, dek_hex):
        """Point every ledger consumer at the ledger this unlock reopened.

        The set is derived from the object tree, not a maintained list: every
        Qt object under the shell that still holds ``ledger``/``gl`` is moved,
        and so are the owners outside that tree -- the ImportManager and any
        SyncContext started before the lock. Refreshing then rebuilds the
        engines and tables the screens keep on top of the reference.
        """
        retired = self._retired_ledger()
        if retired is not None:
            rebind_ledger(self, retired, self.gl)

            import_manager = getattr(self, "import_manager", None)
            if (import_manager is not None
                    and getattr(import_manager, "gl", None) is retired):
                import_manager.gl = self.gl

            for server in self._live_sync_servers():
                context = getattr(server, "sync_context", None)
                if context is not None and getattr(context, "gl", None) is retired:
                    context.gl = self.gl

            discard_drafts(self)

        # The audit tab holds a reader rather than a ledger; point it at the
        # newly opened database *before* the refresh pass below, because its
        # refresh reads through that reader (the lock cleared its DEK).
        audit_tab = getattr(self, "tab_audit", None)
        if audit_tab is not None and callable(getattr(audit_tab, "rebind", None)):
            try:
                audit_tab.rebind(self.gl.db_path, dek_hex, ledger=self.gl)
            except Exception:
                logger.warning("The audit tab could not rebind to the new ledger",
                               exc_info=True)

        # The lock cleared the test runner's cached DEK; restore it so the
        # scheduled deep audit child can still be handed the key by file.
        runner = getattr(self, "test_manager", None)
        if runner is not None:
            try:
                runner.dek_hex = dek_hex
            except Exception:
                logger.warning("The test runner could not be rebound", exc_info=True)

        # Refresh every screen through the shell's own tab -> refresh map, so a
        # screen added later is covered without a second list to keep in step.
        for index in range(self.stacked_widget.count()):
            self._refresh_current_tab(index)

    def _on_settings_changed(self):
        """React to settings changes (auto-lock enable/disable, timeout change)."""
        self._load_auto_lock_settings()

    def safe_trigger_audit(self):
        """Safely initiates scheduled integrity checks."""
        self._start_audit_sequence()

    def _create_safety_backup(self, trigger: str = "manual"):
        """Bridge interface for timed/event-based silent backups."""
        self._run_silent_auto_backup(trigger=trigger)

    def _start_audit_sequence(self):
        """Wrapper to show the UI notification before kicking off the manager."""
        if getattr(self, "_tour_parts", None) is not None:
            # Never run an audit over a half-swapped app; retry after the tour.
            QTimer.singleShot(30000, self.safe_trigger_audit)
            return
        if getattr(self.tab_sync, 'sync_server', None) is not None:
            QTimer.singleShot(30000, self.safe_trigger_audit)
            self.statusBar().showMessage("Integrity audit deferred: Mobile sync currently active.", 4000)
            return

        self.tab_sync.set_start_button_enabled(False)
        self.notifications.add(
            Severity.INFO,
            "Running Background Integrity Checks",
            "CogniFinance is verifying your ledger's math and security in the background. "
            "Program might experience slow down during tests.",
            "integrity_check_running"
        )
        self.test_manager.start_scheduled_audit()

    def _handle_supply_chain_warning(self, total: int, critical: int, details: list):
        """Routes pip-audit findings to the Notification Center."""
        if critical > 0:
            severity = Severity.CRITICAL
            title = "Critical Supply Chain Vulnerabilities Detected"
            msg = (f"{critical} dependencies have critical vulnerabilities with no available patch. "
                f"({total} total vulnerabilities found). Please review the Log Tab and update dependencies immediately.")
        else:
            severity = Severity.WARNING
            title = "Dependency Vulnerabilities Found"
            msg = f"{total} dependencies have known vulnerabilities. Please run 'pip-audit' and update your requirements.txt."
        self.notifications.add(severity, title, msg, "supply_chain_audit")

    def _log_audit_message(self, message: str):
        """Routes the test output directly into the Log Tab."""
        if not message.strip():
            return

        if message.startswith(("platform ", "rootdir:", "configfile:", "plugins:", "cache_dir:")):
            return

        if message.startswith("collected "):
            return

        if message.startswith("===") and not any(k in message.lower() for k in ["passed", "failed", "error"]):
            return

        if any(keyword in message for keyword in ["FAILED", "ERROR", "CRITICAL", "❌", "___"]):
            logging.error(message)
        else:
            logging.info(message)

    def _on_audit_completed(self, success: bool, message: str):
        """Called when the entire audit sequence (Weekly + Deep) finishes."""
        self.notifications.resolve("integrity_check_running")
        self.tab_sync.set_start_button_enabled(True)

        if success:
            if "No audits currently due" not in message:
                self.notifications.resolve("integrity_check_complete")
                self.notifications.add(
                    Severity.INFO,
                    "Integrity Checks Complete",
                    message,
                    "integrity_check_complete"
                )
            self._log_audit_message(f"✅ {message}")
            self.notifications.resolve("weekly_integrity_check")
            self.notifications.resolve("deep_integrity_check")
        else:
            self.notifications.add(
                Severity.CRITICAL,
                "Integrity Check Failed",
                message,
                "integrity_check_failed"
            )
            self._log_audit_message(f"❌ {message}")
            QMessageBox.critical(
                self,
                "CRITICAL LEDGER FAILURE",
                f"The background integrity check FAILED.\n\n{message}\n\n"
                "Please open the 'Logs' tab to see exactly which invariants were violated."
            )

    def _refresh_current_tab(self, index: int):
        """Refresh only tabs whose primary purpose is displaying ledger data."""
        refreshers = {
            self.tab_overview: self.refresh_overview,
            self.tab_accounts: self.refresh_accounts_table,
            self.tab_transactions: self.tab_transactions.refresh_data,
            self.tab_transactions2: self.tab_transactions2.refresh_data,
            self.tab_investments: self.tab_investments.refresh_all,
            self.tab_budgets: self.tab_budgets.refresh_budget_list,
            self.tab_recurring: self.tab_recurring.refresh_tables,
            self.tab_charts: self.tab_charts.refresh_charts,
            self.tab_reports: self.tab_reports.refresh_data,
            self.tab_reconcile: self.tab_reconcile.refresh_data,
            self.tab_rules: self.tab_rules.refresh_rules_table,
            self.tab_balance: self.refresh_balance_sheet,
            self.tab_taxes: self.tab_taxes.refresh_summary,
            self.tab_audit: self.tab_audit.refresh,
            self.tab_simple_home: self.tab_simple_home.refresh,
            self.tab_simple_money: self.tab_simple_money.refresh,
            self.tab_simple_plans: self.tab_simple_plans.refresh,
            self.tab_simple_reports: self.tab_simple_reports.refresh,
            self.tab_simple_sync: self.tab_simple_sync.refresh,
            self.tab_simple_investments: self.tab_simple_investments.refresh,
            self.tab_simple_taxes: self.tab_simple_taxes.refresh,
            self.tab_simple_settings: self.tab_simple_settings.refresh,
            # Both Settings screens persist one shared section; whichever is
            # shown must re-read it so the other mode's change is not stale.
            self.tab_settings: self.tab_settings.refresh,
        }

        # The Review screen is constructed after the dict literal so the
        # guarded branch above (test fakes without the attribute) still works.
        review = getattr(self, "tab_simple_review", None)
        if review is not None:
            refreshers[review] = review.refresh

        widget = self.stacked_widget.widget(index)
        refresher = refreshers.get(widget)

        if refresher is not None:
            refresher()

        if widget is not None:
            for table in widget.findChildren(QTableWidget):
                fit_table_columns(table)

    def _refresh_all_data(self):
        """Master refresh triggered when data is modified in a tab."""
        self.tab_transactions.refresh_data()
        self.refresh_overview()
        self.refresh_accounts_table()
        if hasattr(self, 'tab_budgets'):
            self.tab_budgets.refresh_budget_list()
        if self.is_simple_mode and hasattr(self, 'tab_simple_home'):
            self.tab_simple_home.refresh()
        if self.is_simple_mode and hasattr(self, 'tab_simple_money'):
            self.tab_simple_money.refresh()
        if self.is_simple_mode and hasattr(self, 'tab_simple_plans'):
            self.tab_simple_plans.refresh()
        if self.is_simple_mode and hasattr(self, 'tab_simple_investments'):
            self.tab_simple_investments.refresh()
        if self.is_simple_mode and hasattr(self, 'tab_simple_taxes'):
            self.tab_simple_taxes.refresh()
        if self.is_simple_mode and hasattr(self, 'tab_simple_review'):
            self.tab_simple_review.refresh()

    def showEvent(self, event):
        """Clamp window to screen bounds after realization to prevent Windows overflow."""
        super().showEvent(event)
        try:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            w, h = self.width(), self.height()
            if w > screen.width() or h > screen.height():
                self.centralWidget().setMinimumSize(0, 0)
                self.resize(min(w, int(screen.width())), min(h, int(screen.height())))
        except Exception:
            pass

    def _position_notification_bell(self):
        """Pins the notification bell to the top-right corner of the HTML area."""
        if not hasattr(self, 'overview_text') or not hasattr(self, 'notification_bell'):
            return

        padding = 15
        x = self.overview_text.width() - self.notification_bell.width() - padding
        y = padding

        self.notification_bell.move(x, y)
        self.notification_bell.raise_()

    def eventFilter(self, obj, event):
        """Intercepts resize events to keep the bell pinned to the corner."""
        if obj == getattr(self, 'overview_text', None) and event.type() == QEvent.Type.Resize:
            self._position_notification_bell()

        return super().eventFilter(obj, event)

    def _init_accounts(self):
        layout = QVBoxLayout(self.tab_accounts)

        info = QLabel("Manage your Chart of Accounts. Categories used in CogniCapture and Budgets are 'Expense' accounts.")
        info.setWordWrap(True)
        layout.addWidget(info)

        accounts_box = QGroupBox("Chart of Accounts")
        box_layout = QVBoxLayout(accounts_box)

        self.accounts_table = QTableWidget()
        self.accounts_table.setColumnCount(2)
        self.accounts_table.setHorizontalHeaderLabels(["Account Name", "Type"])
        setup_table_headers(self.accounts_table, [0.7, 0.3])
        self._accounts_table_wide = False   # True once the Currency/Balance columns are showing
        box_layout.addWidget(self.accounts_table)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("Add New Account")
        btn_add.clicked.connect(self.add_new_account)
        btn_edit = QPushButton("Edit Selected")
        btn_edit.clicked.connect(self.edit_selected_account)
        btn_delete = QPushButton("Delete Selected")
        btn_delete.clicked.connect(self.delete_selected_account)

        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_delete)
        btn_row.addStretch()
        box_layout.addLayout(btn_row)

        layout.addWidget(accounts_box)

        self.refresh_accounts_table()

    def refresh_accounts_table(self):
        gl = self.tab_accounts.ledger
        base = gl.base_currency
        has_foreign = any(a.currency != base for a in gl.accounts.values())

        # The table stays exactly as it was for a base-currency-only ledger.
        # Currency and balance columns appear only once a foreign account exists.
        if has_foreign != self._accounts_table_wide:
            self._accounts_table_wide = has_foreign
            if has_foreign:
                self.accounts_table.setColumnCount(4)
                self.accounts_table.setHorizontalHeaderLabels(
                    ["Account Name", "Type", "Currency", "Balance (account currency)"])
                setup_table_headers(self.accounts_table, [0.38, 0.14, 0.14, 0.34])
            else:
                self.accounts_table.setColumnCount(2)
                self.accounts_table.setHorizontalHeaderLabels(["Account Name", "Type"])
                setup_table_headers(self.accounts_table, [0.7, 0.3])

        ordered = sorted(
            gl.accounts.items(),
            key=lambda kv: ((getattr(kv[1], "display_label", None) or kv[0]).lower(),
                            kv[0].lower()))
        self.accounts_table.setRowCount(len(ordered))
        for row, (name, acc) in enumerate(ordered):
            shown = getattr(acc, "display_label", None) or name
            name_item = QTableWidgetItem(shown)
            name_item.setData(Qt.ItemDataRole.UserRole, name)
            if shown != name:
                name_item.setToolTip(f"Stored name: {name}")
            self.accounts_table.setItem(row, 0, name_item)
            self.accounts_table.setItem(row, 1, QTableWidgetItem(acc.account_type))
            if not has_foreign:
                continue
            self.accounts_table.setItem(row, 2, QTableWidgetItem(acc.currency))
            foreign = acc.currency != base
            native = acc.get_native_balance() if foreign else acc.get_balance()
            bal_item = QTableWidgetItem(format_money(native, acc.currency))
            bal_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if foreign:
                bal_item.setToolTip(
                    f"Carried in your books at {format_money(acc.get_balance(), base)}, "
                    "using the exchange rate recorded on each transaction (no revaluation)."
                )
            self.accounts_table.setItem(row, 3, bal_item)

    def refresh_account_combos(self):
        """Refresh the account dropdowns of the other tabs after the chart of accounts changes."""
        for tab_name in ("tab_transactions", "tab_transactions2", "tab_budgets"):
            tab = getattr(self, tab_name, None)
            if tab is not None and hasattr(tab, "refresh_account_dropdown"):
                tab.refresh_account_dropdown()
        if hasattr(self, "tab_rules") and hasattr(self.tab_rules, "_populate_category_combo"):
            self.tab_rules._populate_category_combo()

    def _currency_picker(self, current: Optional[str] = None) -> QComboBox:
        """Editable currency chooser: base first, then the common list, then any
        other currency already used by an account. Typed codes are validated by the ledger."""
        combo = QComboBox()
        combo.setEditable(True)
        codes = [self.gl.base_currency] + [c for c, _ in BASE_CURRENCY_CHOICES]
        codes += [a.currency for a in self.gl.accounts.values()]
        seen = set()
        for code in codes:
            if code not in seen:
                seen.add(code)
                combo.addItem(code)
        combo.setCurrentText(current or self.gl.base_currency)
        combo.lineEdit().setMaxLength(3)
        return combo

    def _currency_from_picker(self, combo: QComboBox, type_name: str) -> str:
        """The chosen code, or the base currency when the type can't be foreign."""
        if type_name not in CURRENCY_CAPABLE_TYPES:
            return self.gl.base_currency
        return combo.currentText().strip().upper() or self.gl.base_currency

    def _on_base_currency_changed(self, _code: str):
        self.refresh_accounts_table()
        self.refresh_account_combos()
        self.refresh_overview()
        self.refresh_balance_sheet()

    def add_new_account(self):
        gl = self.tab_accounts.ledger
        dialog = QDialog(self)
        dialog.setWindowTitle("Add New Account")
        layout = QVBoxLayout(dialog)

        form = QFormLayout()
        name_edit = QLineEdit()
        type_combo = QComboBox()
        for t in ["Asset", "Liability", "Equity", "Revenue", "Expense"]:
            type_combo.addItem(t)
        type_combo.setCurrentText("Expense")

        currency_combo = self._currency_picker()
        currency_help = QLabel(
            f"Leave as {self.gl.base_currency} unless this account is held in another currency "
            "(for example a US dollar bank account). It can't be changed after transactions are recorded."
        )
        currency_help.setWordWrap(True)
        currency_help.setStyleSheet("color: #6B7280; font-size: 11px;")

        def _sync_currency_enabled(type_name: str):
            allowed = type_name in CURRENCY_CAPABLE_TYPES
            currency_combo.setEnabled(allowed)
            if not allowed:
                currency_combo.setCurrentText(self.gl.base_currency)
        type_combo.currentTextChanged.connect(_sync_currency_enabled)
        _sync_currency_enabled(type_combo.currentText())

        form.addRow("Account Name:", name_edit)
        form.addRow("Account Type:", type_combo)
        form.addRow("Currency:", currency_combo)
        form.addRow(currency_help)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            name = name_edit.text().strip()
            acc_type = type_combo.currentText()
            if not name:
                QMessageBox.warning(self, "Error", "Account name cannot be empty.")
                return
            try:
                currency = normalize_currency(self._currency_from_picker(currency_combo, acc_type))
            except ValueError as e:
                QMessageBox.warning(self, "Error", str(e))
                return
            ok, msg = gl.create_account(
                name, acc_type, currency=currency,
                actor=actor_name(), surface="pro")
            if ok:
                self.refresh_accounts_table()
                self.refresh_account_combos()
                QMessageBox.information(self, "Success", msg)
            else:
                QMessageBox.warning(self, "Error", msg)

    def delete_selected_account(self):
        gl = self.tab_accounts.ledger
        selected = self.accounts_table.selectedItems()
        if not selected:
            QMessageBox.information(self, "No selection", "Please select an account to delete.")
            return
        name = selected[0].data(Qt.ItemDataRole.UserRole) or selected[0].text()
        acc = gl.accounts.get(name)
        display = getattr(acc, "display_label", None) or name
        answer = QMessageBox.question(
            self, "Delete Account",
            f"Delete '{display}'? Its stored name is '{name}'. This cannot be undone.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        ok, msg = gl.delete_account(name, actor=actor_name(), surface="pro")
        if ok:
            self.refresh_accounts_table()
            self.refresh_account_combos()
            QMessageBox.information(self, "Success", msg)
        else:
            QMessageBox.warning(self, "Error", msg)

    def edit_selected_account(self):
        gl = self.tab_accounts.ledger
        selected = self.accounts_table.selectedItems()
        if not selected:
            QMessageBox.information(self, "No selection", "Please select an account to edit.")
            return

        old_name = selected[0].text()
        acc = gl.accounts.get(old_name)
        if not acc:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Account")
        layout = QVBoxLayout(dialog)

        form = QFormLayout()
        label_edit = QLineEdit(acc.label or "")
        label_edit.setPlaceholderText(old_name)
        stored_label = QLabel(old_name)
        stored_label.setObjectName("Muted")
        type_combo = QComboBox()
        for t in ["Asset", "Liability", "Equity", "Revenue", "Expense"]:
            type_combo.addItem(t)
        type_combo.setCurrentText(acc.account_type)

        # Currency is fixed once an account has transactions (their amounts
        # are already stored in it), so it is read-only from then on.
        currency_locked = bool(acc.entries)
        currency_combo = self._currency_picker(acc.currency)

        def _sync_currency_enabled(type_name: str):
            allowed = (not currency_locked) and type_name in CURRENCY_CAPABLE_TYPES
            currency_combo.setEnabled(allowed)
            if not currency_locked and not allowed:
                currency_combo.setCurrentText(self.gl.base_currency)
        type_combo.currentTextChanged.connect(_sync_currency_enabled)
        _sync_currency_enabled(type_combo.currentText())
        if currency_locked:
            currency_combo.setToolTip("Can't be changed after transactions exist.")

        form.addRow("Shown as:", label_edit)
        form.addRow("Permanent name:", stored_label)
        form.addRow("Account Type:", type_combo)
        form.addRow("Currency:", currency_combo)
        layout.addLayout(form)

        warning = QLabel(
            "The permanent name stays on every past entry, export and sync record. "
            "Editing the type of an account that has been used is refused.")
        warning.setWordWrap(True)
        warning.setStyleSheet("color: #6B7280;")
        layout.addWidget(warning)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_label = label_edit.text().strip()
            new_type = type_combo.currentText()
            if not currency_locked and new_type not in CURRENCY_CAPABLE_TYPES:
                # A type that cannot hold a foreign currency falls back to base,
                # matching the disabled picker's shown value.
                new_currency = self.gl.base_currency
            elif currency_combo.isEnabled():
                new_currency = self._currency_from_picker(currency_combo, new_type)
            else:
                new_currency = acc.currency

            ok, msg = gl.update_account_details(
                old_name, new_label, new_type, new_currency,
                actor=actor_name(), surface="pro")
            if ok:
                self.refresh_accounts_table()
                self.refresh_account_combos()
                self.tab_rules.refresh_rules_table()
                QMessageBox.information(self, "Success", msg)
            else:
                QMessageBox.warning(self, "Error", msg)

    def _init_overview(self):
        layout = QVBoxLayout(self.tab_overview)
        self.overview_text = QTextEdit()
        self.overview_text.setReadOnly(True)
        self.overview_text.setFont(QFont("Monospace", 10))

        self.notification_bell = NotificationBell(self.notifications, self)
        self.notification_bell.set_dark_mode(self.is_dark_mode)
        self.notification_bell.setParent(self.overview_text)

        self.overview_text.installEventFilter(self)
        self._position_notification_bell()
        self.notification_bell.raise_()
        self.notification_bell.show()

        layout.addWidget(self.overview_text)
        add_refresh_row(layout, self.refresh_overview)

        btn_row = QHBoxLayout()
        self.btn_import_pdf = QPushButton("Import Statement (PDF)")
        self.btn_import_pdf.clicked.connect(lambda: self.import_manager.start_pdf_import(
            self.import_bank.currentData(),
            self.import_statement_type.currentData() or "auto"
        ))

        statement_row = QHBoxLayout()
        statement_row.addWidget(QLabel("Bank:"))
        self.import_bank = QComboBox()
        self.import_bank.addItem("Auto Detect", None)
        self.import_bank.addItem("CIBC", "cibc")
        self.import_bank.addItem("Tangerine", "tangerine")
        statement_row.addWidget(self.import_bank)

        statement_row.addWidget(QLabel("Statement Type:"))
        self.import_statement_type = QComboBox()
        self.import_statement_type.addItem("Auto Detect", "auto")
        self.import_statement_type.addItem("Credit Card", "credit_card")
        self.import_statement_type.addItem("Bank Account", "bank")
        statement_row.addWidget(self.import_statement_type)

        statement_row.addStretch()
        layout.addLayout(statement_row)

        btn_export = QPushButton("Export Ledger (CSV)")
        btn_export.clicked.connect(self.import_manager.export_ledger_csv)

        btn_import = QPushButton("Import Ledger (CSV)")
        btn_import.clicked.connect(self.import_manager.import_ledger_csv)

        btn_import_ofx = QPushButton("Import OFX/QFX (Bank Feed)")
        btn_import_ofx.clicked.connect(self.import_manager.start_ofx_import)

        btn_manual_backup = QPushButton("Manual Backup to External Drive")
        btn_manual_backup.clicked.connect(self.manual_external_backup)

        btn_row.addWidget(self.btn_import_pdf)
        btn_row.addWidget(btn_import_ofx)
        btn_row.addWidget(btn_import)
        btn_row.addWidget(btn_export)
        btn_row.addWidget(btn_manual_backup)

        btn_restore = QPushButton("Restore from Backup")
        btn_restore.clicked.connect(self.restore_from_backup)
        btn_restore.setStyleSheet("color: #c62828; font-weight: bold;")
        btn_row.addWidget(btn_restore)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.refresh_overview()

    def refresh_overview(self):
        gl = self.tab_overview.ledger
        today = QDate.currentDate()
        month = today.toString("yyyy-MM")

        # 1. Fetch Data
        report = gl.monthly_income_expense_report(today.year(), today.month())
        budgets = [b for b in gl.get_all_budgets() if b.month == month]
        # Budget alerts are keyed by budget/envelope name, spending by Expense
        # account. A Simple-created envelope has its own name and a linked
        # account, so file the account's spending under the envelope's name
        # or the alert can never fire for it.
        summary = budget_summary.summarize(gl, month)
        spending = budget_summary.spending_by_budget(
            summary, gl.spending_by_category(month))
        unreconciled_count = len(gl.get_unreconciled_transactions())

        # 2. Prepare Recent Transactions (Pre-calculate display amounts)
        recent_txs_data = []
        for tx in list(reversed(gl.transactions[-10:])):
            recent_txs_data.append({
                "date": tx.date,
                "description": tx.description,
                "amount": get_transaction_display_amount(gl, tx)
            })

        # 3. Prepare Backup Snippet (Kept in UI layer as it touches BackupManager)
        backup_color, backup_msg = self.backup_manager.get_backup_health(len(gl.transactions))
        backup_html_snippet = f'<font color="{backup_color}" size="4">●</font>&nbsp;&nbsp;{backup_msg}'

        # 4. Render and Display
        html = html_renderers.render_overview_html(
            today_str=today.toString('MMMM yyyy'),
            month_str=month,
            report=report,
            budgets=budgets,
            spending=spending,
            recent_txs=recent_txs_data,
            unreconciled_count=unreconciled_count,
            backup_html_snippet=backup_html_snippet,
            currency=gl.base_currency,
        )

        # INJECT DARK MODE CSS IF ACTIVE
        if getattr(self, 'is_dark_mode', False):
            dark_css = """
            <style>
                body, html { background-color: #111318 !important; color: #F3F4F6 !important; }
                table, td, th, p, h1, h2, h3, h4, span, div, li { color: #F3F4F6 !important; background-color: #111318 !important; }
                a { color: #10B981 !important; }
                .header, .title, h1, h2 { color: #10B981 !important; }
            </style>
            """
            html = dark_css + html

        self.overview_text.setHtml(html)
        # Delegate dropdown refreshes to the respective tabs
        if hasattr(self, 'tab_rules') and hasattr(self.tab_rules, '_populate_category_combo'):
            self.tab_rules._populate_category_combo()
        if hasattr(self, 'tab_transactions') and hasattr(self.tab_transactions, 'refresh_account_dropdown'):
            self.tab_transactions.refresh_account_dropdown()
        if hasattr(self, 'tab_budgets') and hasattr(self.tab_budgets, 'refresh_account_dropdown'):
            self.tab_budgets.refresh_account_dropdown()
        if hasattr(self, 'tab_transactions2') and hasattr(self.tab_transactions2, 'refresh_account_dropdown'):
            self.tab_transactions2.refresh_account_dropdown()

    def _init_balance_sheet(self):
        layout = QVBoxLayout(self.tab_balance)
        add_refresh_row(layout, self.refresh_balance_sheet)

        self.balance_text = QTextEdit()
        self.balance_text.setReadOnly(True)
        self.balance_text.setFont(QFont("Monospace", 10))
        layout.addWidget(self.balance_text)

        self.refresh_balance_sheet()

    def refresh_balance_sheet(self):
        # 1. Fetch both the accounting totals and the presentation grouping.
        gl = self.tab_balance.ledger
        bs = gl.balance_sheet()
        grouped = gl.get_accounts_grouped_for_report()

        # 2. Render. simple_mode is False today; when the mode flag lands,
        # replace it with self.is_simple_mode (or wherever the flag lives).
        html = html_renderers.render_balance_sheet_html(
            bs,
            grouped=grouped,
            simple_mode=getattr(self, 'is_simple_mode', False),
            labels={name: acc.display_label for name, acc in gl.accounts.items()},
            currency=gl.base_currency,
        )

        # 3. Dark-mode CSS injection -- keep exactly as it is today.
        if getattr(self, 'is_dark_mode', False):
            dark_css = """
            <style>
                body, html { background-color: #111318 !important; color: #F3F4F6 !important; }
                table, td, th, p, h1, h2, h3, h4, span, div, li { color: #F3F4F6 !important; background-color: #111318 !important; }
                a { color: #10B981 !important; }
                .header, .title, h1, h2 { color: #10B981 !important; }
            </style>
            """
            html = dark_css + html

        html += self._foreign_accounts_html(gl)
        self.balance_text.setHtml(html)

    def _foreign_accounts_html(self, gl) -> str:
        """Native balance and carrying value of every foreign-currency account.
        Empty (so the balance sheet is unchanged) when there are none."""
        base = gl.base_currency
        foreign = [(n, a) for n, a in sorted(gl.accounts.items()) if a.currency != base]
        if not foreign:
            return ""
        rows = "".join(
            f"<tr><td>{_html_escape(name)}</td><td>{acc.currency}</td>"
            f"<td align='right'>{format_money(acc.get_native_balance(), acc.currency)}</td>"
            f"<td align='right'>{format_money(acc.get_balance(), base)}</td></tr>"
            for name, acc in foreign
        )
        return (
            f"<h3>Foreign-currency accounts</h3>"
            f"<table cellpadding='4' width='100%'>"
            f"<tr><th align='left'>Account</th><th align='left'>Currency</th>"
            f"<th align='right'>Balance</th><th align='right'>Carried at ({base})</th></tr>"
            f"{rows}</table>"
            f"<p><i>Amounts above are shown in {base} at the exchange rate recorded on each "
            f"transaction. They are not revalued to today's rates.</i></p>"
        )

    def update_status_bar(self, percent: int, message: str):
        self.statusBar().showMessage(message)

    def _run_silent_auto_backup(self, trigger: str = "close"):
        """Creates a timestamped encrypted backup in ~/BudgetData/backups/ and prunes
        auto_backup_* files older than 30 days (pre_migration_* and manual backups
        in that folder are never touched)."""
        if getattr(self, "_tour_parts", None) is not None:
            return
        try:
            backup_dir = str(BACKUP_DIR)
            os.makedirs(backup_dir, exist_ok=True)

            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            backup_path = os.path.join(backup_dir, f"auto_backup_{trigger}_{timestamp}.db")

            self.gl.checkpoint()
            ok, msg = self.gl.create_encrypted_backup(backup_path)
            if not ok:
                raise RuntimeError(msg)

            # Retention applies to this feature's own files only. BACKUP_DIR also
            # holds pre_migration_* safety backups (schema_migrations) and manual
            # backups the user saved there; deleting those by age would destroy
            # the only recovery copy, so only auto_backup_* is ever pruned.
            cutoff_time = time.time() - (30 * 86400)
            pruned = []
            try:
                backup_files = os.listdir(backup_dir)
            except OSError as list_error:
                logger.warning(f"Could not list backups for pruning: {list_error}")
                backup_files = []
            for filename in backup_files:
                if not filename.startswith("auto_backup_") or not filename.endswith(".db"):
                    continue
                file_path = os.path.join(backup_dir, filename)
                try:
                    if not os.path.isfile(file_path):
                        continue
                    if os.path.getmtime(file_path) >= cutoff_time:
                        continue
                    os.remove(file_path)
                    pruned.append(filename)
                    logger.info(f"Pruned expired auto backup: {filename}")
                except OSError as prune_error:
                    logger.warning(f"Could not prune old auto backup {filename}: {prune_error}")
            if pruned:
                self.notifications.add(
                    Severity.INFO,
                    "Old Backups Removed",
                    f"Removed {len(pruned)} automatic backup(s) older than 30 days. "
                    "Manual and pre-migration safety backups were kept.",
                    "backup_retention",
                )
        except Exception as e:
            logging.warning(f"Silent auto-backup on {trigger} failed: {e}")
            self.notifications.add(
                Severity.WARNING,
                f"{trigger.replace('_', ' ').title()} Backup Failed",
                f"CogniFinance could not create a safety backup. Your data is safe, "
                f"but not backed up to disk. Error: {e}",
                "backup_failure"
            )

    def manual_external_backup(self):
        """UI wrapper for manual external backup."""
        timestamp = datetime.now().strftime("%Y-%m-%d")
        default_name = f"cognifinance_manual_backup_{timestamp}.db"

        path, _ = QFileDialog.getSaveFileName(
            self, "Save Encrypted Backup", default_name,
            "Database Files (*.db);;All Files (*)"
        )
        if not path:
            return

        success, msg = self.backup_manager.execute_manual_backup(self.gl, path)

        if success:
            self.refresh_overview()
            QMessageBox.information(self, "Backup Successful", f"Encrypted backup saved to:\n{msg}")
        else:
            QMessageBox.critical(self, "Backup Failed", f"Could not save backup:\n{msg}")

    def restore_from_backup(self):
        """UI wrapper for database restore."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Backup to Restore", "",
            "Database Files (*.db *.cfb);;All Files (*)"
        )
        if not path:
            return

        reply = QMessageBox.warning(
            self, "Confirm Restore",
            "Restoring from a backup will OVERWRITE your current database.\n\n"
            "The app will close your current database and force a restart.\n\n"
            "WARNING: Ensure the backup was created with the SAME passphrase.\n\n"
            "Are you sure you want to continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        success, msg = self.backup_manager.execute_restore(self.gl, path)

        if success:
            QMessageBox.information(
                self, "Restore Successful",
                "The database has been successfully restored.\n\n"
                "CogniFinance will now close. Please reopen the application "
                "to load your restored data."
            )
            # Gracefully shut down background threads before quitting
            self.tab_sync.stop_sync()
            QApplication.instance().quit()
        else:
            QMessageBox.critical(self, "Restore Failed", msg)

    def closeEvent(self, event):
        try:
            self.tab_sync.stop_sync()
        except Exception:
            pass

        if hasattr(self, 'test_manager'):
            self.test_manager.cleanup()

        # The import QThread writes through the same ledger the close path is
        # about to close. Stop it and wait (bounded) for it to finish before
        # the checkpoint/close: otherwise the worker can abort mid-write.
        import_manager = getattr(self, "import_manager", None)
        if import_manager is not None:
            shutdown = getattr(import_manager, "shutdown", None)
            if callable(shutdown):
                try:
                    if not shutdown(5000):
                        logger.warning(
                            "The import thread could not be stopped before the "
                            "ledger closed.")
                except Exception:
                    logger.warning("Stopping the import thread failed",
                                   exc_info=True)

        parts = getattr(self, "_tour_parts", None)
        if parts is not None:
            self._tour_parts = None
            try:
                parts["overlay"].hide_overlay()
            except Exception:
                pass
            try:
                parts["session"].close()
            except Exception:
                logger.warning("Practice session could not be closed", exc_info=True)
        self._run_silent_auto_backup("close")

        try:
            self.gl.close()
        except Exception:
            pass

        # Save window geometry for the next launch
        _save_window_geometry(self.width(), self.height())

        super().closeEvent(event)

    def add_new_transaction(self):
        dlg = AddTransactionDialog(self.gl, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_date, new_desc, lines_data = dlg.get_data()
            ok, msg = self.gl.record_transaction(
                new_date, new_desc, lines_data, actor=actor_name(), surface="pro")
            if not ok:
                QMessageBox.warning(self, "Transaction Not Added", msg)
                return
            self.statusBar().showMessage("Transaction added.", 3000)
            self.tab_transactions2.refresh_data()
            self.tab_transactions.refresh_data()
            self.refresh_overview()
            self.refresh_accounts_table()
