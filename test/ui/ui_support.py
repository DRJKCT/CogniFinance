"""
ui_support.py -- shared helpers for the Investments / Crypto UI tests.

Nothing here knows how either tab is laid out; that lives in ui_drivers.py.
"""
import re
from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace
from typing import Callable, Dict, List

from PySide6.QtWidgets import QDialog, QMessageBox, QTableWidget

DEK = "ab" * 32            # any 64 hex characters; test databases only
CASH = "Chequing"          # the cash account every test posts against
D = Decimal


# ---------------------------------------------------------------- ledger ---

def make_ledger(tmp_path):
    """A real GeneralLedger on a real SQLCipher file, plus a cash account."""
    from ledger import GeneralLedger
    gl = GeneralLedger(str(tmp_path / "ui_test_ledger.db"), DEK)
    ok, msg = gl.create_account(CASH, "Asset", "Cash and Cash Equivalents")
    assert ok, msg
    return gl


def seed_investment_accounts(gl, sheltered_name="TFSA"):
    """Add a sheltered brokerage account next to the built-in 'Default' one."""
    from investment_engine import InvestmentEngine
    ok, msg = InvestmentEngine(gl).add_investment_account(sheltered_name, "sheltered")
    assert ok, msg


def seed_holding(gl, symbol, account="Default", method="FIFO", price_currency=None):
    """Create a position through the ENGINE (not the UI)."""
    from investment_engine import InvestmentEngine
    eng = InvestmentEngine(gl)
    ledger_name = eng.default_ledger_account_name(symbol, account)
    ok, msg = eng.add_holding(symbol, ledger_name, "Investment — Equities",
                              cost_basis_method=method, investment_account=account,
                              price_currency=price_currency)
    assert ok, msg
    return eng


def seed_crypto(gl, wallets=("Exchange", "Cold"), asset="BTC", holding_wallets=("Exchange",)):
    """Wallets plus one holding of `asset` in each of `holding_wallets` (a
    transfer needs the destination holding to exist)."""
    from crypto_engine import CryptoEngine
    eng = CryptoEngine(gl)
    for w in wallets:
        ok, msg = eng.add_wallet(w)
        assert ok, msg
    for w in holding_wallets:
        ok, msg = eng.add_holding(asset, w, f"Crypto: {asset} ({w})", "Crypto — Held")
        assert ok, msg
    return eng


# ------------------------------------------------- message boxes / dialogs ---

@dataclass
class MessageRecord:
    kind: str       # warning | information | critical | question
    title: str
    text: str


class MessageLog:
    """Stands in for QMessageBox's static helpers. Nothing blocks; every call
    is remembered. `question_answer` is what question() returns."""

    def __init__(self):
        self.records: List[MessageRecord] = []
        self.question_answer = QMessageBox.StandardButton.Yes

    def install(self, monkeypatch):
        log = self

        def make(kind):
            def fn(parent, title, text, *args, **kwargs):
                log.records.append(MessageRecord(kind, str(title), str(text)))
                if kind == "question":
                    return log.question_answer
                return QMessageBox.StandardButton.Ok
            return staticmethod(fn)

        for kind in ("warning", "information", "critical", "question"):
            monkeypatch.setattr(QMessageBox, kind, make(kind))

    def mark(self) -> int:
        return len(self.records)

    def since(self, mark: int) -> List[MessageRecord]:
        return self.records[mark:]

    def problems_since(self, mark: int) -> List[MessageRecord]:
        return [r for r in self.since(mark) if r.kind in ("warning", "critical")]


class DialogScripts:
    """Stands in for QDialog.exec(). A test (really: a driver) registers a
    function per dialog class name; exec() runs it and reports Accepted or
    Rejected from the dialog's own result. A dialog with no script is a test
    failure rather than a hang."""

    def __init__(self):
        self.scripts: Dict[str, Callable] = {}
        self.opened: List[str] = []

    def install(self, monkeypatch):
        scripts = self

        def fake_exec(dlg):
            name = type(dlg).__name__
            scripts.opened.append(name)
            script = scripts.scripts.get(name)
            if script is None:
                raise AssertionError(f"Unexpected modal dialog {name!r}: no script registered for it.")
            script(dlg)
            # QDialog.result() called unbound on purpose: _FormDialog shadows
            # `result` with a string attribute.
            return QDialog.DialogCode(QDialog.result(dlg))

        monkeypatch.setattr(QDialog, "exec", fake_exec)

    def register(self, class_name: str, fn: Callable):
        self.scripts[class_name] = fn

    def clear(self):
        self.scripts.clear()


@dataclass
class UiEnv:
    messages: MessageLog
    dialogs: DialogScripts


# ------------------------------------------------------------- reading UI ---

def _key(label: str) -> str:
    """'Qty Held' -> 'qty_held'; a percent sign becomes 'pct' so 'Unrealized' and
    'Unrealized %' stay two different keys."""
    return re.sub(r"[^a-z0-9]+", "_", label.strip().lower().replace("%", " pct")).strip("_")


def read_table(table: QTableWidget) -> List[Dict[str, str]]:
    """Every row as {normalised header: cell text}. 'Qty Held' -> 'qty_held',
    'Unrealized %' -> 'unrealized_pct'. Missing cells read as ''."""
    headers = []
    for c in range(table.columnCount()):
        item = table.horizontalHeaderItem(c)
        headers.append(_key(item.text()) if item else f"col{c}")
    rows = []
    for r in range(table.rowCount()):
        row = {}
        for c, h in enumerate(headers):
            item = table.item(r, c)
            row[h] = item.text() if item else ""
        rows.append(row)
    return rows


def money(text: str) -> Decimal:
    """'-1,234.50' or '$1,234.50' or '+5.00' -> Decimal."""
    cleaned = re.sub(r"[^0-9.\-]", "", text.replace("\u2212", "-"))
    return Decimal(cleaned)


def csv_row(action, symbol, date, quantity=None, price=None, fee=0, withholding=0,
            amount=None, split_new=None, split_old=None):
    """A stand-in for one parsed CSV row (what a poster function receives)."""
    return SimpleNamespace(
        action=action, symbol=symbol, date=date,
        quantity=None if quantity is None else D(str(quantity)),
        price=None if price is None else D(str(price)),
        fee=D(str(fee)), withholding=D(str(withholding)),
        amount=None if amount is None else D(str(amount)),
        split_new=None if split_new is None else D(str(split_new)),
        split_old=None if split_old is None else D(str(split_old)),
    )


# ------------------------------------------------------ whole-state dump ---

def _plain(x):
    """Recursively turn engine output into comparable plain data."""
    import dataclasses
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return _plain(dataclasses.asdict(x))
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, Decimal):
        return str(x)
    return x


def ledger_state(gl) -> dict:
    """Everything the investment and crypto engines and the ledger know,
    as plain data, for comparing two ledgers that should be identical.
    Row ids are included on purpose: two fresh ledgers fed the same rows in the
    same order must agree on them too."""
    from investment_engine import InvestmentEngine
    from crypto_engine import CryptoEngine
    inv, cr = InvestmentEngine(gl), CryptoEngine(gl)
    state = {
        "inv_holdings": _plain(inv.get_holdings_summary()),
        "inv_realized": _plain(inv.get_realized_gains(include_lots=True)),
        "inv_realized_lot_rows": _plain(inv.get_realized_lot_rows()),
        "inv_distributions": _plain(inv.get_distributions()),
        "inv_open_lots": {f"{h.symbol}|{h.investment_account}": _plain(inv.get_open_lots(h.symbol, h.investment_account))
                          for h in inv.list_holdings()},
        "crypto_holdings": _plain(cr.get_holdings_summary()),
        "crypto_realized": _plain(cr.get_realized_gains()),
        "crypto_open_lots": {f"{r['asset']}|{r['wallet']}": _plain(cr.get_open_lots(r["asset"], r["wallet"]))
                             for r in cr.get_holdings_summary()},
        "balances": {name: str(acc.get_balance()) for name, acc in sorted(gl.accounts.items())},
    }
    return state
