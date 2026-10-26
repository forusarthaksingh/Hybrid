"""
User model for SQLite data-access.
Handles querying, creating, updating, and deleting user records.
"""

import sqlite3
from typing import Optional, List, Dict, Any
from database.connection import get_db


class UserModel:
    """Data-access methods for User entity."""

    @staticmethod
    def get_by_id(user_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a single user by primary key ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT id, username, email, password_hash, is_admin, is_subscribed, created_at, updated_at "
            "FROM users WHERE id = ?;",
            (user_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_username(username: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by username (case-insensitive due to COLLATE NOCASE)."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT id, username, email, password_hash, is_admin, is_subscribed, created_at, updated_at "
            "FROM users WHERE username = ?;",
            (username.strip(),)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_email(email: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by email address (case-insensitive)."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT id, username, email, password_hash, is_admin, is_subscribed, created_at, updated_at "
            "FROM users WHERE email = ?;",
            (email.strip(),)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_username_or_email(identifier: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by either username or email."""
        clean_id = identifier.strip()
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT id, username, email, password_hash, is_admin, is_subscribed, created_at, updated_at "
            "FROM users WHERE username = ? OR email = ?;",
            (clean_id, clean_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def create(username: str, email: str, password_hash: str, is_admin: bool = False, is_subscribed: bool = False) -> int:
        """Create a new user and return the inserted user ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            INSERT INTO users (username, email, password_hash, is_admin, is_subscribed)
            VALUES (?, ?, ?, ?, ?);
            """,
            (username.strip(), email.strip().lower(), password_hash, 1 if is_admin else 0, 1 if is_subscribed else 0)
        )
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def update_password(user_id: int, password_hash: str) -> bool:
        """Update a user's password hash."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET password_hash = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (password_hash, user_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def list_all() -> List[Dict[str, Any]]:
        """List all users in the system with their song/playlist count."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT 
                u.id, u.username, u.email, u.is_admin, u.is_subscribed, u.created_at, u.updated_at,
                COUNT(DISTINCT s.id) AS song_count,
                COUNT(DISTINCT p.id) AS playlist_count,
                COALESCE(SUM(s.file_size), 0) AS total_storage_bytes
            FROM users u
            LEFT JOIN songs s ON s.owner_id = u.id
            LEFT JOIN playlists p ON p.user_id = u.id
            GROUP BY u.id
            ORDER BY u.id ASC;
            """
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def set_subscription(user_id: int, is_subscribed: bool) -> bool:
        """Update subscription status for a user."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET is_subscribed = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (1 if is_subscribed else 0, user_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def has_unlimited_storage(user_id: int) -> bool:
        """Check if user has unlimited storage (admins and subscribed users)."""
        user = UserModel.get_by_id(user_id)
        if not user:
            return False
        return bool(user.get("is_admin", 0) or user.get("is_subscribed", 0))

    @staticmethod
    def count_all() -> int:
        """Return total number of users."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM users;")
        return cursor.fetchone()["count"]

    @staticmethod
    def delete(user_id: int) -> bool:
        """Delete a user record by ID (cascades in DB)."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("DELETE FROM users WHERE id = ?;", (user_id,))
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def is_username_taken(username: str, exclude_id: Optional[int] = None) -> bool:
        """Check if a username is already in use."""
        db = get_db()
        cursor = db.cursor()
        if exclude_id:
            cursor.execute(
                "SELECT 1 FROM users WHERE username = ? AND id != ?;",
                (username.strip(), exclude_id)
            )
        else:
            cursor.execute("SELECT 1 FROM users WHERE username = ?;", (username.strip(),))
        return cursor.fetchone() is not None

    @staticmethod
    def is_email_taken(email: str, exclude_id: Optional[int] = None) -> bool:
        """Check if an email address is already in use."""
        db = get_db()
        cursor = db.cursor()
        if exclude_id:
            cursor.execute(
                "SELECT 1 FROM users WHERE email = ? AND id != ?;",
                (email.strip().lower(), exclude_id)
            )
        else:
            cursor.execute("SELECT 1 FROM users WHERE email = ?;", (email.strip().lower(),))
        return cursor.fetchone() is not None
