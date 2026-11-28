"""
Playlist model for SQLite data-access.
Handles playlists and many-to-many playlist_songs relationship.
"""

from typing import Optional, List, Dict, Any
from database.connection import get_db, db_transaction


class PlaylistModel:
    """Data-access methods for Playlist and Playlist-Song associations."""

    @staticmethod
    def get_by_id(playlist_id: int) -> Optional[Dict[str, Any]]:
        """Fetch playlist by ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT p.id, p.user_id, p.name, p.play_count, p.created_at, p.updated_at,
                   COUNT(ps.song_id) AS song_count,
                   COALESCE(SUM(s.duration), 0) AS total_duration
            FROM playlists p
            LEFT JOIN playlist_songs ps ON ps.playlist_id = p.id
            LEFT JOIN songs s ON s.id = ps.song_id
            WHERE p.id = ?
            GROUP BY p.id;
            """,
            (playlist_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def list_by_user(user_id: int) -> List[Dict[str, Any]]:
        """List all playlists belonging to a specific user, with Favourites at the top."""
        PlaylistModel.get_or_create_favourites(user_id)
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT p.id, p.user_id, p.name, p.play_count, p.created_at, p.updated_at,
                   COUNT(ps.song_id) AS song_count,
                   COALESCE(SUM(s.duration), 0) AS total_duration
            FROM playlists p
            LEFT JOIN playlist_songs ps ON ps.playlist_id = p.id
            LEFT JOIN songs s ON s.id = ps.song_id
            WHERE p.user_id = ?
            GROUP BY p.id
            ORDER BY CASE WHEN LOWER(p.name) IN ('favourites', 'favorites') THEN 0 ELSE 1 END, p.updated_at DESC;
            """,
            (user_id,)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def get_or_create_favourites(user_id: int) -> int:
        """Fetch or automatically create the default 'Favourites' playlist for a user."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT id FROM playlists WHERE user_id = ? AND LOWER(name) IN ('favourites', 'favorites') LIMIT 1;",
            (user_id,)
        )
        row = cursor.fetchone()
        if row:
            return row["id"]

        cursor.execute(
            "INSERT INTO playlists (user_id, name, created_at, updated_at, play_count) VALUES (?, 'Favourites', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0);",
            (user_id,)
        )
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def get_favourite_song_ids(user_id: int) -> List[int]:
        """Get all song IDs saved in user's default Favourites playlist."""
        fav_id = PlaylistModel.get_or_create_favourites(user_id)
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT song_id FROM playlist_songs WHERE playlist_id = ? ORDER BY position ASC, added_at DESC;",
            (fav_id,)
        )
        return [row["song_id"] for row in cursor.fetchall()]

    @staticmethod
    def toggle_favourite(user_id: int, song_id: int) -> bool:
        """
        Add or remove song from Favourites playlist.
        Returns True if now favorited, False if unfavorited.
        """
        fav_id = PlaylistModel.get_or_create_favourites(user_id)
        if PlaylistModel.is_song_in_playlist(fav_id, song_id):
            PlaylistModel.remove_song(fav_id, song_id)
            return False
        else:
            PlaylistModel.add_song(fav_id, song_id)
            return True

    @staticmethod
    def create(user_id: int, name: str) -> int:
        """Create a new playlist for the user."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            INSERT INTO playlists (user_id, name)
            VALUES (?, ?);
            """,
            (user_id, name.strip() or "Untitled Playlist")
        )
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def rename(playlist_id: int, name: str) -> bool:
        """Rename an existing playlist."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE playlists
            SET name = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (name.strip(), playlist_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def delete(playlist_id: int) -> bool:
        """Delete a playlist (associations cascade automatically)."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("DELETE FROM playlists WHERE id = ?;", (playlist_id,))
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def record_play(playlist_id: int) -> bool:
        """Increment play count for a playlist."""
        if not playlist_id:
            return False
        try:
            db = get_db()
            cursor = db.cursor()
            cursor.execute(
                """
                UPDATE playlists
                SET play_count = COALESCE(play_count, 0) + 1, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?;
                """,
                (playlist_id,)
            )
            db.commit()
            return cursor.rowcount > 0
        except Exception:
            return False

    @staticmethod
    def get_top_played_by_user(user_id: int, limit: int = 2) -> List[Dict[str, Any]]:
        """Return the top most played playlists of a user."""
        if not user_id:
            return []
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT p.id, p.user_id, p.name, COALESCE(p.play_count, 0) AS play_count,
                   p.created_at, p.updated_at,
                   COUNT(ps.song_id) AS song_count
            FROM playlists p
            LEFT JOIN playlist_songs ps ON ps.playlist_id = p.id
            WHERE p.user_id = ?
            GROUP BY p.id
            ORDER BY play_count DESC, p.updated_at DESC
            LIMIT ?;
            """,
            (user_id, limit)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def count_all() -> int:
        """Total number of playlists across the entire system."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM playlists;")
        return cursor.fetchone()["count"]

    @staticmethod
    def count_by_user(user_id: int) -> int:
        """Total playlists owned by a specific user."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM playlists WHERE user_id = ?;", (user_id,))
        return cursor.fetchone()["count"]

    @staticmethod
    def get_songs(playlist_id: int) -> List[Dict[str, Any]]:
        """Get all songs in a playlist in custom sequence order."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT s.id, s.owner_id, s.title, s.artist, s.album, s.duration,
                   s.filename, s.original_filename, s.mime_type, s.file_size,
                   s.source_type, s.source_url, s.cover_filename, s.lyrics,
                   ps.position, ps.added_at
            FROM playlist_songs ps
            JOIN songs s ON s.id = ps.song_id
            WHERE ps.playlist_id = ?
            ORDER BY ps.position ASC, ps.added_at ASC;
            """,
            (playlist_id,)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def add_song(playlist_id: int, song_id: int) -> bool:
        """Add a song to a playlist at the end of the current sequence."""
        db = get_db()
        cursor = db.cursor()
        # Find the next available position
        cursor.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos FROM playlist_songs WHERE playlist_id = ?;",
            (playlist_id,)
        )
        next_pos = cursor.fetchone()["next_pos"]

        try:
            cursor.execute(
                """
                INSERT INTO playlist_songs (playlist_id, song_id, position)
                VALUES (?, ?, ?);
                """,
                (playlist_id, song_id, next_pos)
            )
            # Update playlist updated_at
            cursor.execute(
                "UPDATE playlists SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (playlist_id,)
            )
            db.commit()
            return True
        except Exception:
            db.rollback()
            return False

    @staticmethod
    def remove_song(playlist_id: int, song_id: int) -> bool:
        """Remove a song from a playlist."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "DELETE FROM playlist_songs WHERE playlist_id = ? AND song_id = ?;",
            (playlist_id, song_id)
        )
        cursor.execute(
            "UPDATE playlists SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
            (playlist_id,)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def reorder_songs(playlist_id: int, song_ids: List[int]) -> bool:
        """Atomically update the position of songs in a playlist based on an ordered list of IDs."""
        db = get_db()
        with db_transaction(db):
            cursor = db.cursor()
            for index, song_id in enumerate(song_ids):
                cursor.execute(
                    """
                    UPDATE playlist_songs
                    SET position = ?
                    WHERE playlist_id = ? AND song_id = ?;
                    """,
                    (index, playlist_id, song_id)
                )
            cursor.execute(
                "UPDATE playlists SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (playlist_id,)
            )
        return True

    @staticmethod
    def is_song_in_playlist(playlist_id: int, song_id: int) -> bool:
        """Check if a song is already present in a playlist."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT 1 FROM playlist_songs WHERE playlist_id = ? AND song_id = ?;",
            (playlist_id, song_id)
        )
        return cursor.fetchone() is not None
