"""
Configuration module for Hybrid Music Listener application.
Loads and validates environment variables.
"""

import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

import sys

# Base directory of the application
if getattr(sys, "frozen", False):
    # Running in a PyInstaller bundle
    BASE_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    # Running from source
    BASE_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = BASE_DIR

# Load .env file from the base directory if present
env_path = BASE_DIR / '.env'
if env_path.exists():
    load_dotenv(dotenv_path=env_path)


class Config:
    """Base configuration settings."""

    BASE_DIR: Path = BASE_DIR
    BUNDLE_DIR: Path = BUNDLE_DIR
    APP_NAME: str = os.getenv("APP_NAME", "Hybrid")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "hybrid-fallback-secret-key-change-in-production")
    FLASK_ENV: str = os.getenv("FLASK_ENV", "production")
    DEBUG: bool = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

    # Database Configuration
    DATABASE_PATH: Path = BASE_DIR / os.getenv("DATABASE_PATH", "database/music.db")

    # File Uploads Configuration
    UPLOAD_FOLDER: Path = BASE_DIR / os.getenv("UPLOAD_FOLDER", "uploads/audio")
    COVERS_FOLDER: Path = BASE_DIR / os.getenv("COVERS_FOLDER", "uploads/covers")
    MAX_CONTENT_LENGTH: int = int(os.getenv("MAX_CONTENT_LENGTH", 524288000))  # 500MB default request size
    DEFAULT_STORAGE_LIMIT_BYTES: int = int(os.getenv("DEFAULT_STORAGE_LIMIT_BYTES", 524288000))  # 500MB account quota for free listeners

    ALLOWED_AUDIO_EXTENSIONS: set = {
        "mp3", "wav", "flac", "m4a", "aac", "ogg", "opus", "webm"
    }

    # Initial Admin Setup Credentials
    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "").strip()
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "").strip()
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "").strip()

    # Session and Cookie Security
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE: bool = os.getenv("SESSION_COOKIE_SECURE", "False").lower() in ("true", "1", "yes")
    PERMANENT_SESSION_LIFETIME: timedelta = timedelta(
        days=int(os.getenv("PERMANENT_SESSION_LIFETIME_DAYS", 7))
    )

    # Rate Limiting
    RATELIMIT_ENABLED: bool = os.getenv("RATELIMIT_ENABLED", "True").lower() in ("true", "1", "yes")
    LOGIN_RATE_LIMIT_ATTEMPTS: int = int(os.getenv("LOGIN_RATE_LIMIT_ATTEMPTS", 5))
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300))

    # yt-dlp Settings
    YTDLP_MAX_FILESIZE: int = 52428800  # 50MB audio limit for remote downloads
    YTDLP_TIMEOUT_SECONDS: int = 120    # 2 minutes timeout


class TestConfig(Config):
    """Configuration for testing with in-memory or temporary database."""
    TESTING: bool = True
    DEBUG: bool = True
    RATELIMIT_ENABLED: bool = False
    SESSION_COOKIE_SECURE: bool = False
    WTF_CSRF_ENABLED: bool = False
