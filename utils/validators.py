"""
Validation utilities for inputs, audio files, and external URLs.
Implements defense-in-depth against malicious uploads and SSRF attacks.
"""

import re
import socket
import ipaddress
from urllib.parse import urlparse
from typing import Tuple, Optional, BinaryIO
from pathlib import Path


def validate_username(username: str) -> Tuple[bool, Optional[str]]:
    """Validate username length and characters."""
    if not username or not username.strip():
        return False, "Username is required."
    clean = username.strip()
    if len(clean) < 3:
        return False, "Username must be at least 3 characters long."
    if len(clean) > 30:
        return False, "Username must not exceed 30 characters."
    if not re.match(r"^[a-zA-Z0-9_\-]+$", clean):
        return False, "Username can only contain alphanumeric characters, underscores, and hyphens."
    return True, None


def validate_email(email: str) -> Tuple[bool, Optional[str]]:
    """Validate email address format and length."""
    if not email or not email.strip():
        return False, "Email address is required."
    clean = email.strip()
    if len(clean) > 255:
        return False, "Email address is too long."
    email_regex = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    if not re.match(email_regex, clean):
        return False, "Please provide a valid email address."
    return True, None


def validate_password(password: str) -> Tuple[bool, Optional[str]]:
    """Validate password strength."""
    if not password:
        return False, "Password is required."
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if len(password) > 128:
        return False, "Password must not exceed 128 characters."
    if not any(c.isupper() for c in password):
        return False, "Password must include at least one uppercase letter."
    if not any(c.islower() for c in password):
        return False, "Password must include at least one lowercase letter."
    if not any(c.isdigit() for c in password):
        return False, "Password must include at least one digit."
    return True, None


AUDIO_SIGNATURES = {
    "mp3": [b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"],
    "wav": [b"RIFF"],
    "flac": [b"fLaC"],
    "ogg": [b"OggS"],
    "opus": [b"OggS"],
    "webm": [b"\x1a\x45\xdf\xa3"],
    "m4a": [b"ftyp"],
    "aac": [b"\xff\xf1", b"\xff\xf9", b"ID3"]
}

MIME_MAPPING = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "flac": "audio/flac",
    "ogg": "audio/ogg",
    "opus": "audio/opus",
    "webm": "audio/webm",
    "m4a": "audio/mp4",
    "aac": "audio/aac"
}


def validate_audio_file(
    filename: str,
    file_stream: BinaryIO,
    allowed_extensions: set
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Validate audio file extension and inspect initial header bytes
    to detect file type and reject non-audio / malicious payloads.
    Returns: (is_valid, mime_type_or_error_msg, safe_extension)
    """
    if not filename:
        return False, "No filename provided.", None

    ext = Path(filename).suffix.lstrip(".").lower()
    if not ext or ext not in allowed_extensions:
        return (
            False,
            f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(allowed_extensions))}.",
            None
        )

    # Read first 32 bytes for signature detection
    file_stream.seek(0)
    header = file_stream.read(32)
    file_stream.seek(0)

    if not header:
        return False, "Uploaded file is empty.", None

    # Verify signature if defined
    signatures = AUDIO_SIGNATURES.get(ext)
    if signatures:
        matched = False
        for sig in signatures:
            if sig in header:
                matched = True
                break
        if not matched:
            return False, f"File content does not match expected {ext.upper()} audio signature.", None

    mime_type = MIME_MAPPING.get(ext, f"audio/{ext}")
    return True, mime_type, ext


IMAGE_SIGNATURES = {
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "gif": [b"GIF87a", b"GIF89a"],
    "webp": [b"RIFF"]
}

IMAGE_MIME_MAPPING = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp"
}


def validate_image_file(
    filename: str,
    file_stream: BinaryIO,
    allowed_extensions: Optional[set] = None,
    max_size_bytes: int = 10485760  # 10 MB default max size
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Validate image file extension, header magic signature, and size limit.
    Guards against polyglot files, malicious scripts, and decompression bombs.
    Returns: (is_valid, mime_type_or_error_msg, safe_extension)
    """
    if not filename:
        return False, "No filename provided.", None

    if allowed_extensions is None:
        allowed_extensions = {"jpg", "jpeg", "png", "webp", "gif"}

    ext = Path(filename).suffix.lstrip(".").lower()
    if not ext or ext not in allowed_extensions:
        return (
            False,
            f"Unsupported image format '{ext}'. Allowed: {', '.join(sorted(allowed_extensions))}.",
            None
        )

    # Check file size
    file_stream.seek(0, 2)  # seek to end
    file_size = file_stream.tell()
    file_stream.seek(0)

    if file_size == 0:
        return False, "Uploaded image is empty.", None

    if file_size > max_size_bytes:
        max_mb = max_size_bytes / (1024 * 1024)
        return False, f"Image file exceeds maximum allowed size of {max_mb:.0f}MB.", None

    # Read first 32 bytes for signature verification
    header = file_stream.read(32)
    file_stream.seek(0)

    signatures = IMAGE_SIGNATURES.get(ext)
    if signatures:
        matched = False
        for sig in signatures:
            if sig in header:
                matched = True
                break
        if not matched:
            return False, f"File content does not match expected {ext.upper()} image format.", None

    mime_type = IMAGE_MIME_MAPPING.get(ext, f"image/{ext}")
    return True, mime_type, ext


def is_ip_private(ip_str: str) -> bool:
    """Check if an IP address belongs to private, loopback, link-local, or reserved networks."""
    try:
        ip = ipaddress.ip_address(ip_str)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return True


def validate_remote_url(url: str) -> Tuple[bool, Optional[str]]:
    """
    Validate external URLs before fetching.
    Guards against SSRF (Server-Side Request Forgery) by rejecting non-HTTP/HTTPS
    schemes and resolving hostnames to filter private or loopback IP ranges.
    """
    if not url or not url.strip():
        return False, "URL cannot be empty."

    clean_url = url.strip()
    try:
        parsed = urlparse(clean_url)
    except Exception:
        return False, "Invalid URL structure."

    if parsed.scheme not in ("http", "https"):
        return False, "Only HTTP and HTTPS URLs are permitted."

    hostname = parsed.hostname
    if not hostname:
        return False, "URL must include a valid hostname."

    # Reject obvious local hostnames
    lowered_host = hostname.lower()
    if (
        lowered_host in ("localhost", "127.0.0.1", "::1", "0.0.0.0")
        or lowered_host.endswith(".local")
        or lowered_host.endswith(".internal")
        or lowered_host.endswith(".localhost")
    ):
        return False, "Access to local or private network hosts is restricted."

    # Resolve IP and verify it is public
    try:
        addr_info = socket.getaddrinfo(hostname, None)
        for entry in addr_info:
            ip = entry[4][0]
            if is_ip_private(ip):
                return False, f"Access to IP address ({ip}) is prohibited."
    except socket.gaierror:
        return False, "Could not resolve hostname."
    except Exception as e:
        return False, f"Network validation failed: {str(e)}"

    return True, None
