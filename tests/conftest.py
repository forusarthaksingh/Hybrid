"""
Pytest configuration and shared test fixtures.
Sets up an isolated temporary SQLite database and test client for each test session.
"""

import os
import tempfile
import pytest
from pathlib import Path
from app import create_app
from config import TestConfig
from database.connection import get_db, init_database
from models.user import UserModel
from utils.security import hash_password


@pytest.fixture(scope="function")
def app_instance():
    """Create a new Flask app instance configured with a temporary SQLite database and upload folder."""
    temp_dir = tempfile.TemporaryDirectory()
    temp_path = Path(temp_dir.name)

    db_path = temp_path / "test_music.db"
    upload_audio = temp_path / "uploads" / "audio"
    upload_covers = temp_path / "uploads" / "covers"

    class RuntimeTestConfig(TestConfig):
        DATABASE_PATH = db_path
        UPLOAD_FOLDER = upload_audio
        COVERS_FOLDER = upload_covers
        ADMIN_USERNAME = "testadmin"
        ADMIN_EMAIL = "testadmin@hybrid.local"
        ADMIN_PASSWORD = "AdminPass123!Safe"
        RATELIMIT_ENABLED = False
        WTF_CSRF_ENABLED = False  # Allows standard test calls unless explicitly testing CSRF

    app = create_app(RuntimeTestConfig)

    yield app

    # Cleanup temporary directory safely on Windows
    try:
        temp_dir.cleanup()
    except Exception:
        pass


@pytest.fixture(scope="function")
def client(app_instance):
    """A test client for the app."""
    return app_instance.test_client()


@pytest.fixture(scope="function")
def auth_user(app_instance):
    """Creates a regular test user and returns their credentials and record."""
    with app_instance.app_context():
        pwd_hash = hash_password("UserPass123!Secure")
        user_id = UserModel.create(
            username="regularuser",
            email="user@example.com",
            password_hash=pwd_hash,
            is_admin=False
        )
        user = UserModel.get_by_id(user_id)
        return {
            "id": user_id,
            "username": "regularuser",
            "email": "user@example.com",
            "password": "UserPass123!Secure",
            "user": user
        }


@pytest.fixture(scope="function")
def auth_client(app_instance, auth_user):
    """Test client logged in as the regular test user."""
    test_client = app_instance.test_client()
    with test_client.session_transaction() as sess:
        sess["user_id"] = auth_user["id"]
        sess["username"] = auth_user["username"]
        sess["is_admin"] = False
        sess["is_subscribed"] = False
        sess["_csrf_token"] = "test-csrf-token-12345"
    return test_client


@pytest.fixture(scope="function")
def admin_client(app_instance):
    """Test client logged in as the initial admin user."""
    with app_instance.app_context():
        admin_user = UserModel.get_by_username("testadmin")
        assert admin_user is not None

    test_client = app_instance.test_client()
    with test_client.session_transaction() as sess:
        sess["user_id"] = admin_user["id"]
        sess["username"] = admin_user["username"]
        sess["is_admin"] = True
        sess["is_subscribed"] = False
        sess["_csrf_token"] = "test-admin-csrf-token"
    return test_client
