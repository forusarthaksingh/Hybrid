"""
Security utilities for Hybrid Music Listener.
Handles password hashing, session CSRF tokens, safe file path resolution, and HTTP security headers.
"""

import hmac
import uuid
import secrets
import re
from pathlib import Path
from typing import Optional
from flask import session, request, Response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename


def hash_password(password: str) -> str:
    """Hash a plaintext password using Werkzeug's secure hashing algorithm."""
    return generate_password_hash(password, method="scrypt")


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against a stored hash."""
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)


def generate_csrf_token() -> str:
    """Generate and store a cryptographically secure CSRF token in the session."""
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)
    return session["_csrf_token"]


def validate_csrf_token(token: Optional[str]) -> bool:
    """
    Validate a provided CSRF token against the token in the current session
    using constant-time comparison to prevent timing attacks.
    """
    session_token = session.get("_csrf_token")
    if not session_token or not token:
        return False
    return hmac.compare_digest(str(session_token), str(token))


def generate_safe_filename(original_filename: str) -> str:
    """
    Generate an unguessable, collision-free, path-traversal-safe filename
    while preserving the original safe extension.
    Example: 8f7d2a1c_4b1a8f9c_mysong.mp3
    """
    clean_name = secure_filename(original_filename)
    stem = Path(clean_name).stem[:30]  # Limit original name portion
    # Remove any non-alphanumeric characters except hyphens and underscores
    stem = re.sub(r"[^\w\-]", "", stem)
    if not stem:
        stem = "audio"

    ext = Path(clean_name).suffix.lower()
    random_prefix = f"{uuid.uuid4().hex[:8]}_{secrets.token_hex(4)}"
    return f"{random_prefix}_{stem}{ext}"


def is_safe_path(base_dir: Path, file_path: Path) -> bool:
    """
    Verify that file_path resolves strictly within base_dir.
    Prevents directory and path traversal attacks.
    """
    try:
        resolved_base = base_dir.resolve()
        resolved_file = file_path.resolve()
        return resolved_file.is_relative_to(resolved_base)
    except (ValueError, RuntimeError):
        return False


def sanitize_text(text: Optional[str], max_length: int = 255) -> str:
    """Clean and constrain user-provided text inputs."""
    if not text:
        return ""
    # Strip leading/trailing whitespace and control characters
    cleaned = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", text.strip())
    return cleaned[:max_length]


def apply_security_headers(response: Response) -> Response:
    """Apply modern HTTP security headers to all outbound responses."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    
    # Content Security Policy allowing Google Fonts and self assets
    csp = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: blob:; "
        "media-src 'self' blob:; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    )
    response.headers["Content-Security-Policy"] = csp
    return response
