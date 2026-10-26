"""
Tests for authentication, registration, login, logout, and database initialization.
"""

from database.connection import get_db
from models.user import UserModel
from utils.security import verify_password


def test_database_creation_and_schema(app_instance):
    """Test that SQLite database, tables, indexes, and initial admin are automatically created."""
    with app_instance.app_context():
        db = get_db()
        cursor = db.cursor()

        # Verify tables exist
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [row["name"] for row in cursor.fetchall()]
        assert "users" in tables
        assert "playlists" in tables
        assert "songs" in tables
        assert "playlist_songs" in tables

        # Verify admin was created automatically
        admin = UserModel.get_by_username("testadmin")
        assert admin is not None
        assert admin["is_admin"] == 1
        assert verify_password(admin["password_hash"], "AdminPass123!Safe")


def test_signup_success(client, app_instance):
    """Test registering a new user with valid credentials."""
    response = client.post(
        "/signup",
        data={
            "username": "newlistener",
            "email": "listener@example.com",
            "password": "Password123!Secure",
            "password_confirm": "Password123!Secure"
        },
        follow_redirects=True
    )
    assert response.status_code == 200

    with app_instance.app_context():
        user = UserModel.get_by_username("newlistener")
        assert user is not None
        assert user["email"] == "listener@example.com"
        assert user["is_admin"] == 0
        assert verify_password(user["password_hash"], "Password123!Secure")


def test_duplicate_signup(client, auth_user):
    """Test that duplicate usernames and emails are rejected."""
    # Attempt duplicate username
    res1 = client.post(
        "/signup",
        data={
            "username": auth_user["username"],
            "email": "different@example.com",
            "password": "Password123!Secure",
            "password_confirm": "Password123!Secure"
        }
    )
    assert res1.status_code == 400
    assert b"already registered" in res1.data

    # Attempt duplicate email
    res2 = client.post(
        "/signup",
        data={
            "username": "uniqueuser99",
            "email": auth_user["email"],
            "password": "Password123!Secure",
            "password_confirm": "Password123!Secure"
        }
    )
    assert res2.status_code == 400
    assert b"already exists" in res2.data


def test_signup_validation_failures(client):
    """Test signup rejection on invalid inputs (password mismatch, weak password, invalid email)."""
    # Password mismatch
    r1 = client.post(
        "/signup",
        data={
            "username": "testuser1",
            "email": "test1@example.com",
            "password": "Password123!Safe",
            "password_confirm": "DifferentPassword123!Safe"
        }
    )
    assert r1.status_code == 400
    assert b"Passwords do not match" in r1.data

    # Weak password (too short)
    r2 = client.post(
        "/signup",
        data={
            "username": "testuser2",
            "email": "test2@example.com",
            "password": "short",
            "password_confirm": "short"
        }
    )
    assert r2.status_code == 400

    # Invalid email
    r3 = client.post(
        "/signup",
        data={
            "username": "testuser3",
            "email": "not-an-email",
            "password": "Password123!Safe",
            "password_confirm": "Password123!Safe"
        }
    )
    assert r3.status_code == 400


def test_login_success_with_username_and_email(client, auth_user):
    """Test logging in via username and via email."""
    # Login via username
    r1 = client.post(
        "/login",
        data={
            "identifier": auth_user["username"],
            "password": auth_user["password"]
        },
        follow_redirects=True
    )
    assert r1.status_code == 200
    assert b"Welcome back" in r1.data

    # Logout
    client.get("/logout", follow_redirects=True)

    # Login via email
    r2 = client.post(
        "/login",
        data={
            "identifier": auth_user["email"],
            "password": auth_user["password"]
        },
        follow_redirects=True
    )
    assert r2.status_code == 200
    assert b"Welcome back" in r2.data


def test_invalid_login(client, auth_user):
    """Test login failure on incorrect password or non-existent user."""
    # Wrong password
    r1 = client.post(
        "/login",
        data={
            "identifier": auth_user["username"],
            "password": "WrongPassword999!"
        }
    )
    assert r1.status_code == 400
    assert b"Invalid username/email or password" in r1.data

    # Non-existent user
    r2 = client.post(
        "/login",
        data={
            "identifier": "nonexistent_user",
            "password": "Password123!Safe"
        }
    )
    assert r2.status_code == 400


def test_logout(auth_client):
    """Test user logout clears session."""
    response = auth_client.get("/logout", follow_redirects=True)
    assert response.status_code == 200
    assert b"signed out" in response.data

    # Protected page should now redirect to login
    r2 = auth_client.get("/", follow_redirects=False)
    assert r2.status_code == 302
    assert "/login" in r2.headers["Location"]


def test_authentication_protection(client):
    """Verify that unauthenticated requests to protected endpoints are blocked and redirected."""
    endpoints = ["/", "/songs", "/playlists", "/upload", "/import-url"]
    for ep in endpoints:
        resp = client.get(ep, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]
