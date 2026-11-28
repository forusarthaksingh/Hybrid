"""
Feature Flag management for gradual rollouts and runtime feature toggling.
"""

from typing import Dict, Any, List
from database.connection import get_db


class FeatureFlag:
    @staticmethod
    def get_all() -> List[Dict[str, Any]]:
        """Retrieve all registered feature flags."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT key, name, description, is_enabled, updated_at FROM feature_flags ORDER BY key ASC;")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def get_dict() -> Dict[str, bool]:
        """Retrieve all feature flags as key-boolean mapping."""
        flags = FeatureFlag.get_all()
        return {f["key"]: bool(f["is_enabled"]) for f in flags}

    @staticmethod
    def is_enabled(key: str, default: bool = True) -> bool:
        """Check whether a specific feature flag is turned on."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT is_enabled FROM feature_flags WHERE key = ?;", (key,))
        row = cursor.fetchone()
        if row is None:
            return default
        return bool(row["is_enabled"])

    @staticmethod
    def toggle(key: str, is_enabled: bool) -> bool:
        """Update or toggle a feature flag's state."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            UPDATE feature_flags 
            SET is_enabled = ?, updated_at = CURRENT_TIMESTAMP 
            WHERE key = ?;
        """, (1 if is_enabled else 0, key))
        db.commit()
        return cursor.rowcount > 0
