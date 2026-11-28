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
import ssl
import sys
from pathlib import Path
from flask import Flask, session, g, send_from_directory, request, abort, redirect, url_for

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


def get_all_lan_ips() -> list[str]:
    """Detect all active local LAN IP addresses for network streaming and remote app access."""
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except Exception:
        pass
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    return sorted(list(ips))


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


def create_app(
    config_class=None,
    debug: bool | None = None,
    is_admin_server: bool = False,
    admin_port: int | None = None,
    main_port: int | None = None
) -> Flask:
    """
    Application factory for Hybrid / Spotify Music Listener.
    
    Args:
        config_class: Configuration class to load (defaults to Config or TestConfig).
        debug: Explicit debug toggle override (True = enabled, False = disabled).
        is_admin_server: Whether this instance runs the dedicated admin portal.
        admin_port: Port number for the admin server (typically main_port + 2).
        main_port: Port number for the main listener app.
    """
    if config_class is None:
        config_class = TestConfig if (debug is True) else Config

    template_dir = str(config_class.BUNDLE_DIR / "template") if (config_class.BUNDLE_DIR / "template").exists() else str(config_class.BUNDLE_DIR / "templates")
    static_dir = str(config_class.BUNDLE_DIR / "static")
    app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)
    app.config.from_object(config_class)

    app.config["IS_ADMIN_SERVER"] = is_admin_server
    if admin_port is not None:
        app.config["ADMIN_PORT"] = admin_port
    if main_port is not None:
        app.config["MAIN_PORT"] = main_port

    # Explicit debug override if provided
    if debug is not None:
        app.config["DEBUG"] = bool(debug)
        if debug is True:
            app.config["TESTING"] = True

    # Set up logging
    setup_logging(app)
    logger = logging.getLogger("hybrid.app")
    mode_label = "TESTING" if app.config.get("DEBUG") else "PRODUCTION"
    role_label = "ADMIN PORTAL" if is_admin_server else "MAIN APP"
    logger.info(f"Initializing Spotify/Hybrid Music Listener [{mode_label} MODE - {role_label}]...")

    # Validate security environment and secrets on startup
    validate_security_environment(app)

    # Teardown context for SQLite connection cleanup
    app.teardown_appcontext(close_db)

    # Apply security headers on all responses
    app.after_request(apply_security_headers)

    # Intercept and block access to sensitive files (dotfiles, database, source code, logs)
    @app.before_request
    def block_sensitive_paths():
        # Strictly disallow access via 127.0.0.1 or localhost (server only opens on 127.0.0.2 & LAN)
        if not app.config.get("TESTING"):
            req_host = (request.host or "").split(":")[0].strip().lower()
            if req_host in ("127.0.0.1", "localhost"):
                abort(403, "Access via 127.0.0.1 / localhost is disabled. Please access http://127.0.0.2, http://<lan_ip>, or https://huma.com")

            # Redirect huma.com on plain HTTP (port 80) to HTTPS (port 443)
            if req_host == "huma.com" and not request.is_secure and request.environ.get("wsgi.url_scheme") == "http":
                target = f"https://huma.com{request.full_path if request.query_string else request.path}"
                return redirect(target, code=301)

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

        # Enforce instant session invalidation and force logout across devices
        user_id = session.get("user_id")
        if user_id:
            try:
                user_row = UserModel.get_by_id(user_id)
            except Exception:
                user_row = None
            if not user_row or not user_row.get("is_active", 1):
                session.clear()
            else:
                db_ver = user_row.get("session_version", 1)
                sess_ver = session.get("session_version", 1)
                if db_ver != sess_ver:
                    session.clear()

        # Admin Port Isolation
        if not app.config.get("TESTING"):
            admin_p = app.config.get("ADMIN_PORT")
            is_adm = app.config.get("IS_ADMIN_SERVER", False)
            if not is_adm and admin_p and request.path.startswith("/admin"):
                host_no_port = request.host.split(":")[0]
                scheme = "https" if (request.is_secure or app.config.get("SSL_ENABLED")) else request.scheme
                admin_url = f"{scheme}://{host_no_port}:{admin_p}{request.full_path}"
                return redirect(admin_url, code=302)
            if is_adm and request.path == "/" and not session.get("impersonating_uid"):
                if session.get("is_admin"):
                    return redirect(url_for("admin.dashboard"))
                return redirect(url_for("admin.login"))

    # Context processor for global template variables
    @app.context_processor
    def inject_globals():
        user_info = None
        top_playlists = []
        impersonation_info = None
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

            # Check for customer support impersonation mode
            imp_id = session.get("impersonating_user_id")
            if imp_id and session.get("is_admin"):
                try:
                    imp_user = UserModel.get_by_id(imp_id)
                except Exception:
                    imp_user = None
                if imp_user:
                    impersonation_info = {
                        "active": True,
                        "uid": imp_user.get("uid", ""),
                        "username": imp_user.get("username", "")
                    }
                    user_info["id"] = imp_user["id"]
                    user_info["uid"] = imp_user.get("uid", "")
                    user_info["username"] = imp_user.get("username", "")
                    user_info["name"] = imp_user.get("name", "")
                    user_info["subscription_plan"] = imp_user.get("subscription_plan", "free")
                    user_info["is_subscribed"] = bool(imp_user.get("is_subscribed", False))
                    user_id = imp_id

            try:
                top_playlists = PlaylistModel.get_top_played_by_user(user_id, limit=2)
            except Exception:
                top_playlists = []

        from models.feature_flag import FeatureFlag
        try:
            active_flags = FeatureFlag.get_dict()
        except Exception:
            active_flags = {}

        return {
            "app_name": app.config.get("APP_NAME", "Huma"),
            "current_user": user_info,
            "impersonation": impersonation_info,
            "feature_flags": active_flags,
            "top_played_playlists": top_playlists,
            "csrf_token": generate_csrf_token(),
            "admin_port": app.config.get("ADMIN_PORT"),
            "is_admin_server": app.config.get("IS_ADMIN_SERVER", False),
            "dlix_enabled": False,
            "dlix_site_key": "",
            "dlix_js_url": ""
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


def create_ssl_server_context(cert_path: Path, key_path: Path) -> ssl.SSLContext:
    """Create a hardened TLS server context using local mkcert certificates."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def create_bound_sockets(hosts: list[str], port: int, ssl_context: ssl.SSLContext | None = None) -> list[socket.socket]:
    """
    Create, bind, and listen on TCP sockets strictly for the given hosts.
    Strictly forbids binding to 127.0.0.1.
    If ssl_context is provided, wraps sockets with TLS.
    """
    bound_sockets = []
    for h in hosts:
        if not h or h in ("127.0.0.1", "localhost"):
            continue
        try:
            raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            raw_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            raw_sock.bind((h, port))
            raw_sock.listen(128)
            if ssl_context:
                wrapped_sock = ssl_context.wrap_socket(raw_sock, server_side=True)
                bound_sockets.append(wrapped_sock)
            else:
                bound_sockets.append(raw_sock)
        except OSError as err:
            logging.getLogger("hybrid.app").warning(f"Could not bind socket on {h}:{port} ({err})")
    return bound_sockets


def start_http_redirect_server(redirect_port: int, https_port: int, hosts: list[str]):
    """
    Background HTTP -> HTTPS redirect daemon.
    Redirects plain HTTP requests (e.g. http://huma.com or http://127.0.0.2)
    to https://. Strictly bound to 127.0.0.2 and LAN IP, never 127.0.0.1.
    """
    import threading
    from http.server import HTTPServer, BaseHTTPRequestHandler

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            host_header = (self.headers.get("Host") or "127.0.0.2").split(":")[0].strip().lower()
            if host_header in ("127.0.0.1", "localhost"):
                self.send_error(403, "Access via 127.0.0.1 / localhost is disabled. Please access https://127.0.0.2 or https://huma.com")
                return
            port_suffix = "" if https_port == 443 else f":{https_port}"
            target_url = f"https://{host_header}{port_suffix}{self.path}"
            self.send_response(301)
            self.send_header("Location", target_url)
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            self.end_headers()

        def do_HEAD(self):
            self.do_GET()

        def log_message(self, format, *args):
            pass

    for h in hosts:
        if not h or h in ("127.0.0.1", "localhost"):
            continue
        try:
            httpd = HTTPServer((h, redirect_port), RedirectHandler)
            t = threading.Thread(target=httpd.serve_forever, daemon=True, name=f"HTTPRedirect-{h}")
            t.start()
            logging.getLogger("hybrid.app").info(f"HTTP->HTTPS redirect active on http://{h}:{redirect_port}")
        except OSError as e:
            logging.getLogger("hybrid.app").debug(f"Could not bind HTTP redirect on {h}:{redirect_port} ({e})")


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

    default_port = int(os.getenv("PORT", 443 if Config.SSL_ENABLED else 80))
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help=f"Port number to bind to (default: {default_port})"
    )
    parser.add_argument(
        "--host",
        type=str,
        default=os.getenv("HOST", "127.0.0.2"),
        help="Network interface to bind to (default: 127.0.0.2)"
    )

    parsed = parser.parse_args(argv)
    if not parsed.mode:
        parsed.mode = "prod"
    return parsed


def run_server(mode: str = "prod", host: str = "127.0.0.2", port: int = 443) -> None:
    """
    Run multi-protocol dual-port server:
    - Port 80 (HTTP) serves main_app on 127.0.0.2 and LAN IP (for phone app and desktop HTTP).
    - Port 443 (HTTPS) serves main_app on 127.0.0.2 (huma.com) and LAN IP.
    - Admin Operations Portal runs on admin_port (default 8443) with TLS.
    - http://huma.com redirects to https://huma.com.
    """
    import threading
    lan_ips = get_all_lan_ips()
    primary_lan = lan_ips[0] if lan_ips else get_local_ip()

    is_debug = (mode == "test")
    ssl_enabled = Config.SSL_ENABLED
    cert_path = Config.SSL_CERT_PATH
    key_path = Config.SSL_KEY_PATH

    default_admin = 8443
    admin_port = int(os.getenv("ADMIN_PORT", default_admin))

    listen_hosts = ["127.0.0.2"]
    for ip in lan_ips:
        if ip not in listen_hosts and not ip.startswith("127."):
            listen_hosts.append(ip)

    print("=" * 72)
    print("  HUMA MUSIC STREAMER - DOMAIN & PORT ARCHITECTURE")
    print("=" * 72)
    print(f"  * HTTP Port 80:       http://127.0.0.2")
    if primary_lan:
        print(f"  * HTTP Port 80 (LAN): http://{primary_lan}  <-- Phone App Backend")
    print(f"  * HTTPS Port 443:     https://huma.com (and https://127.0.0.2)")
    print(f"  * Admin Portal (SSL): https://127.0.0.2:{admin_port}")
    print(f"  * HTTP huma.com:      Redirects (301) to https://huma.com")
    print(f"  * Localhost 127.0.0.1: BLOCKED (403 Forbidden)")
    print("=" * 72)
    print("Press CTRL+C to quit.\n")

    main_app = create_app(debug=is_debug, is_admin_server=False, admin_port=admin_port, main_port=443)
    admin_app = create_app(debug=is_debug, is_admin_server=True, admin_port=admin_port, main_port=443)

    from waitress import serve

    m_ctx = create_ssl_server_context(cert_path, key_path) if ssl_enabled else None
    a_ctx = create_ssl_server_context(cert_path, key_path) if ssl_enabled else None

    # Sockets for HTTP (port 80)
    http_socks = create_bound_sockets(listen_hosts, 80, ssl_context=None)
    # Sockets for HTTPS (port 443)
    https_socks = create_bound_sockets(listen_hosts, 443, ssl_context=m_ctx)
    # Sockets for Admin Portal (port 8443)
    admin_socks = create_bound_sockets(listen_hosts, admin_port, ssl_context=a_ctx)

    if not http_socks and not https_socks:
        raise OSError("Could not bind sockets on port 80 or 443")

    if admin_socks:
        threading.Thread(
            target=serve,
            kwargs={"app": admin_app, "sockets": admin_socks, "url_scheme": "https", "threads": 4},
            daemon=True,
            name="AdminThread"
        ).start()

    if http_socks:
        threading.Thread(
            target=serve,
            kwargs={"app": main_app, "sockets": http_socks, "url_scheme": "http", "threads": 6},
            daemon=True,
            name="HttpPort80Thread"
        ).start()

    if https_socks:
        serve(main_app, sockets=https_socks, url_scheme="https", threads=6)
    else:
        serve(main_app, sockets=http_socks, url_scheme="http", threads=6)


# Default instance for WSGI containers (Gunicorn, Waitress, mod_wsgi)
# Only instantiated when imported as a module, avoiding redundant startup on CLI execution
if __name__ != "__main__":
    app = create_app()
else:
    app = None

if __name__ == "__main__":
    args = parse_args()
    run_server(mode=args.mode, host=args.host, port=args.port)
