"""
User model for SQLite data-access.
Handles querying, creating, updating, and deleting user records.
"""

import sqlite3
import secrets
from typing import Optional, List, Dict, Any
from database.connection import get_db


USER_FIELDS = (
    "id, uid, username, email, password_hash, name, phone, gender, "
    "profile_photo, google_id, discord_id, subscription_plan, is_admin, "
    "is_subscribed, is_active, session_version, created_at, updated_at"
)


class UserModel:
    """Data-access methods for User entity."""

    @staticmethod
    def generate_unique_uid() -> str:
        """Generate a guaranteed unique 10-digit numeric ID string for a user."""
        db = get_db()
        cursor = db.cursor()
        for _ in range(1000):
            uid = str(secrets.randbelow(9000000000) + 1000000000)
            cursor.execute("SELECT 1 FROM users WHERE uid = ?;", (uid,))
            if not cursor.fetchone():
                return uid
        raise RuntimeError("Unable to generate unique 10-digit UID")

    @staticmethod
    def get_by_id(user_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a single user by primary key ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            f"SELECT {USER_FIELDS} FROM users WHERE id = ?;",
            (user_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_uid(uid: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by their 10-digit unique ID (UID)."""
        if not uid:
            return None
        clean_uid = str(uid).strip()
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            f"SELECT {USER_FIELDS} FROM users WHERE uid = ?;",
            (clean_uid,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_username(username: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by username (case-insensitive due to COLLATE NOCASE)."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            f"SELECT {USER_FIELDS} FROM users WHERE username = ?;",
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
            f"SELECT {USER_FIELDS} FROM users WHERE email = ?;",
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
            f"SELECT {USER_FIELDS} FROM users WHERE username = ? OR email = ?;",
            (clean_id, clean_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_google_id(google_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by Google OAuth identifier."""
        if not google_id:
            return None
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            f"SELECT {USER_FIELDS} FROM users WHERE google_id = ?;",
            (google_id.strip(),)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_discord_id(discord_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a user by Discord OAuth identifier."""
        if not discord_id:
            return None
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            f"SELECT {USER_FIELDS} FROM users WHERE discord_id = ?;",
            (str(discord_id).strip(),)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def create(
        username: str,
        email: str,
        password_hash: str,
        name: str = "",
        phone: str = "",
        gender: str = "",
        profile_photo: str = "",
        google_id: Optional[str] = None,
        discord_id: Optional[str] = None,
        uid: Optional[str] = None,
        subscription_plan: str = "free",
        is_admin: bool = False,
        is_subscribed: bool = False,
        is_active: bool = True
    ) -> int:
        """Create a new user with a 10-digit UID and return the inserted user ID."""
        db = get_db()
        cursor = db.cursor()
        sub_flag = 1 if (is_subscribed or subscription_plan in ("plan_59", "plan_129")) else 0
        plan_val = subscription_plan if subscription_plan in ("plan_59", "plan_129") else ("plan_59" if sub_flag else "free")
        
        # Ensure user has a valid 10-digit UID
        final_uid = uid.strip() if uid and str(uid).strip() else UserModel.generate_unique_uid()

        cursor.execute(
            """
            INSERT INTO users (
                uid, username, email, password_hash, name, phone, gender,
                profile_photo, google_id, discord_id, subscription_plan,
                is_admin, is_subscribed, is_active
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                final_uid,
                username.strip(),
                email.strip().lower(),
                password_hash,
                (name or "").strip(),
                (phone or "").strip(),
                (gender or "").strip(),
                (profile_photo or "").strip(),
                google_id.strip() if google_id else None,
                str(discord_id).strip() if discord_id else None,
                plan_val,
                1 if is_admin else 0,
                sub_flag,
                1 if is_active else 0
            )
        )
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def update_google_id(user_id: int, google_id: str) -> bool:
        """Link a Google OAuth ID to an existing user account."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "UPDATE users SET google_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
            (google_id.strip() if google_id else None, user_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def update_discord_id(user_id: int, discord_id: str) -> bool:
        """Link a Discord OAuth ID to an existing user account."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "UPDATE users SET discord_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
            (str(discord_id).strip() if discord_id else None, user_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def update_profile(
        user_id: int,
        name: Optional[str] = None,
        username: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        gender: Optional[str] = None,
        profile_photo: Optional[str] = None
    ) -> bool:
        """Update personal profile fields for a user."""
        db = get_db()
        cursor = db.cursor()
        updates = []
        params = []
        if name is not None:
            updates.append("name = ?")
            params.append(name.strip())
        if username is not None:
            updates.append("username = ?")
            params.append(username.strip())
        if email is not None:
            updates.append("email = ?")
            params.append(email.strip().lower())
        if phone is not None:
            updates.append("phone = ?")
            params.append(phone.strip())
        if gender is not None:
            updates.append("gender = ?")
            params.append(gender.strip())
        if profile_photo is not None:
            updates.append("profile_photo = ?")
            params.append(profile_photo.strip())

        if not updates:
            return False

        updates.append("updated_at = CURRENT_TIMESTAMP")
        params.append(user_id)
        query = f"UPDATE users SET {', '.join(updates)} WHERE id = ?;"
        cursor.execute(query, tuple(params))
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def update_password(user_id: int, password_hash: str) -> bool:
        """Update a user's password hash by user ID."""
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
    def set_password_by_uid(uid: str, password_hash: str) -> bool:
        """Update a user's password hash by their 10-digit UID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET password_hash = ?, updated_at = CURRENT_TIMESTAMP
            WHERE uid = ?;
            """,
            (password_hash, str(uid).strip())
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def list_all() -> List[Dict[str, Any]]:
        """List all users in the system with their song/playlist count and subscription plan."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT 
                u.id, u.uid, u.username, u.email, u.name, u.phone, u.gender, u.profile_photo,
                u.google_id, u.discord_id, u.subscription_plan, u.is_admin, u.is_subscribed,
                u.is_active, u.created_at, u.updated_at,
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
    def set_subscription_plan(user_id: int, plan: str) -> bool:
        """Update subscription plan ('free', 'plan_59', 'plan_129') for a user by user ID."""
        plan_norm = plan.strip().lower() if plan else "free"
        if plan_norm not in ("plan_59", "plan_129", "free"):
            plan_norm = "free"
        is_sub = 1 if plan_norm in ("plan_59", "plan_129") else 0
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET subscription_plan = ?, is_subscribed = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (plan_norm, is_sub, user_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def set_subscription_plan_by_uid(uid: str, plan: str) -> bool:
        """Update subscription plan ('free', 'plan_59', 'plan_129') for a user by their 10-digit UID."""
        plan_norm = plan.strip().lower() if plan else "free"
        if plan_norm not in ("plan_59", "plan_129", "free"):
            plan_norm = "free"
        is_sub = 1 if plan_norm in ("plan_59", "plan_129") else 0
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET subscription_plan = ?, is_subscribed = ?, updated_at = CURRENT_TIMESTAMP
            WHERE uid = ?;
            """,
            (plan_norm, is_sub, str(uid).strip())
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def set_subscription(user_id: int, is_subscribed: bool) -> bool:
        """Update subscription status for a user (backward compatible)."""
        plan = "plan_59" if is_subscribed else "free"
        return UserModel.set_subscription_plan(user_id, plan)

    @staticmethod
    def set_active_status_by_uid(uid: str, is_active: bool) -> bool:
        """Activate or deactivate a user account by their 10-digit UID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET is_active = ?, updated_at = CURRENT_TIMESTAMP
            WHERE uid = ?;
            """,
            (1 if is_active else 0, str(uid).strip())
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def set_active_status(user_id: int, is_active: bool) -> bool:
        """Activate or deactivate a user account by ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE users
            SET is_active = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (1 if is_active else 0, user_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def has_unlimited_storage(user_id: int) -> bool:
        """Check if user has unlimited storage entitlement (subscribed, admin, or free app mode)."""
        from flask import current_app
        try:
            if current_app.config.get("FREE_APP_MODE", True):
                return True
        except Exception:
            pass
        user = UserModel.get_by_id(user_id)
        if not user:
            return False
        return bool(user.get("is_admin")) or bool(user.get("is_subscribed")) or (user.get("subscription_plan") in ("plan_59", "plan_129"))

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
    def delete_by_uid(uid: str) -> bool:
        """Delete a user record by their 10-digit UID (cascades in DB)."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("DELETE FROM users WHERE uid = ?;", (str(uid).strip(),))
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

    @staticmethod
    def bump_session_version(user_id_or_uid: Any) -> int:
        """Increment user's session_version to instantly force logout across all logged-in devices."""
        db = get_db()
        cursor = db.cursor()
        val_str = str(user_id_or_uid).strip()
        if val_str.isdigit() and len(val_str) == 10:
            cursor.execute("UPDATE users SET session_version = COALESCE(session_version, 1) + 1 WHERE uid = ?;", (val_str,))
            cursor.execute("SELECT session_version FROM users WHERE uid = ?;", (val_str,))
        else:
            cursor.execute("UPDATE users SET session_version = COALESCE(session_version, 1) + 1 WHERE id = ?;", (int(val_str),))
            cursor.execute("SELECT session_version FROM users WHERE id = ?;", (int(val_str),))
        row = cursor.fetchone()
        db.commit()
        return row[0] if row else 1

    @staticmethod
    def direct_override(uid: str, overrides: Dict[str, Any]) -> Tuple[bool, str]:
        """Direct database overrides for internal metrics, subscriptions, and status."""
        user = UserModel.get_by_uid(uid)
        if not user:
            return False, f"User not found with 10-digit UID '{uid}'."
        allowed_fields = {
            "subscription_plan": str,
            "is_active": int,
            "is_subscribed": int,
            "name": str,
            "email": str,
            "phone": str,
            "gender": str
        }
        updates = []
        params = []
        for key, val in overrides.items():
            if key in allowed_fields:
                updates.append(f"{key} = ?")
                params.append(allowed_fields[key](val))
        if not updates:
            return False, "No valid override parameters provided."
        updates.append("updated_at = CURRENT_TIMESTAMP")
        params.append(user["id"])
        sql = f"UPDATE users SET {', '.join(updates)} WHERE id = ?;"
        db = get_db()
        cursor = db.cursor()
        cursor.execute(sql, tuple(params))
        db.commit()
        return True, f"Successfully applied database overrides to UID {uid}."
