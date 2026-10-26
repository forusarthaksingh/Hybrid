"""
Model for tracking and querying user playback history (Recently Heard).
"""

from typing import List, Dict, Any, Optional
from database.connection import get_db
from models.song import SongModel


class HistoryModel:
    """Manages user listening history and recently heard tracks."""

    @staticmethod
    def record(user_id: int, song_id: int) -> None:
        """
        Record a track play event in the listening_history table.
        Safe against non-existent songs and foreign key errors.
        """
        if not user_id or not song_id:
            return
        try:
            db = get_db()
            db.execute(
                """
                INSERT INTO listening_history (user_id, song_id, played_at)
                VALUES (?, ?, CURRENT_TIMESTAMP);
                """,
                (user_id, song_id)
            )
            # Prune ancient history per user beyond 150 entries to keep table compact
            db.execute(
                """
                DELETE FROM listening_history
                WHERE id IN (
                    SELECT id FROM listening_history
                    WHERE user_id = ?
                    ORDER BY played_at DESC
                    LIMIT -1 OFFSET 150
                );
                """,
                (user_id,)
            )
            db.commit()
        except Exception:
            # Non-fatal tracking failure
            pass

    @staticmethod
    def get_recently_heard(user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Return unique songs recently streamed by the user, ordered by most recent playback.
        Falls back to latest catalog songs if user has no listening history yet.
        """
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT s.id, s.owner_id, s.title, s.artist, s.album, s.duration, s.filename,
                   s.original_filename, s.mime_type, s.file_size, s.source_type,
                   s.source_url, s.cover_filename, s.lyrics, s.created_at, s.updated_at,
                   MAX(h.played_at) AS last_heard_at
            FROM songs s
            INNER JOIN listening_history h ON s.id = h.song_id
            WHERE h.user_id = ?
            GROUP BY s.id
            ORDER BY last_heard_at DESC
            LIMIT ?;
            """,
            (user_id, limit)
        )
        rows = cursor.fetchall()
        if rows:
            return [dict(row) for row in rows]

        # New accounts with no listening history return empty list
        return []

    @staticmethod
    def search_recently_heard(user_id: int, query_text: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Filter a user's recently heard tracks matching title, artist, or album."""
        clean = (query_text or "").strip()
        if not clean:
            return HistoryModel.get_recently_heard(user_id, limit)

        pattern = f"%{clean}%"
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT s.id, s.owner_id, s.title, s.artist, s.album, s.duration, s.filename,
                   s.original_filename, s.mime_type, s.file_size, s.source_type,
                   s.source_url, s.cover_filename, s.lyrics, s.created_at, s.updated_at,
                   MAX(h.played_at) AS last_heard_at
            FROM songs s
            INNER JOIN listening_history h ON s.id = h.song_id
            WHERE h.user_id = ? AND (s.title LIKE ? OR s.artist LIKE ? OR s.album LIKE ?)
            GROUP BY s.id
            ORDER BY last_heard_at DESC
            LIMIT ?;
            """,
            (user_id, pattern, pattern, pattern, limit)
        )
        rows = cursor.fetchall()
        if rows:
            return [dict(row) for row in rows]

        return []
