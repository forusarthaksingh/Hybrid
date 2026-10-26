"""
Tests for CSRF protection, Path Traversal defense, SSRF filtering, and Security Headers.
"""

from pathlib import Path
from utils.security import is_safe_path
from utils.validators import validate_remote_url


def test_csrf_protection_enforcement(client, app_instance):
    """Test that state-changing requests without valid CSRF tokens are rejected when CSRF is active."""
    app_instance.config["WTF_CSRF_ENABLED"] = True

    # 1. POST request without CSRF token
    res1 = client.post(
        "/signup",
        data={
            "username": "nocsrfuser",
            "email": "nocsrf@example.com",
            "password": "Password123!Safe",
            "password_confirm": "Password123!Safe"
        }
    )
    assert res1.status_code == 400

    # 2. POST with invalid token
    res2 = client.post(
        "/signup",
        data={
            "username": "badtokenuser",
            "email": "badtoken@example.com",
            "password": "Password123!Safe",
            "password_confirm": "Password123!Safe",
            "csrf_token": "fake-invalid-token"
        }
    )
    assert res2.status_code == 400

    # 3. POST with valid session CSRF token
    with client.session_transaction() as sess:
        sess["_csrf_token"] = "valid-secret-token"

    res3 = client.post(
        "/signup",
        data={
            "username": "goodtokenuser",
            "email": "goodtoken@example.com",
            "password": "Password123!Safe",
            "password_confirm": "Password123!Safe",
            "csrf_token": "valid-secret-token"
        },
        follow_redirects=True
    )
    assert res3.status_code == 200


def test_path_traversal_protection(tmp_path):
    """Test safe path checking to prevent directory and path traversal."""
    base_dir = tmp_path / "uploads" / "audio"
    base_dir.mkdir(parents=True)

    safe_file = base_dir / "valid_track.mp3"
    unsafe_file_parent = base_dir / ".." / "system.db"
    unsafe_root = Path("/etc/passwd")

    assert is_safe_path(base_dir, safe_file) is True
    assert is_safe_path(base_dir, unsafe_file_parent) is False
    assert is_safe_path(base_dir, unsafe_root) is False


def test_ssrf_url_validation():
    """Test SSRF rejection of localhost, private IP ranges, and non-HTTP schemes."""
    # Localhost
    ok, _ = validate_remote_url("http://localhost:5000/api")
    assert ok is False

    # Loopback IP
    ok, _ = validate_remote_url("http://127.0.0.1:8000/stream")
    assert ok is False

    # Private network (192.168.x)
    ok, _ = validate_remote_url("http://192.168.1.1/audio.mp3")
    assert ok is False

    # Private network (10.x)
    ok, _ = validate_remote_url("http://10.0.0.1/audio.mp3")
    assert ok is False

    # Invalid scheme (file://, gopher://, ftp://)
    ok, _ = validate_remote_url("file:///etc/passwd")
    assert ok is False
    ok, _ = validate_remote_url("gopher://evil.com")
    assert ok is False


def test_security_headers_present(client):
    """Verify that all responses carry required HTTP security headers."""
    response = client.get("/login")
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-XSS-Protection") == "1; mode=block"
    assert "Content-Security-Policy" in response.headers
