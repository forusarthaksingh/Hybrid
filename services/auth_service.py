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

# In-memory stores for rate limiting
# { "key": [timestamp1, timestamp2, ...] }
_failed_login_attempts: Dict[str, list] = {}
_signup_attempts: Dict[str, list] = {}
_password_reset_attempts: Dict[str, list] = {}


class AuthService:
    """Business logic for user credentials, rate-limiting, and session management."""

    @classmethod
    def _is_rate_limited(cls, client_ip: str, identifier: str) -> bool:
        """
        Multi-vector brute-force check:
        1. Pair check: Client IP + Identifier (max LOGIN_RATE_LIMIT_ATTEMPTS, default 5)
        2. Account check: Identifier alone across any IP (max 5)
        3. IP check: Client IP alone across any user (max 20 to prevent spray attacks)
        """
        if not current_app.config.get("RATELIMIT_ENABLED", True):
            return False

        max_attempts = current_app.config.get("LOGIN_RATE_LIMIT_ATTEMPTS", 5)
        window = current_app.config.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)
        now = time.time()
        ident_clean = identifier.strip().lower()

        # Clean old attempts and check pair
        key_pair = f"pair:{client_ip}:{ident_clean}"
        attempts_pair = [ts for ts in _failed_login_attempts.get(key_pair, []) if now - ts < window]
        _failed_login_attempts[key_pair] = attempts_pair
        if len(attempts_pair) >= max_attempts:
            return True

        # Clean and check identifier
        key_user = f"user:{ident_clean}"
        attempts_user = [ts for ts in _failed_login_attempts.get(key_user, []) if now - ts < window]
        _failed_login_attempts[key_user] = attempts_user
        if len(attempts_user) >= max_attempts:
            return True

        # Clean and check IP (max 20)
        key_ip = f"ip:{client_ip}"
        attempts_ip = [ts for ts in _failed_login_attempts.get(key_ip, []) if now - ts < window]
        _failed_login_attempts[key_ip] = attempts_ip
        if len(attempts_ip) >= max(max_attempts * 4, 20):
            return True

        return False

    @classmethod
    def _record_failed_attempt(cls, client_ip: str, identifier: str) -> None:
        """Record a failed login attempt across pair, identifier, and IP keys."""
        ident_clean = identifier.strip().lower()
        now = time.time()
        for k in (f"pair:{client_ip}:{ident_clean}", f"user:{ident_clean}", f"ip:{client_ip}"):
            if k not in _failed_login_attempts:
                _failed_login_attempts[k] = []
            _failed_login_attempts[k].append(now)

    @classmethod
    def _clear_failed_attempts(cls, client_ip: str, identifier: str) -> None:
        """Reset failed attempts on successful login."""
        ident_clean = identifier.strip().lower()
        _failed_login_attempts.pop(f"pair:{client_ip}:{ident_clean}", None)
        _failed_login_attempts.pop(f"user:{ident_clean}", None)

    @classmethod
    def is_signup_rate_limited(cls, client_ip: str) -> bool:
        """Guard against automated bot account creation spam (max 5 per 15 minutes per IP)."""
        if not current_app.config.get("RATELIMIT_ENABLED", True):
            return False
        now = time.time()
        window = 900  # 15 minutes
        key = f"signup:{client_ip}"
        attempts = [ts for ts in _signup_attempts.get(key, []) if now - ts < window]
        _signup_attempts[key] = attempts
        return len(attempts) >= 5

    @classmethod
    def record_signup_attempt(cls, client_ip: str) -> None:
        """Record registration event for IP rate limiting."""
        key = f"signup:{client_ip}"
        now = time.time()
        if key not in _signup_attempts:
            _signup_attempts[key] = []
        _signup_attempts[key].append(now)

    @classmethod
    def is_password_reset_rate_limited(cls, client_ip: str, identifier: str) -> bool:
        """Guard against email flooding & enumeration on forgot-password (max 5/IP, 3/user per 15 mins)."""
        if not current_app.config.get("RATELIMIT_ENABLED", True):
            return False
        now = time.time()
        window = 900  # 15 minutes
        ident_clean = identifier.strip().lower()

        # Check IP
        key_ip = f"pw_ip:{client_ip}"
        attempts_ip = [ts for ts in _password_reset_attempts.get(key_ip, []) if now - ts < window]
        _password_reset_attempts[key_ip] = attempts_ip
        if len(attempts_ip) >= 5:
            return True

        # Check identifier
        if ident_clean:
            key_user = f"pw_user:{ident_clean}"
            attempts_user = [ts for ts in _password_reset_attempts.get(key_user, []) if now - ts < window]
            _password_reset_attempts[key_user] = attempts_user
            if len(attempts_user) >= 3:
                return True

        return False

    @classmethod
    def record_password_reset_attempt(cls, client_ip: str, identifier: str) -> None:
        """Record password reset dispatch for rate limiting."""
        ident_clean = identifier.strip().lower()
        now = time.time()
        for k in (f"pw_ip:{client_ip}", f"pw_user:{ident_clean}"):
            if k not in _password_reset_attempts:
                _password_reset_attempts[k] = []
            _password_reset_attempts[k].append(now)

    @classmethod
    def register_user(
        cls,
        username: str,
        email: str,
        password: str,
        password_confirm: str,
        name: str = "",
        phone: str = "",
        gender: str = "",
        profile_photo: str = ""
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
            name=name,
            phone=phone,
            gender=gender,
            profile_photo=profile_photo,
            subscription_plan="free",
            is_admin=False,
            is_subscribed=False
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

        if user.get("is_active", 1) == 0:
            logger.warning(f"Login denied for deactivated user '{user['username']}' (UID: {user.get('uid')}) from {client_ip}")
            return False, "This account has been deactivated. Please contact an administrator.", None

        cls._clear_failed_attempts(client_ip, identifier)
        logger.info(f"User '{user['username']}' (UID: {user.get('uid')}) logged in successfully from {client_ip}")
        return True, "Authenticated successfully.", user

    @classmethod
    def establish_session(cls, user: Dict[str, Any], remember_me: bool = False) -> None:
        """Safely initialize session after successful authentication."""
        session.clear()
        session["user_id"] = user["id"]
        session["uid"] = user.get("uid", "")
        session["username"] = user["username"]
        session["name"] = user.get("name", "")
        session["profile_photo"] = user.get("profile_photo", "")
        session["subscription_plan"] = user.get("subscription_plan", "free")
        session["is_admin"] = bool(user.get("is_admin", 0))
        session["is_subscribed"] = bool(user.get("is_subscribed", 0))
        session["is_active"] = bool(user.get("is_active", 1))
        session["session_version"] = user.get("session_version", 1)
        session.permanent = bool(remember_me)
        # Generate new CSRF token for the authenticated session
        generate_csrf_token()

    @classmethod
    def logout(cls) -> None:
        """Clear user session."""
        username = session.get("username", "unknown")
        session.clear()
        logger.info(f"User '{username}' logged out.")
