"""
Database connection manager and initialization logic for SQLite.
Thread-safe, per-request connection management via Flask application context (g).
"""

import sqlite3
import logging
import secrets
from pathlib import Path
from contextlib import contextmanager
from typing import Optional
from flask import g, current_app, Flask
from werkzeug.security import generate_password_hash

logger = logging.getLogger("hybrid.database")


def _generate_unique_10digit_uid(cursor) -> str:
    """Generate a unique 10-digit numeric ID for a user record."""
    for _ in range(1000):
        uid = str(secrets.randbelow(9000000000) + 1000000000)
        cursor.execute("SELECT 1 FROM users WHERE uid = ?;", (uid,))
        if not cursor.fetchone():
            return uid
    raise RuntimeError("Could not generate a unique 10-digit UID")



def get_db(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """
    Get a per-request SQLite connection with foreign keys enabled and row factory set.
    """
    if "db" not in g:
        target_path = db_path or current_app.config["DATABASE_PATH"]
        conn = sqlite3.connect(
            str(target_path),
            timeout=30.0
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        g.db = conn
    return g.db


def close_db(e=None) -> None:
    """Close the SQLite connection at the end of the request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def db_transaction(db: Optional[sqlite3.Connection] = None):
    """
    Context manager for atomic database transactions.
    Automatically commits on success or rolls back on exception.
    """
    conn = db or get_db()
    try:
        yield conn
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"Transaction failed, rolled back: {exc}", exc_info=True)
        raise


def init_database(app: Flask) -> None:
    """
    Automatically initializes the SQLite database, creates required folders,
    executes schema.sql, creates tables/indexes, and bootstraps the initial admin account.
    """
    db_path = Path(app.config["DATABASE_PATH"])
    upload_audio = Path(app.config["UPLOAD_FOLDER"])
    upload_covers = Path(app.config["COVERS_FOLDER"])
    upload_avatars = Path(app.config.get("AVATARS_FOLDER", app.config["BASE_DIR"] / "uploads/avatars"))

    logger.info("Checking database and upload directories...")
    print("Creating database directory...")
    db_path.parent.mkdir(parents=True, exist_ok=True)

    print("Creating upload directories...")
    upload_audio.mkdir(parents=True, exist_ok=True)
    upload_covers.mkdir(parents=True, exist_ok=True)
    upload_avatars.mkdir(parents=True, exist_ok=True)

    print("Creating SQLite database...")
    schema_file = Path(__file__).resolve().parent / "schema.sql"

    if not schema_file.exists():
        raise FileNotFoundError(f"Database schema file not found at {schema_file}")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")

        print("Creating database tables...")
        print("Creating indexes...")
        with open(schema_file, "r", encoding="utf-8") as f:
            schema_sql = f.read()
            conn.executescript(schema_sql)

        # Automatic schema migration: ensure user columns exist in users
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(users);")
        existing_cols = [row["name"] for row in cursor.fetchall()]
        if "is_subscribed" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN is_subscribed INTEGER NOT NULL DEFAULT 0 CHECK (is_subscribed IN (0, 1));")
            conn.commit()
        if "name" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN name TEXT DEFAULT '';")
            conn.commit()
        if "phone" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN phone TEXT DEFAULT '';")
            conn.commit()
        if "gender" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN gender TEXT DEFAULT '';")
            conn.commit()
        if "profile_photo" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN profile_photo TEXT DEFAULT '';")
            conn.commit()
        if "subscription_plan" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN subscription_plan TEXT NOT NULL DEFAULT 'free';")
            cursor.execute("UPDATE users SET subscription_plan = 'plan_59' WHERE is_subscribed = 1;")
            conn.commit()
        if "google_id" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN google_id TEXT;")
            conn.commit()
        if "discord_id" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN discord_id TEXT;")
            conn.commit()
        if "is_active" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1));")
            conn.commit()
        if "uid" not in existing_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN uid TEXT;")
            conn.commit()

        # Backfill 10-digit numeric UID for any existing accounts without one
        cursor.execute("SELECT id FROM users WHERE uid IS NULL OR uid = '';")
        users_without_uid = cursor.fetchall()
        for u in users_without_uid:
            assigned_uid = _generate_unique_10digit_uid(cursor)
            cursor.execute("UPDATE users SET uid = ? WHERE id = ?;", (assigned_uid, u["id"]))
        conn.commit()

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_google_id ON users(google_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_discord_id ON users(discord_id);")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_uid ON users(uid);")
        conn.commit()

        # Automatic schema migration: ensure lyrics column exists in songs
        cursor.execute("PRAGMA table_info(songs);")
        existing_song_cols = [row["name"] for row in cursor.fetchall()]
        if "lyrics" not in existing_song_cols:
            cursor.execute("ALTER TABLE songs ADD COLUMN lyrics TEXT;")
            conn.commit()

        # Automatic schema migration: ensure play_count exists in playlists
        cursor.execute("PRAGMA table_info(playlists);")
        existing_playlist_cols = [row["name"] for row in cursor.fetchall()]
        if "play_count" not in existing_playlist_cols:
            cursor.execute("ALTER TABLE playlists ADD COLUMN play_count INTEGER NOT NULL DEFAULT 0;")
            conn.commit()

        # Automatic schema migration: ensure listening_history table exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS listening_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                song_id INTEGER NOT NULL,
                played_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE
            );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_listening_history_user ON listening_history(user_id, played_at DESC);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_listening_history_song ON listening_history(song_id);")
        conn.commit()

        # Automatic schema migration: ensure auth_tokens table exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS auth_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT UNIQUE NOT NULL,
                token_type TEXT NOT NULL CHECK (token_type IN ('password_reset', 'magic_login')),
                expires_at TIMESTAMP NOT NULL,
                used_at TIMESTAMP,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_auth_tokens_token ON auth_tokens(token_hash);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_auth_tokens_user ON auth_tokens(user_id);")
        conn.commit()

        # Check if an admin account already exists
        cursor.execute("SELECT COUNT(*) AS count FROM users WHERE is_admin = 1;")
        admin_count = cursor.fetchone()["count"]

        if admin_count == 0:
            admin_username = app.config.get("ADMIN_USERNAME", "").strip()
            admin_email = app.config.get("ADMIN_EMAIL", "").strip()
            admin_password = app.config.get("ADMIN_PASSWORD", "").strip()

            if not admin_username or not admin_password:
                error_msg = (
                    "CONFIGURATION ERROR: Initial admin account requires ADMIN_USERNAME and "
                    "ADMIN_PASSWORD to be defined in .env. Startup aborted to prevent insecure access."
                )
                logger.critical(error_msg)
                raise RuntimeError(error_msg)

            if not admin_email:
                admin_email = f"{admin_username}@hybrid.local"

            print("Creating initial admin account...")
            from utils.security import hash_password
            password_hash = hash_password(admin_password)

            # Check if a user with that username or email already exists
            cursor.execute(
                "SELECT id FROM users WHERE username = ? OR email = ?;",
                (admin_username, admin_email)
            )
            existing_user = cursor.fetchone()

            if existing_user:
                cursor.execute(
                    "UPDATE users SET is_admin = 1, password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                    (password_hash, existing_user["id"])
                )
                if not existing_user["uid"]:
                    admin_uid = _generate_unique_10digit_uid(cursor)
                    cursor.execute("UPDATE users SET uid = ? WHERE id = ?;", (admin_uid, existing_user["id"]))
            else:
                admin_uid = _generate_unique_10digit_uid(cursor)
                cursor.execute(
                    """
                    INSERT INTO users (uid, username, email, password_hash, is_admin, is_active)
                    VALUES (?, ?, ?, ?, 1, 1);
                    """,
                    (admin_uid, admin_username, admin_email, password_hash)
                )
            conn.commit()
            logger.info(f"Initial admin user '{admin_username}' successfully provisioned.")

        conn.commit()
        print("Application ready.")
        logger.info("Database initialization completed successfully.")
    finally:
        conn.close()
