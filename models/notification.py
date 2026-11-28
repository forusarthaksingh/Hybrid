"""
System notification model for targeting in-app notification blasts to
specific regions, plan tiers, or custom user lists.
"""

from typing import List, Dict, Any, Optional
from database.connection import get_db


class NotificationModel:
    @staticmethod
    def create(
        target_type: str,
        target_value: str,
        title: str,
        message: str,
        level: str = "info"
    ) -> int:
        """Create a new system notification blast."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            INSERT INTO system_notifications (
                target_type, target_value, title, message, level
            ) VALUES (?, ?, ?, ?, ?);
        """, (target_type, target_value or "", title.strip(), message.strip(), level))
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def list_all(limit: int = 50) -> List[Dict[str, Any]]:
        """List past notifications."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            SELECT id, target_type, target_value, title, message, level, created_at
            FROM system_notifications
            ORDER BY created_at DESC, id DESC
            LIMIT ?;
        """, (limit,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def get_active_for_user(user: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Retrieve recent active broadcasts matching this user's plan or UID."""
        if not user:
            return []
        db = get_db()
        cursor = db.cursor()
        plan = user.get("subscription_plan", "free")
        uid = str(user.get("uid", ""))

        cursor.execute("""
            SELECT id, target_type, target_value, title, message, level, created_at
            FROM system_notifications
            WHERE target_type = 'all'
               OR (target_type = 'plan' AND target_value = ?)
               OR (target_type = 'uid' AND target_value = ?)
            ORDER BY created_at DESC, id DESC
            LIMIT 5;
        """, (plan, uid))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
