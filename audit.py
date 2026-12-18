"""
Audit log queries for the CogniFinance ledger.

Separated from ledger.py to keep that module focused on transaction
accounting. This module is read-only and only touches the
sql_transaction_history table. It opens its connections through
ledger.open_ledger_connection, so the SQLCipher policy (key, compatibility,
kdf_iter, busy timeout and the wrong-key translation) lives in one place.
audit.py ver 0.2
For CogniFinance ver 0.9.73
"""
import hmac
import json
from typing import List, Dict, Any, Optional

from ledger import (
    ACCOUNT_VERIFY_MAC_KEY,
    ACCOUNT_VERIFY_META_KEY,
    open_ledger_connection,
    verdict_mac,
)


class AuditLogReader:
    """Read-only access to the ledger's transaction history table."""

    def __init__(self, db_path: str, dek_hex: str):
        self.db_path = db_path
        self.dek_hex = dek_hex

    def _open(self):
        """One policy for every connection: see ledger.open_ledger_connection."""
        return open_ledger_connection(self.db_path, self.dek_hex)

    @staticmethod
    def _row_to_dict(row) -> Dict[str, Any]:
        hid, tx_id, change_type, changed_at, date, description, lines_json, change_reason = row
        return {
            "id": hid,
            "tx_id": tx_id,
            "change_type": change_type,
            "changed_at": changed_at,
            "date": date,
            "description": description,
            "lines": json.loads(lines_json) if lines_json else [],
            "change_reason": change_reason,
        }

    @staticmethod
    def _build_where(start_date, end_date, change_type, search):
        clauses, params = [], []
        if start_date:
            clauses.append("date >= ?"); params.append(start_date)
        if end_date:
            clauses.append("date <= ?"); params.append(end_date)
        if change_type in ("created", "updated", "deleted"):
            clauses.append("change_type = ?"); params.append(change_type)
        if search:
            # Match against description, any account name embedded in
            # lines_json, or the change_reason note.
            clauses.append("(description LIKE ? OR lines_json LIKE ? OR change_reason LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])
        return clauses, params

    def get_audit_log(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        change_type: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Paginated, filterable audit log. Newest-first."""
        conn, cur = self._open()
        try:
            clauses, params = self._build_where(start_date, end_date, change_type, search)
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            params.extend([limit, offset])
            cur.execute(
                f"SELECT id, tx_id, change_type, changed_at, date, description, lines_json, change_reason "
                f"FROM sql_transaction_history {where} "
                f"ORDER BY id DESC LIMIT ? OFFSET ?",
                params,
            )
            return [self._row_to_dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

    def count_audit_log(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        change_type: Optional[str] = None,
        search: Optional[str] = None,
    ) -> int:
        """Total matching rows — used to render pagination controls."""
        conn, cur = self._open()
        try:
            clauses, params = self._build_where(start_date, end_date, change_type, search)
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            cur.execute(f"SELECT COUNT(*) FROM sql_transaction_history {where}", params)
            return cur.fetchone()[0]
        finally:
            conn.close()

    def get_history_for_tx(self, tx_id: int) -> List[Dict[str, Any]]:
        """Full history for a single transaction, oldest first."""
        conn, cur = self._open()
        try:
            cur.execute(
                "SELECT id, tx_id, change_type, changed_at, date, description, lines_json, change_reason "
                "FROM sql_transaction_history WHERE tx_id = ? ORDER BY id",
                (tx_id,),
            )
            return [self._row_to_dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

    # ---------------------------------------------------------- account events
    def get_account_events(self, limit: int = 100,
                           offset: int = 0) -> List[Dict[str, Any]]:
        """The separate account-event chain, newest first.

        A database written before the account log existed has no table; it
        reads as an empty section rather than an error.
        """
        conn, cur = self._open()
        try:
            try:
                cur.execute(
                    "SELECT id, account_id, stored_name, event, field, old_value, "
                    "new_value, changed_at, actor, surface, reason "
                    "FROM sql_account_events ORDER BY id DESC LIMIT ? OFFSET ?",
                    (limit, offset))
            except Exception:
                return []
            rows = cur.fetchall()
        finally:
            conn.close()
        return [{
            "id": r[0], "account_id": r[1], "stored_name": r[2], "event": r[3],
            "field": r[4], "old_value": r[5], "new_value": r[6],
            "changed_at": r[7], "actor": r[8], "surface": r[9], "reason": r[10],
        } for r in rows]

    def account_events_status(self) -> Optional[str]:
        """The last persisted verification result, or None when unverified.

        The verdict is stored next to an HMAC signed with the DEK-derived
        chain key. A value without a matching MAC is returned as an explicit
        advisory: it is shown, never presented as an authenticated pass.
        """
        conn, cur = self._open()
        try:
            try:
                cur.execute(
                    "SELECT value FROM sql_ledger_meta "
                    "WHERE key = ?", (ACCOUNT_VERIFY_META_KEY,))
            except Exception:
                return None
            row = cur.fetchone()
            if not row or not row[0]:
                return None
            status = row[0]
            try:
                cur.execute(
                    "SELECT value FROM sql_ledger_meta "
                    "WHERE key = ?", (ACCOUNT_VERIFY_MAC_KEY,))
                mac_row = cur.fetchone()
            except Exception:
                mac_row = None
            if not mac_row or not mac_row[0]:
                return ("ADVISORY — the stored verification result is not "
                        "authenticated; treat it as unverified.")
            try:
                expected = verdict_mac(self.dek_hex, status)
            except Exception:
                expected = None
            if expected is None or not hmac.compare_digest(
                    str(mac_row[0]), expected):
                return ("ADVISORY — the stored verification result failed its "
                        "authentication check and may have been edited; treat it "
                        "as unverified.")
            return status
        finally:
            conn.close()

    def account_case_variants(self) -> List[List[str]]:
        """Pre-existing case variants recorded at upgrade, as [kept, variant] pairs."""
        conn, cur = self._open()
        try:
            try:
                cur.execute(
                    "SELECT value FROM sql_ledger_meta "
                    "WHERE key = 'account_case_variants'")
            except Exception:
                return []
            row = cur.fetchone()
            if not row or not row[0]:
                return []
            return json.loads(row[0])
        except Exception:
            return []
        finally:
            conn.close()
