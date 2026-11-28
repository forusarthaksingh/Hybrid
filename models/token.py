"""
Authentication token data-access model for SQLite.
Handles creation, validation, peek inspection, and one-time consumption of
password reset tokens and magic direct-login links with strict 15-minute expiration.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, Tuple
from database.connection import get_db
from models.user import UserModel


def _parse_utc_timestamp(ts_val) -> datetime:
    """Parse SQLite timestamp string or datetime object into a UTC datetime."""
    if isinstance(ts_val, datetime):
        if ts_val.tzinfo is None:
            return ts_val.replace(tzinfo=timezone.utc)
        return ts_val.astimezone(timezone.utc)

    str_val = str(ts_val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(str_val, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(str_val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


class AuthTokenModel:
    """Data-access and verification for password reset and one-time magic login tokens."""

    @staticmethod
    def create_token(user_id: int, token_type: str, duration_minutes: int = 15) -> str:
        """
        Generate a secure cryptographically random token, store its SHA-256 hash in the database,
        and return the raw unhashed token string to be sent via email.
        """
        if token_type not in ("password_reset", "magic_login"):
            raise ValueError(f"Invalid token type: {token_type}")

        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

        now_utc = datetime.now(timezone.utc)
        expires_at_dt = now_utc + timedelta(minutes=duration_minutes)
        expires_at_str = expires_at_dt.strftime("%Y-%m-%d %H:%M:%S")

        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            INSERT INTO auth_tokens (user_id, token_hash, token_type, expires_at)
            VALUES (?, ?, ?, ?);
            """,
            (user_id, token_hash, token_type, expires_at_str)
        )
        db.commit()
        return raw_token

    @classmethod
    def generate_token(cls, user_id: int, purpose: str = "password_reset", expiry_hours: int = 2) -> str:
        """
        Alias for create_token for compatibility with mobile and API consumers.
        Converts expiry_hours to duration_minutes.
        """
        return cls.create_token(user_id=user_id, token_type=purpose, duration_minutes=int(expiry_hours * 60))

    @staticmethod
    def verify_token_peek(raw_token: str, token_type: str) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """
        Inspect token validity without marking it as consumed.
        Used for GET requests to verify links before rendering reset form.
        """
        if not raw_token or not raw_token.strip():
            return False, "Missing or empty authentication token.", None

        token_hash = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, user_id, token_hash, token_type, expires_at, used_at, created_at
            FROM auth_tokens
            WHERE token_hash = ? AND token_type = ?;
            """,
            (token_hash, token_type)
        )
        token_row = cursor.fetchone()
        if not token_row:
            return False, "This link is invalid or does not exist. Please request a new one.", None

        token_data = dict(token_row)

        # Check if already consumed
        if token_data.get("used_at"):
            return False, "This link has already been used and has expired. Please request a new one.", None

        # Check 15-minute expiration
        expires_dt = _parse_utc_timestamp(token_data["expires_at"])
        now_utc = datetime.now(timezone.utc)
        if now_utc > expires_dt:
            return False, "This link has expired (15-minute validity period passed). Please request a new one.", None

        # Check target user
        user = UserModel.get_by_id(token_data["user_id"])
        if not user:
            return False, "The user account associated with this link was not found.", None

        if user.get("is_active", 1) == 0:
            return False, "This account has been deactivated. Please contact an administrator.", None

        token_data["user"] = user
        return True, "Token is valid.", token_data

    @classmethod
    def verify_and_consume_token(cls, raw_token: str, token_type: str) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """
        Verify token validity and immediately mark it as consumed (used_at = CURRENT_TIMESTAMP).
        Ensures strict one-time usage for magic login and password reset links.
        """
        valid, msg, token_data = cls.verify_token_peek(raw_token, token_type)
        if not valid or not token_data:
            return False, msg, None

        token_id = token_data["id"]
        db = get_db()
        cursor = db.cursor()
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            "UPDATE auth_tokens SET used_at = ? WHERE id = ?;",
            (now_str, token_id)
        )
        db.commit()

        return True, "Token validated and consumed successfully.", token_data.get("user")

    @staticmethod
    def invalidate_user_tokens(user_id: int, token_type: Optional[str] = None) -> int:
        """Invalidate all pending tokens for a user (e.g. after password change)."""
        db = get_db()
        cursor = db.cursor()
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        if token_type:
            cursor.execute(
                "UPDATE auth_tokens SET used_at = ? WHERE user_id = ? AND token_type = ? AND used_at IS NULL;",
                (now_str, user_id, token_type)
            )
        else:
            cursor.execute(
                "UPDATE auth_tokens SET used_at = ? WHERE user_id = ? AND used_at IS NULL;",
                (now_str, user_id)
            )
        db.commit()
        return cursor.rowcount
