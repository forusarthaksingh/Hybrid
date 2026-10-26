"""
Authentication service handling user registration, authentication,
rate-limiting/brute-force defense, and secure session establishment.
"""

import time
import logging
from typing import Tuple, Optional, Dict, Any
from flask import session, current_app
from models.user import UserModel
from utils.security import hash_password, verify_password, generate_csrf_token
from utils.validators import validate_username, validate_email, validate_password

logger = logging.getLogger("hybrid.auth")

# In-memory store for rate limiting failed login attempts: { "key": [timestamp1, timestamp2, ...] }
_failed_attempts: Dict[str, list] = {}


class AuthService:
    """Business logic for user credentials and session management."""

    @staticmethod
    def _is_rate_limited(client_ip: str, identifier: str) -> bool:
        """Check if client IP or identifier has exceeded failed attempts threshold."""
        if not current_app.config.get("RATELIMIT_ENABLED", True):
            return False

        max_attempts = current_app.config.get("LOGIN_RATE_LIMIT_ATTEMPTS", 5)
        window = current_app.config.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)
        now = time.time()
        key = f"{client_ip}:{identifier.lower()}"

        attempts = _failed_attempts.get(key, [])
        # Filter out timestamps older than the window
        valid_attempts = [ts for ts in attempts if now - ts < window]
        _failed_attempts[key] = valid_attempts

        return len(valid_attempts) >= max_attempts

    @staticmethod
    def _record_failed_attempt(client_ip: str, identifier: str) -> None:
        """Record a failed login attempt for rate limiting."""
        key = f"{client_ip}:{identifier.lower()}"
        now = time.time()
        if key not in _failed_attempts:
            _failed_attempts[key] = []
        _failed_attempts[key].append(now)

    @staticmethod
    def _clear_failed_attempts(client_ip: str, identifier: str) -> None:
        """Reset failed attempts on successful login."""
        key = f"{client_ip}:{identifier.lower()}"
        _failed_attempts.pop(key, None)

    @classmethod
    def register_user(
        cls,
        username: str,
        email: str,
        password: str,
        password_confirm: str
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """Validate input and register a new user account."""
        valid_u, err_u = validate_username(username)
        if not valid_u:
            return False, err_u, None

        valid_e, err_e = validate_email(email)
        if not valid_e:
            return False, err_e, None

        if password != password_confirm:
            return False, "Passwords do not match.", None

        valid_p, err_p = validate_password(password)
        if not valid_p:
            return False, err_p, None

        if UserModel.is_username_taken(username):
            return False, "This username is already registered.", None

        if UserModel.is_email_taken(email):
            return False, "An account with this email address already exists.", None

        pwd_hash = hash_password(password)
        user_id = UserModel.create(
            username=username,
            email=email,
            password_hash=pwd_hash,
            is_admin=False
        )

        user = UserModel.get_by_id(user_id)
        logger.info(f"New user registered: '{username}' (ID: {user_id})")
        return True, "Account registered successfully.", user

    @classmethod
    def authenticate_user(
        cls,
        identifier: str,
        password: str,
        client_ip: str = "unknown"
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """Authenticate user credentials with brute-force mitigation."""
        if not identifier or not password:
            return False, "Please provide your username/email and password.", None

        if cls._is_rate_limited(client_ip, identifier):
            logger.warning(f"Rate limit triggered for login from {client_ip} / {identifier}")
            return False, "Too many failed attempts. Please wait 5 minutes before trying again.", None

        user = UserModel.get_by_username_or_email(identifier)
        if not user or not verify_password(user["password_hash"], password):
            cls._record_failed_attempt(client_ip, identifier)
            logger.warning(f"Failed login attempt for identifier '{identifier}' from {client_ip}")
            return False, "Invalid username/email or password.", None

        cls._clear_failed_attempts(client_ip, identifier)
        logger.info(f"User '{user['username']}' logged in successfully from {client_ip}")
        return True, "Authenticated successfully.", user

    @classmethod
    def establish_session(cls, user: Dict[str, Any], remember_me: bool = False) -> None:
        """Safely initialize session after successful authentication."""
        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["is_admin"] = bool(user.get("is_admin", 0))
        session["is_subscribed"] = bool(user.get("is_subscribed", 0))
        session.permanent = bool(remember_me)
        # Generate new CSRF token for the authenticated session
        generate_csrf_token()

    @classmethod
    def logout(cls) -> None:
        """Clear user session."""
        username = session.get("username", "unknown")
        session.clear()
        logger.info(f"User '{username}' logged out.")
