"""
Recommendation overrides model for boosting, damping, or clearing the
algorithmic weights of specific tracks, genres, or artists.
"""

from typing import List, Dict, Any
from database.connection import get_db


class RecommendationOverrideModel:
    @staticmethod
    def list_all() -> List[Dict[str, Any]]:
        """List all active recommendation overrides."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            SELECT id, target_type, target_value, weight_multiplier, notes, created_at
            FROM recommendation_overrides
            ORDER BY created_at DESC;
        """)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def set_override(target_type: str, target_value: str, weight: float, notes: str = "") -> int:
        """Upsert or create an override weight multiplier."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            DELETE FROM recommendation_overrides
            WHERE target_type = ? AND LOWER(target_value) = LOWER(?);
        """, (target_type, target_value.strip()))
        cursor.execute("""
            INSERT INTO recommendation_overrides (target_type, target_value, weight_multiplier, notes)
            VALUES (?, ?, ?, ?);
        """, (target_type, target_value.strip(), float(weight), notes.strip()))
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def delete(override_id: int) -> bool:
        """Remove a recommendation override rule."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("DELETE FROM recommendation_overrides WHERE id = ?;", (override_id,))
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def get_weight(target_type: str, target_value: str, default: float = 1.0) -> float:
        """Get the active weight multiplier for a given track, artist, or genre."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("""
            SELECT weight_multiplier FROM recommendation_overrides
            WHERE target_type = ? AND LOWER(target_value) = LOWER(?);
        """, (target_type, target_value.strip()))
        row = cursor.fetchone()
        return float(row["weight_multiplier"]) if row else default
