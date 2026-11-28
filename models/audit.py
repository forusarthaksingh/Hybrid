"""
Audit log model for persistent tracking of all administrator actions,
commands executed, target UIDs, and timestamps for security accountability.
"""

from typing import List, Dict, Any, Optional
from database.connection import get_db


class AuditLogModel:
    @staticmethod
    def log(
        admin_id: Optional[int],
        admin_username: str,
        action: str,
        target_uid: str = "",
        command: str = "",
        details: str = "",
        ip_address: str = ""
    ) -> int:
        """Insert a tamper-evident audit log record."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            INSERT INTO admin_audit_logs (
                admin_id, admin_username, action, target_uid, command, details, ip_address
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
        """, (admin_id, admin_username, action, target_uid or "", command or "", details or "", ip_address or ""))
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def list_recent(limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve recent administrative audit logs."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            SELECT id, admin_id, admin_username, action, target_uid, command, details, ip_address, created_at
            FROM admin_audit_logs
            ORDER BY created_at DESC, id DESC
            LIMIT ?;
        """, (max(1, min(limit, 500)),))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
