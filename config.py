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
    APP_NAME: str = os.getenv("APP_NAME", "Huma")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "huma-fallback-secret-key-change-in-production")
    FLASK_ENV: str = os.getenv("FLASK_ENV", "production")
    DEBUG: bool = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

    # Database Configuration
    DATABASE_PATH: Path = BASE_DIR / os.getenv("DATABASE_PATH", "database/music.db")

    # File Uploads Configuration
    UPLOAD_FOLDER: Path = BASE_DIR / os.getenv("UPLOAD_FOLDER", "uploads/audio")
    COVERS_FOLDER: Path = BASE_DIR / os.getenv("COVERS_FOLDER", "uploads/covers")
    AVATARS_FOLDER: Path = BASE_DIR / os.getenv("AVATARS_FOLDER", "uploads/avatars")
    MAX_CONTENT_LENGTH: int = int(os.getenv("MAX_CONTENT_LENGTH", 524288000))  # 500MB default request size
    DEFAULT_STORAGE_LIMIT_BYTES: int = int(os.getenv("DEFAULT_STORAGE_LIMIT_BYTES", 524288000))  # 500MB account quota for free listeners

    ALLOWED_AUDIO_EXTENSIONS: set = {
        "mp3", "wav", "flac", "m4a", "aac", "ogg", "opus", "webm"
    }
    ALLOWED_IMAGE_EXTENSIONS: set = {
        "jpg", "jpeg", "png", "webp", "gif"
    }

    # Initial Admin Setup Credentials
    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "").strip()
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "").strip()
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "").strip()

    # SSL / TLS HTTPS Configuration (mkcert local TLS certificate)
    SSL_CERT_FILE: str = os.getenv("SSL_CERT", "huma.com.pem").strip()
    SSL_KEY_FILE: str = os.getenv("SSL_KEY", "huma.com-key.pem").strip()
    SSL_CERT_PATH: Path = BASE_DIR / SSL_CERT_FILE
    SSL_KEY_PATH: Path = BASE_DIR / SSL_KEY_FILE
    SSL_ENABLED: bool = bool(
        os.getenv("SSL_ENABLED", "True").lower() in ("true", "1", "yes")
        and SSL_CERT_PATH.exists()
        and SSL_KEY_PATH.exists()
    )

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

    # Google OAuth 2.0 Credentials
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    GOOGLE_REDIRECT_URI: str = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    GOOGLE_REDIRECT_URIS: str = os.getenv("GOOGLE_REDIRECT_URIS", "").strip()

    # Discord OAuth 2.0 Credentials
    DISCORD_CLIENT_ID: str = os.getenv("DISCORD_CLIENT_ID", "").strip()
    DISCORD_CLIENT_SECRET: str = os.getenv("DISCORD_CLIENT_SECRET", "").strip()
    DISCORD_REDIRECT_URI: str = os.getenv("DISCORD_REDIRECT_URI", "").strip()
    DISCORD_REDIRECT_URIS: str = os.getenv("DISCORD_REDIRECT_URIS", "").strip()

    # SMTP Mail Server Configuration (Gmail)
    MAIL_SERVER: str = os.getenv("MAIL_SERVER", "smtp.gmail.com").strip()
    MAIL_PORT: int = int(os.getenv("MAIL_PORT", 587))
    MAIL_USE_TLS: bool = os.getenv("MAIL_USE_TLS", "True").lower() in ("true", "1", "yes")
    MAIL_USE_SSL: bool = os.getenv("MAIL_USE_SSL", "False").lower() in ("true", "1", "yes")
    MAIL_USERNAME: str = os.getenv("MAIL_USERNAME", "").strip()
    MAIL_PASSWORD: str = os.getenv("MAIL_PASSWORD", "").strip()
    MAIL_DEFAULT_SENDER: str = os.getenv("MAIL_DEFAULT_SENDER", "").strip()
    MAIL_TOKEN_EXPIRY_MINUTES: int = 15  # 15 minutes token lifetime

    # Public Base URL for email links (Password Reset & One-Time Magic Login)
    # Always keep domain "https://pheasant-unique-blowfish.ngrok-free.app" so links in emails work outside localhost
    APP_BASE_URL: str = os.getenv("APP_BASE_URL", "https://pheasant-unique-blowfish.ngrok-free.app").strip().rstrip("/")

    # Ngrok Tunnel Settings
    NGROK_AUTHTOKEN: str = os.getenv("NGROK_AUTHTOKEN", "").strip()
    NGROK_DOMAIN: str = os.getenv("NGROK_DOMAIN", "pheasant-unique-blowfish.ngrok-free.app").strip()

    # Free App Mode (100% Free - Unlimited cloud music & storage)
    FREE_APP_MODE: bool = os.getenv("FREE_APP_MODE", "True").lower() in ("true", "1", "yes")

    # Application public URL prefix (fallback when request context unavailable)
    SERVER_NAME_BASE: str = os.getenv("SERVER_NAME_BASE", "http://localhost").rstrip("/")

    # Dlix Bot Protection & Proof-of-Work Verification (Disabled per user request)
    DLIX_ENABLED: bool = os.getenv("DLIX_ENABLED", "False").lower() in ("true", "1", "yes")
    DLIX_SITE_KEY: str = os.getenv("DLIX_SITE_KEY", "your-dlix-site-key-here").strip()
    DLIX_SECRET_KEY: str = os.getenv("DLIX_SECRET_KEY", "your-dlix-secret-key-here").strip()
    DLIX_JS_URL: str = os.getenv("DLIX_JS_URL", "/dlix.js").strip()
    DLIX_VERIFY_URL: str = os.getenv("DLIX_VERIFY_URL", "http://localhost:8000/api/v1/siteverify").strip()


class TestConfig(Config):
    """Configuration for testing with in-memory or temporary database."""
    TESTING: bool = True
    DEBUG: bool = True
    RATELIMIT_ENABLED: bool = False
    SESSION_COOKIE_SECURE: bool = False
    WTF_CSRF_ENABLED: bool = False
    MAIL_SUPPRESS_SEND: bool = True
    DLIX_ENABLED: bool = False
