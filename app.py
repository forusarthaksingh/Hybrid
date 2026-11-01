"""
Hybrid / Spotify Music Listener - Application Entry Point & Server Factory.

Supports both Production and Testing server modes via CLI flags:
  - Testing Server:    python app.py --test   (Debug Enabled, Werkzeug Development Server)
  - Production Server: python app.py --prod   (Debug Disabled, Waitress Production WSGI)
  - Default (no flag): python app.py          (Debug Disabled, Production Server)
"""
import ngrok
import time
import argparse
import logging
import os
import socket
import sys
from pathlib import Path
from flask import Flask, session, g, send_from_directory, request, abort

from config import Config, TestConfig
from database.connection import init_database, close_db
from models.user import UserModel
from models.playlist import PlaylistModel
from utils.security import apply_security_headers, generate_csrf_token
from routes import auth_bp, music_bp, playlists_bp, admin_bp, errors_bp, subscription_bp


def setup_ngrok_tunnel(port: int = 80):
    """Optionally establish an ngrok public tunnel if credentials are configured in .env."""
    authtoken = os.getenv("NGROK_AUTHTOKEN", "").strip()
    domain = os.getenv("NGROK_DOMAIN", "").strip()
    if not authtoken or "your-" in authtoken.lower():
        return None
    try:
        kwargs = {"addr": port, "authtoken": authtoken}
        if domain and "your-" not in domain.lower():
            kwargs["domain"] = domain
        listener = ngrok.forward(**kwargs)
        print(f"[*] Public Ngrok Tunnel active: {listener.url()}")
        return listener
    except Exception as exc:
        logging.getLogger("hybrid.app").warning(f"Could not initialize ngrok tunnel: {exc}")
        return None


def get_local_ip() -> str:
    """Detect local LAN IP address for network streaming and remote app access."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def setup_logging(app: Flask) -> None:
    """Configure structured logging across the application."""
    log_format = "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"

    level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO
    logging.basicConfig(level=level, format=log_format, datefmt=date_format, stream=sys.stdout)

    # In production, silence noisy loggers
    if not app.config.get("DEBUG"):
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        logging.getLogger("waitress").setLevel(logging.INFO)
        logging.getLogger("urllib3").setLevel(logging.WARNING)
    else:
        logging.getLogger("werkzeug").setLevel(logging.INFO)


def validate_security_environment(app: Flask) -> None:
    """Audit environment configuration on application startup for defensive hardening."""
    logger = logging.getLogger("hybrid.security")
    secret = app.config.get("SECRET_KEY", "")
    is_prod = not app.config.get("DEBUG") and not app.config.get("TESTING")

    insecure_fallbacks = (
        "hybrid-fallback-secret-key-change-in-production",
        "hybrid-production-secret-change-this-in-production-2026",
        "changeme",
        "secret",
        "123456"
    )

    if not secret or secret in insecure_fallbacks or len(secret) < 24:
        if is_prod:
            logger.warning(
                "[SECURITY ADVISORY] Insecure or default SECRET_KEY detected in production! "
                "Generating a cryptographically strong session secret key."
            )
            import secrets
            app.config["SECRET_KEY"] = secrets.token_hex(32)
        else:
            logger.debug("[SECURITY NOTICE] Running with development SECRET_KEY.")

    # Check database path is not within public static directory
    db_path = Path(app.config.get("DATABASE_PATH", ""))
    static_folder = Path(app.static_folder).resolve() if app.static_folder else None
    if static_folder and db_path.exists():
        try:
            if db_path.resolve().is_relative_to(static_folder):
                logger.critical(f"[SECURITY ALERT] Database file '{db_path}' is inside static folder! Move it to a private directory immediately.")
        except Exception:
            pass


def create_app(config_class=None, debug: bool | None = None) -> Flask:
    """
    Application factory for Hybrid / Spotify Music Listener.
    
    Args:
        config_class: Configuration class to load (defaults to Config or TestConfig).
        debug: Explicit debug toggle override (True = enabled, False = disabled).
    """
    if config_class is None:
        config_class = TestConfig if (debug is True) else Config

    template_dir = str(config_class.BUNDLE_DIR / "templates")
    static_dir = str(config_class.BUNDLE_DIR / "static")
    app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)
    app.config.from_object(config_class)

    # Explicit debug override if provided
    if debug is not None:
        app.config["DEBUG"] = bool(debug)
        if debug is True:
            app.config["TESTING"] = True

    # Set up logging
    setup_logging(app)
    logger = logging.getLogger("hybrid.app")
    mode_label = "TESTING" if app.config.get("DEBUG") else "PRODUCTION"
    logger.info(f"Initializing Spotify/Hybrid Music Listener [{mode_label} MODE]...")

    # Validate security environment and secrets on startup
    validate_security_environment(app)

    # Teardown context for SQLite connection cleanup
    app.teardown_appcontext(close_db)

    # Apply security headers on all responses
    app.after_request(apply_security_headers)

    # Intercept and block access to sensitive files (dotfiles, database, source code, logs)
    @app.before_request
    def block_sensitive_paths():
        path = request.path.lower()
        if "/." in path or path.startswith("."):
            abort(404)
        forbidden_extensions = (
            ".env", ".db", ".sqlite", ".sqlite3", ".py", ".pyc",
            ".log", ".sql", ".sh", ".bat", ".cmd", ".bak", ".swp", ".ini"
        )
        for ext in forbidden_extensions:
            if path.endswith(ext) or f"{ext}?" in path or f"{ext}/" in path:
                abort(404)

    # Context processor for global template variables
    @app.context_processor
    def inject_globals():
        user_info = None
        top_playlists = []
        user_id = session.get("user_id")
        if user_id:
            try:
                user_row = UserModel.get_by_id(user_id)
            except Exception:
                user_row = None

            if user_row:
                is_admin = bool(user_row.get("is_admin", False))
                is_subscribed = bool(user_row.get("is_subscribed", False))
                user_info = {
                    "id": user_id,
                    "uid": user_row.get("uid", ""),
                    "username": user_row.get("username") or session.get("username", "User"),
                    "name": user_row.get("name", ""),
                    "email": user_row.get("email", ""),
                    "phone": user_row.get("phone", ""),
                    "gender": user_row.get("gender", ""),
                    "profile_photo": user_row.get("profile_photo", ""),
                    "subscription_plan": user_row.get("subscription_plan", "free"),
                    "is_admin": is_admin,
                    "is_subscribed": is_subscribed,
                    "is_active": bool(user_row.get("is_active", 1)),
                    "has_unlimited": is_admin or is_subscribed
                }
            else:
                is_admin = bool(session.get("is_admin", False))
                is_subscribed = bool(session.get("is_subscribed", False))
                user_info = {
                    "id": user_id,
                    "uid": session.get("uid", ""),
                    "username": session.get("username", "User"),
                    "name": session.get("name", ""),
                    "email": "",
                    "phone": "",
                    "gender": "",
                    "profile_photo": session.get("profile_photo", ""),
                    "subscription_plan": session.get("subscription_plan", "free"),
                    "is_admin": is_admin,
                    "is_subscribed": is_subscribed,
                    "is_active": bool(session.get("is_active", True)),
                    "has_unlimited": is_admin or is_subscribed
                }
            try:
                top_playlists = PlaylistModel.get_top_played_by_user(user_id, limit=2)
            except Exception:
                top_playlists = []
        return {
            "app_name": app.config.get("APP_NAME", "Hybrid"),
            "current_user": user_info,
            "top_played_playlists": top_playlists,
            "csrf_token": generate_csrf_token()
        }

    # Register application blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(music_bp)
    app.register_blueprint(playlists_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(errors_bp)
    app.register_blueprint(subscription_bp)

    @app.route("/favicon.ico")
    def favicon():
        """Serve browser tab favicon icon directly."""
        return send_from_directory(
            str(Path(app.static_folder) / "images"),
            "favicon.ico",
            mimetype="image/vnd.microsoft.icon"
        )

    # Automatic Database initialization on application startup
    with app.app_context():
        try:
            init_database(app)
        except Exception as err:
            logger.critical(f"FATAL: Database initialization failed: {err}")
            if not app.config.get("TESTING"):
                raise

    logger.info("Hybrid Music Listener successfully configured and ready.")
    return app


def parse_args(argv=None):
    """
    Parse command-line arguments for server mode.
    
    Supported options:
      --test, -t: Start testing server with debug enabled.
      --prod, -p: Start production server with debug disabled.
      (no flag):  Defaults to production server with debug disabled.
    """
    parser = argparse.ArgumentParser(
        description="Spotify / Hybrid Music Listener Server",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Usage Examples:
  python app.py                 # Production server (default, debug disabled)
  python app.py --prod          # Production server (debug disabled)
  python app.py --test          # Testing server (debug enabled)
  python app.py --test --port 5000 # Testing server on custom port
        """
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--test", "-t", "--testing", "--dev",
        dest="mode",
        action="store_const",
        const="test",
        help="Start testing server with debug enabled"
    )
    mode_group.add_argument(
        "--prod", "-p", "--production",
        dest="mode",
        action="store_const",
        const="prod",
        help="Start production server with debug disabled (default)"
    )

    parser.set_defaults(mode="prod")

    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", 80)),
        help="Port number to bind to (default: 80 or PORT environment variable)"
    )
    parser.add_argument(
        "--host",
        type=str,
        default=os.getenv("HOST", "0.0.0.0"),
        help="Network interface to bind to (default: 0.0.0.0)"
    )

    parsed = parser.parse_args(argv)
    if not parsed.mode:
        parsed.mode = "prod"
    return parsed


def run_server(mode: str = "prod", host: str = "0.0.0.0", port: int = 80) -> None:
    """
    Run server in either production or testing mode.
    
    - 'test': Debug Enabled, Werkzeug Development Server with hot reload.
    - 'prod': Debug Disabled, Waitress Production WSGI Server.
    """
    local_ip = get_local_ip()
    # Establish public tunnel if configured in .env
    setup_ngrok_tunnel(port)

    if mode == "test":
        app = create_app(debug=True)
        print("=" * 68)
        print("  SPOTIFY / HYBRID MUSIC LISTENER - TESTING SERVER")
        print("=" * 68)
        print("  * Environment:    TESTING / DEVELOPMENT")
        print("  * Debug Mode:     ENABLED (Live Reload & Interactive Debugger)")
        print(f"  * Local URL:      http://127.0.0.1:{port}")
        print(f"  * Network URL:    http://{local_ip}:{port}")
        print("=" * 68)
        print("Press CTRL+C to quit.\n")

        try:
            app.run(host=host, port=port, debug=True)
        except OSError as err:
            if port == 80:
                fallback_port = 5000
                print(f"\n[!] Port 80 unavailable ({err}). Starting testing server on port {fallback_port}...\n")
                app.run(host=host, port=fallback_port, debug=True)
            else:
                raise
    else:
        app = create_app(debug=False)
        print("=" * 68)
        print("  SPOTIFY / HYBRID MUSIC LISTENER - PRODUCTION SERVER")
        print("=" * 68)
        print("  * Environment:    PRODUCTION")
        print("  * Debug Mode:     DISABLED")
        print(f"  * Local URL:      http://127.0.0.1:{port}")
        print(f"  * Network URL:    http://{local_ip}:{port}")
        print("=" * 68)
        print("Press CTRL+C to quit.\n")

        # Use Waitress production WSGI server
        try:
            from waitress import serve
            try:
                serve(app, host=host, port=port, threads=6)
            except OSError as err:
                if port == 80:
                    fallback_port = 5000
                    print(f"\n[!] Port 80 unavailable ({err}). Serving with Waitress on port {fallback_port}...\n")
                    serve(app, host=host, port=fallback_port, threads=6)
                else:
                    raise
        except ImportError:
            try:
                app.run(host=host, port=port, debug=False)
            except OSError as err:
                if port == 80:
                    fallback_port = 5000
                    print(f"\n[!] Port 80 unavailable ({err}). Starting production server on port {fallback_port}...\n")
                    app.run(host=host, port=fallback_port, debug=False)
                else:
                    raise


# Default instance for WSGI containers (Gunicorn, Waitress, mod_wsgi)
# Only instantiated when imported as a module, avoiding redundant startup on CLI execution
if __name__ != "__main__":
    app = create_app()
else:
    app = None

if __name__ == "__main__":
    args = parse_args()
    run_server(mode=args.mode, host=args.host, port=args.port)
