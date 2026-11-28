"""
Authentication and account management routes.
Handles signup, login, logout, Google OAuth sign-in, user profile editing, avatar uploads, and CSRF token endpoints.
"""

import re
import uuid
import secrets
from urllib.parse import urlencode
from pathlib import Path
import requests
from flask import (
    Blueprint, render_template, request, redirect, url_for,
    flash, jsonify, session, current_app, send_from_directory,
    Response, send_file
)
from werkzeug.utils import secure_filename
from models.user import UserModel
from models.token import AuthTokenModel
from services.auth_service import AuthService
from services.email_service import EmailService
from services.bot_detection_service import BotDetectionService
from utils.security import (
    generate_csrf_token, hash_password, verify_password,
    is_safe_path, generate_safe_filename, sanitize_text, is_safe_redirect_url
)
from utils.decorators import csrf_protect, login_required
from utils.validators import validate_username, validate_email, validate_password, validate_image_file

auth_bp = Blueprint("auth", __name__)


def _mask_email(email: str) -> str:
    """Mask an email address for privacy (e.g. j***e@example.com)."""
    if not email or "@" not in email:
        return email
    user_part, domain_part = email.split("@", 1)
    if len(user_part) <= 2:
        masked_user = user_part[0] + "***"
    else:
        masked_user = user_part[0] + "***" + user_part[-1]
    return f"{masked_user}@{domain_part}"


def _log_auth_audit(action: str, uid: str, username: str, result: str, details: str):
    """Write structured audit logs to application logger and hybrid.log."""
    from datetime import datetime
    msg = f"[COMMAND AUDIT] [ACTION: {action}] [UID: {uid}] [USER: {username}] [RESULT: {result}] [DETAILS: {details}]"
    current_app.logger.info(msg)
    try:
        log_file = Path(current_app.config["BASE_DIR"]) / "hybrid.log"
        with open(log_file, "a", encoding="utf-8") as f:
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{ts}] [INFO] [AUDIT]: {msg}\n")
    except Exception:
        pass



def _download_remote_avatar(url: str, user_id=None) -> str:
    """Download an avatar image from a remote URL (such as Google picture) and save it locally."""
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        resp = requests.get(url, timeout=6)
        if resp.status_code == 200 and resp.content:
            content_type = resp.headers.get("Content-Type", "")
            ext = "jpg"
            if "png" in content_type:
                ext = "png"
            elif "webp" in content_type:
                ext = "webp"
            elif "gif" in content_type:
                ext = "gif"

            avatars_dir = Path(current_app.config["AVATARS_FOLDER"])
            avatars_dir.mkdir(parents=True, exist_ok=True)
            uid_tag = str(user_id) if user_id else uuid.uuid4().hex[:6]
            saved_filename = f"avatar_google_{uid_tag}_{uuid.uuid4().hex[:8]}.{ext}"
            target_path = avatars_dir / saved_filename
            with open(target_path, "wb") as f:
                f.write(resp.content)
            return saved_filename
    except Exception as exc:
        current_app.logger.warning(f"Could not download remote avatar from {url}: {exc}")
    return ""


def _generate_unique_username(email: str, name: str = "") -> str:
    """Generate a clean, unique username from an email address or name."""
    clean_base = ""
    if name:
        clean_base = re.sub(r"[^a-zA-Z0-9_]", "", name.strip().replace(" ", "_")).lower()[:20]
    if not clean_base or len(clean_base) < 3:
        prefix = email.split("@")[0] if "@" in email else email
        clean_base = re.sub(r"[^a-zA-Z0-9_]", "", prefix).lower()[:20]
    if not clean_base or len(clean_base) < 3:
        clean_base = "user"

    candidate = clean_base
    if not UserModel.is_username_taken(candidate):
        return candidate

    for _ in range(100):
        suffix = secrets.randbelow(9000) + 1000
        candidate = f"{clean_base[:18]}_{suffix}"
        if not UserModel.is_username_taken(candidate):
            return candidate

    return f"user_{uuid.uuid4().hex[:8]}"


def _save_avatar_file(file_obj, user_id=None) -> str:
    """Validate image extension, magic bytes signature, and safely save avatar to disk."""
    if not file_obj or not file_obj.filename:
        return ""
    allowed = current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp", "gif"})
    valid, err_or_mime, safe_ext = validate_image_file(
        file_obj.filename,
        file_obj.stream,
        allowed_extensions=allowed,
        max_size_bytes=10485760  # 10MB
    )
    if not valid:
        current_app.logger.warning(f"Rejected invalid avatar upload '{file_obj.filename}': {err_or_mime}")
        return ""

    avatars_dir = Path(current_app.config["AVATARS_FOLDER"])
    avatars_dir.mkdir(parents=True, exist_ok=True)

    uid_tag = str(user_id) if user_id else uuid.uuid4().hex[:6]
    saved_filename = f"avatar_{uid_tag}_{uuid.uuid4().hex[:8]}.{safe_ext}"
    target_path = avatars_dir / saved_filename
    file_obj.save(str(target_path))
    return saved_filename


def _delete_avatar_file(filename: str) -> None:
    """Safely unlink an old avatar file from disk."""
    if not filename:
        return
    avatars_dir = Path(current_app.config["AVATARS_FOLDER"])
    target_path = avatars_dir / filename
    if is_safe_path(avatars_dir, target_path) and target_path.exists():
        try:
            target_path.unlink()
        except OSError as err:
            current_app.logger.warning(f"Error removing avatar file {filename}: {err}")


@auth_bp.route("/signup", methods=["GET", "POST"])
@csrf_protect
def signup():
    """User registration view and handler."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    if request.method == "POST":
        client_ip = request.remote_addr or "127.0.0.1"
        if AuthService.is_signup_rate_limited(client_ip):
            flash("Too many registration attempts from your network. Please wait a few minutes before trying again.", "error")
            return render_template("auth/signup.html", csrf_token=generate_csrf_token()), 429

        # Verify Dlix Bot Protection PoW challenge
        dlix_token = request.form.get("dlix-response", "").strip()
        bot_ok, bot_msg = BotDetectionService.verify_token(dlix_token, client_ip)
        if not bot_ok:
            flash(bot_msg, "error")
            return render_template(
                "auth/signup.html",
                username=request.form.get("username", "").strip(),
                email=request.form.get("email", "").strip(),
                name=request.form.get("name", "").strip(),
                phone=request.form.get("phone", "").strip(),
                gender=request.form.get("gender", "").strip(),
                csrf_token=generate_csrf_token()
            ), 400

        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm") or request.form.get("confirm_password") or ""
        name = sanitize_text(request.form.get("name", ""), max_length=60)
        phone = sanitize_text(request.form.get("phone", ""), max_length=20)
        raw_gender = request.form.get("gender", "").strip().capitalize()
        gender = raw_gender if raw_gender in ("Male", "Female", "Non-binary", "Other", "Prefer not to say") else ""

        # Profile photo is optional during signup
        avatar_file = request.files.get("profile_photo")
        profile_photo = ""
        if avatar_file and avatar_file.filename:
            profile_photo = _save_avatar_file(avatar_file) or ""

        success, message, user = AuthService.register_user(
            username=username,
            email=email,
            password=password,
            password_confirm=password_confirm,
            name=name,
            phone=phone,
            gender=gender,
            profile_photo=profile_photo
        )

        if success and user:
            AuthService.record_signup_attempt(client_ip)
            AuthService.establish_session(user)
            flash("Welcome to Hybrid! Your account was created successfully.", "success")
            return redirect(url_for("music.home"))

        # Clean up uploaded avatar if registration failed
        if profile_photo:
            _delete_avatar_file(profile_photo)

        flash(message or "Registration failed.", "error")
        return render_template(
            "auth/signup.html",
            username=username,
            email=email,
            name=name,
            phone=phone,
            gender=gender,
            csrf_token=generate_csrf_token()
        ), 400

    return render_template("auth/signup.html", csrf_token=generate_csrf_token())


@auth_bp.route("/login", methods=["GET", "POST"])
@csrf_protect
def login():
    """User login view and handler."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    next_url = request.args.get("next") or request.form.get("next")

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        remember_me = request.form.get("remember_me") in ("on", "true", "1")
        client_ip = request.remote_addr or "127.0.0.1"

        # Verify Dlix Bot Protection PoW challenge
        dlix_token = request.form.get("dlix-response", "").strip()
        bot_ok, bot_msg = BotDetectionService.verify_token(dlix_token, client_ip)
        if not bot_ok:
            flash(bot_msg, "error")
            return render_template(
                "auth/login.html",
                identifier=identifier,
                next=next_url,
                csrf_token=generate_csrf_token()
            ), 400

        success, message, user = AuthService.authenticate_user(
            identifier=identifier,
            password=password,
            client_ip=client_ip
        )

        if success and user:
            AuthService.establish_session(user, remember_me=remember_me)
            flash(f"Welcome back, {user['username']}!", "success")

            # Validate next URL redirect target to prevent open redirect
            if next_url and is_safe_redirect_url(next_url):
                return redirect(next_url)
            return redirect(url_for("music.home"))

        flash(message or "Invalid login credentials.", "error")
        return render_template(
            "auth/login.html",
            identifier=identifier,
            next=next_url,
            csrf_token=generate_csrf_token()
        ), 400

    return render_template(
        "auth/login.html",
        next=next_url,
        csrf_token=generate_csrf_token()
    )


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    """Clear session and log out the user."""
    AuthService.logout()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/account", methods=["GET", "POST"])
@login_required
@csrf_protect
def account():
    """User account settings page: update name, username, email, phone, gender, avatar, password."""
    user_id = session["user_id"]
    user = UserModel.get_by_id(user_id)
    if not user:
        flash("User record not found.", "error")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        action = request.form.get("action", "update_profile")

        if action == "update_password":
            current_pwd = request.form.get("current_password", "")
            new_pwd = request.form.get("new_password", "")
            confirm_pwd = request.form.get("confirm_password") or request.form.get("password_confirm") or ""

            if not verify_password(user["password_hash"], current_pwd):
                flash("Current password is incorrect.", "error")
                return redirect(url_for("auth.account"))

            if new_pwd != confirm_pwd:
                flash("New passwords do not match.", "error")
                return redirect(url_for("auth.account"))

            valid_p, err_p = validate_password(new_pwd)
            if not valid_p:
                flash(err_p, "error")
                return redirect(url_for("auth.account"))

            UserModel.update_password(user_id, hash_password(new_pwd))
            flash("Your password has been successfully updated.", "success")
            return redirect(url_for("auth.account"))

        # Profile update action
        name = sanitize_text(request.form.get("name", ""), max_length=60)
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        phone = sanitize_text(request.form.get("phone", ""), max_length=20)
        raw_gender = request.form.get("gender", "").strip().capitalize()
        gender = raw_gender if raw_gender in ("Male", "Female", "Non-binary", "Other", "Prefer not to say") else ""
        remove_photo = request.form.get("remove_photo") in ("1", "true", "on")

        # Validate username
        valid_u, err_u = validate_username(username)
        if not valid_u:
            flash(err_u, "error")
            return redirect(url_for("auth.account"))

        if UserModel.is_username_taken(username, exclude_id=user_id):
            flash("This username is already taken by another account.", "error")
            return redirect(url_for("auth.account"))

        # Validate email
        valid_e, err_e = validate_email(email)
        if not valid_e:
            flash(err_e, "error")
            return redirect(url_for("auth.account"))

        if UserModel.is_email_taken(email, exclude_id=user_id):
            flash("This email address is already registered.", "error")
            return redirect(url_for("auth.account"))

        # Handle profile photo upload or removal
        profile_photo = user.get("profile_photo", "")
        avatar_file = request.files.get("profile_photo")

        if remove_photo:
            if profile_photo:
                _delete_avatar_file(profile_photo)
                profile_photo = ""
        elif avatar_file and avatar_file.filename:
            saved_name = _save_avatar_file(avatar_file, user_id=user_id)
            if saved_name:
                if profile_photo:
                    _delete_avatar_file(profile_photo)
                profile_photo = saved_name
            else:
                flash("Invalid profile image. Supported formats: JPG, PNG, WEBP, GIF.", "error")
                return redirect(url_for("auth.account"))

        UserModel.update_profile(
            user_id=user_id,
            name=name,
            username=username,
            email=email,
            phone=phone,
            gender=gender,
            profile_photo=profile_photo
        )

        session["username"] = username
        session["name"] = name
        session["profile_photo"] = profile_photo

        flash("Your account settings have been saved successfully.", "success")
        return redirect(url_for("auth.account"))

    return render_template(
        "auth/account.html",
        user=user,
        csrf_token=generate_csrf_token()
    )


@auth_bp.route("/api/users/<int:user_id>/avatar")
def user_avatar(user_id: int):
    """Serve user profile avatar image securely or redirect to default avatar."""
    user = UserModel.get_by_id(user_id)
    if user and user.get("profile_photo"):
        avatars_dir = Path(current_app.config["AVATARS_FOLDER"])
        photo_path = avatars_dir / user["profile_photo"]
        if is_safe_path(avatars_dir, photo_path) and photo_path.exists():
            return send_from_directory(str(avatars_dir), user["profile_photo"])

    return redirect(url_for("static", filename="images/default-avatar.svg"))


def _get_google_redirect_uri() -> str:
    """
    Determine the matching Google OAuth redirect URI.
    Supports single or multiple comma/semicolon/newline-separated redirect URIs in .env
    (e.g. GOOGLE_REDIRECT_URI=http://localhost/auth/google/callback,http://127.0.0.1/auth/google/callback).
    Intelligently matches the host, port, and scheme of the current incoming request.
    """
    raw_uris = current_app.config.get("GOOGLE_REDIRECT_URIS") or current_app.config.get("GOOGLE_REDIRECT_URI", "")
    candidates = [u.strip() for u in re.split(r"[,;\n]", raw_uris) if u.strip()]

    # If no URIs are specified in config, use dynamic derivation from request
    if not candidates:
        return url_for("auth.google_callback", _external=True)

    current_host = request.host.lower() if request else ""
    current_derived = url_for("auth.google_callback", _external=True) if request else ""

    # 1. Exact match with currently derived URL (e.g. http://localhost/auth/google/callback)
    for c in candidates:
        if c.rstrip("/").lower() == current_derived.rstrip("/").lower():
            return c

    # 2. Match host and port in candidate URL
    if current_host:
        host_without_port = current_host.split(":")[0]
        # Match exact host:port
        for c in candidates:
            if f"://{current_host}/" in c or c.rstrip("/").endswith(f"://{current_host}"):
                return c

        # Match port 80 / standard HTTP variations
        for c in candidates:
            if f"://{host_without_port}/" in c or f"://{host_without_port}:80/" in c:
                return c

        # Match hostname without port, prioritizing matching scheme (https vs http)
        is_req_https = (request and request.is_secure) or current_app.config.get("SSL_ENABLED", False)
        for c in candidates:
            c_lower = c.lower()
            if host_without_port in c_lower:
                if is_req_https and c_lower.startswith("https://"):
                    return c
                elif not is_req_https and c_lower.startswith("http://"):
                    return c

        for c in candidates:
            if host_without_port in c:
                return c

    # Fallback to the first candidate in the list
    return candidates[0]


@auth_bp.route("/login/google", methods=["GET"])
@auth_bp.route("/auth/google", methods=["GET"])
def google_login():
    """Initiate Google OAuth 2.0 OpenID Connect authentication flow."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET", "").strip()

    # Verify credentials are set and not placeholder
    if not client_id or not client_secret or "your-google" in client_id.lower():
        flash("Google Sign-In is not configured yet. Please configure GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in your .env file.", "error")
        return redirect(url_for("auth.login"))

    is_app = (request.args.get("source") == "app" or request.args.get("client") == "app")
    raw_state = secrets.token_urlsafe(32)
    state = f"app_{raw_state}" if is_app else raw_state
    session["google_oauth_state"] = state
    if is_app:
        session["oauth_source"] = "app"

    redirect_uri = _get_google_redirect_uri()
    session["google_oauth_redirect_uri"] = redirect_uri

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account"
    }
    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
    return redirect(auth_url)


@auth_bp.route("/auth/google/callback", methods=["GET"])
def google_callback():
    """Handle Google OAuth 2.0 callback, user linking, and automatic account registration."""
    # 1. Check for error returned by Google
    error = request.args.get("error")
    if error:
        flash(f"Google sign-in was canceled or encountered an error ({error}).", "error")
        return redirect(url_for("auth.login"))

    # 2. Validate state token to prevent CSRF attacks
    expected_state = session.pop("google_oauth_state", None)
    returned_state = request.args.get("state") or ""
    oauth_source = session.pop("oauth_source", None)
    is_app_flow = returned_state.startswith("app_") or (expected_state and str(expected_state).startswith("app_")) or (oauth_source == "app")
    if not expected_state or not returned_state or expected_state != returned_state:
        flash("Invalid Google sign-in session state. Please try again.", "error")
        return redirect(url_for("auth.login"))

    code = request.args.get("code")
    if not code:
        flash("No authorization code received from Google.", "error")
        return redirect(url_for("auth.login"))

    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = session.pop("google_oauth_redirect_uri", None) or _get_google_redirect_uri()

    # 3. Exchange authorization code for access token
    token_url = "https://oauth2.googleapis.com/token"
    token_payload = {
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code"
    }

    try:
        token_res = requests.post(token_url, data=token_payload, timeout=10)
        if token_res.status_code != 200:
            current_app.logger.error(f"Google token exchange error: {token_res.status_code} - {token_res.text}")
            flash("Failed to authenticate with Google. Please try again.", "error")
            return redirect(url_for("auth.login"))
        token_data = token_res.json()
        access_token = token_data.get("access_token")
    except Exception as exc:
        current_app.logger.error(f"Network error during Google token exchange: {exc}")
        flash("Network error contacting Google servers. Please try again.", "error")
        return redirect(url_for("auth.login"))

    # 4. Fetch user profile from Google UserInfo endpoint
    try:
        userinfo_res = requests.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10
        )
        if userinfo_res.status_code != 200:
            flash("Failed to retrieve user profile from Google.", "error")
            return redirect(url_for("auth.login"))
        userinfo = userinfo_res.json()
    except Exception as exc:
        current_app.logger.error(f"Network error retrieving Google user info: {exc}")
        flash("Network error retrieving Google profile.", "error")
        return redirect(url_for("auth.login"))

    google_sub = str(userinfo.get("sub", "")).strip()
    google_email = str(userinfo.get("email", "")).strip().lower()
    google_name = str(userinfo.get("name", "")).strip()
    google_picture = str(userinfo.get("picture", "")).strip()
    raw_gender = str(userinfo.get("gender", "")).strip().capitalize()
    gender = raw_gender if raw_gender in ("Male", "Female", "Non-binary", "Other", "Prefer not to say") else ""

    if not google_email:
        flash("Google account did not provide a verified email address.", "error")
        return redirect(url_for("auth.login"))

    # 5. Check if user already exists with this email or google_id
    existing_user = UserModel.get_by_email(google_email)
    if not existing_user and google_sub:
        existing_user = UserModel.get_by_google_id(google_sub)

    if existing_user:
        # Check if account is deactivated
        if existing_user.get("is_active", 1) == 0:
            flash("This account has been deactivated. Please contact an administrator.", "error")
            return redirect(url_for("auth.login"))

        # Existing user found (e.g. registered with email or previous Google login)
        uid = existing_user["id"]
        # Link google_id if not already linked
        if google_sub and not existing_user.get("google_id"):
            UserModel.update_google_id(uid, google_sub)
        # Update name if previously blank
        if not existing_user.get("name") and google_name:
            UserModel.update_profile(uid, name=google_name)
        # Update avatar if previously blank and Google provided one
        if not existing_user.get("profile_photo") and google_picture:
            photo_file = _download_remote_avatar(google_picture, user_id=uid)
            if photo_file:
                UserModel.update_profile(uid, profile_photo=photo_file)

        fresh_user = UserModel.get_by_id(uid)
        AuthService.establish_session(fresh_user)
        if is_app_flow:
            app_token = AuthTokenModel.create_token(fresh_user["id"], "magic_login", duration_minutes=15)
            return render_template("auth/mobile_redirect.html", token=app_token)
        flash(f"Welcome back, {fresh_user.get('name') or fresh_user['username']}!", "success")
        return redirect(url_for("music.home"))

    # 6. New user: automatically create account taking name, email, profile photo, and gender
    unique_username = _generate_unique_username(google_email, google_name)
    photo_file = _download_remote_avatar(google_picture) if google_picture else ""
    random_password_hash = hash_password(secrets.token_urlsafe(32))

    new_user_id = UserModel.create(
        username=unique_username,
        email=google_email,
        password_hash=random_password_hash,
        name=google_name,
        phone="",
        gender=gender,
        profile_photo=photo_file,
        google_id=google_sub,
        subscription_plan="free",
        is_admin=False,
        is_subscribed=False
    )

    new_user = UserModel.get_by_id(new_user_id)
    AuthService.establish_session(new_user)
    if is_app_flow:
        app_token = AuthTokenModel.create_token(new_user["id"], "magic_login", duration_minutes=15)
        return render_template("auth/mobile_redirect.html", token=app_token)
    flash("Welcome to Huma! Your account was created with Google.", "success")
    return redirect(url_for("music.home"))


def _get_discord_redirect_uri() -> str:
    """
    Determine the matching Discord OAuth redirect URI.
    Supports single or multiple comma/semicolon/newline-separated redirect URIs in .env
    (e.g. DISCORD_REDIRECT_URI=http://localhost/auth/discord/callback,http://127.0.0.1/auth/discord/callback).
    Intelligently matches the host, port, and scheme of the current incoming request.
    """
    raw_uris = current_app.config.get("DISCORD_REDIRECT_URIS") or current_app.config.get("DISCORD_REDIRECT_URI", "")
    candidates = [u.strip() for u in re.split(r"[,;\n]", raw_uris) if u.strip()]

    # If no URIs are specified in config, use dynamic derivation from request
    if not candidates:
        return url_for("auth.discord_callback", _external=True)

    current_host = request.host.lower() if request else ""
    current_derived = url_for("auth.discord_callback", _external=True) if request else ""

    # 1. Exact match with currently derived URL
    for c in candidates:
        if c.rstrip("/").lower() == current_derived.rstrip("/").lower():
            return c

    # 2. Match host and port in candidate URL
    if current_host:
        host_without_port = current_host.split(":")[0]
        for c in candidates:
            if f"://{current_host}/" in c or c.rstrip("/").endswith(f"://{current_host}"):
                return c

        for c in candidates:
            if f"://{host_without_port}/" in c or f"://{host_without_port}:80/" in c:
                return c

        # Match hostname without port, prioritizing matching scheme (https vs http)
        is_req_https = (request and request.is_secure) or current_app.config.get("SSL_ENABLED", False)
        for c in candidates:
            c_lower = c.lower()
            if host_without_port in c_lower:
                if is_req_https and c_lower.startswith("https://"):
                    return c
                elif not is_req_https and c_lower.startswith("http://"):
                    return c

        for c in candidates:
            if host_without_port in c:
                return c

    return candidates[0]


@auth_bp.route("/login/discord", methods=["GET"])
@auth_bp.route("/auth/discord", methods=["GET"])
def discord_login():
    """Initiate Discord OAuth 2.0 OpenID/identify authentication flow."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    client_id = current_app.config.get("DISCORD_CLIENT_ID", "").strip()
    client_secret = current_app.config.get("DISCORD_CLIENT_SECRET", "").strip()

    # Verify credentials are set and not placeholder
    if not client_id or not client_secret or "your-discord" in client_id.lower():
        flash("Discord Sign-In is not configured yet. Please configure DISCORD_CLIENT_ID and DISCORD_CLIENT_SECRET in your .env file.", "error")
        return redirect(url_for("auth.login"))

    is_app = (request.args.get("source") == "app" or request.args.get("client") == "app")
    raw_state = secrets.token_urlsafe(32)
    state = f"app_{raw_state}" if is_app else raw_state
    session["discord_oauth_state"] = state
    if is_app:
        session["oauth_source"] = "app"

    redirect_uri = _get_discord_redirect_uri()
    session["discord_oauth_redirect_uri"] = redirect_uri

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "identify email",
        "state": state,
        "prompt": "consent"
    }
    auth_url = f"https://discord.com/api/oauth2/authorize?{urlencode(params)}"
    return redirect(auth_url)


@auth_bp.route("/auth/discord/callback", methods=["GET"])
def discord_callback():
    """Handle Discord OAuth 2.0 callback, user linking, and automatic account registration."""
    # 1. Check for error returned by Discord
    error = request.args.get("error")
    if error:
        flash(f"Discord sign-in was canceled or encountered an error ({error}).", "error")
        return redirect(url_for("auth.login"))

    # 2. Validate state token to prevent CSRF attacks
    expected_state = session.pop("discord_oauth_state", None)
    returned_state = request.args.get("state") or ""
    oauth_source = session.pop("oauth_source", None)
    is_app_flow = returned_state.startswith("app_") or (expected_state and str(expected_state).startswith("app_")) or (oauth_source == "app")
    if not expected_state or not returned_state or expected_state != returned_state:
        flash("Invalid Discord sign-in session state. Please try again.", "error")
        return redirect(url_for("auth.login"))

    code = request.args.get("code")
    if not code:
        flash("No authorization code received from Discord.", "error")
        return redirect(url_for("auth.login"))

    client_id = current_app.config.get("DISCORD_CLIENT_ID", "").strip()
    client_secret = current_app.config.get("DISCORD_CLIENT_SECRET", "").strip()
    redirect_uri = session.pop("discord_oauth_redirect_uri", None) or _get_discord_redirect_uri()

    # 3. Exchange authorization code for access token
    token_url = "https://discord.com/api/oauth2/token"
    token_payload = {
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri
    }
    headers = {
        "Content-Type": "application/x-www-form-urlencoded"
    }

    try:
        token_res = requests.post(token_url, data=token_payload, headers=headers, timeout=10)
        if token_res.status_code != 200:
            current_app.logger.error(f"Discord token exchange error: {token_res.status_code} - {token_res.text}")
            flash("Failed to authenticate with Discord. Please try again.", "error")
            return redirect(url_for("auth.login"))
        token_data = token_res.json()
        access_token = token_data.get("access_token")
    except Exception as exc:
        current_app.logger.error(f"Network error during Discord token exchange: {exc}")
        flash("Network error contacting Discord servers. Please try again.", "error")
        return redirect(url_for("auth.login"))

    # 4. Fetch user profile from Discord @me endpoint
    try:
        userinfo_res = requests.get(
            "https://discord.com/api/users/@me",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10
        )
        if userinfo_res.status_code != 200:
            flash("Failed to retrieve user profile from Discord.", "error")
            return redirect(url_for("auth.login"))
        userinfo = userinfo_res.json()
    except Exception as exc:
        current_app.logger.error(f"Network error retrieving Discord user info: {exc}")
        flash("Network error retrieving Discord profile.", "error")
        return redirect(url_for("auth.login"))

    discord_id = str(userinfo.get("id", "")).strip()
    discord_email = str(userinfo.get("email", "")).strip().lower() if userinfo.get("email") else ""
    discord_username = str(userinfo.get("username", "")).strip()
    discord_global_name = str(userinfo.get("global_name", "")).strip()
    display_name = discord_global_name or discord_username

    avatar_hash = userinfo.get("avatar")
    discord_avatar_url = f"https://cdn.discordapp.com/avatars/{discord_id}/{avatar_hash}.png" if avatar_hash else ""

    if not discord_id:
        flash("Discord account did not provide a valid user ID.", "error")
        return redirect(url_for("auth.login"))

    # 5. Check if user already exists with this discord_id or email
    existing_user = UserModel.get_by_discord_id(discord_id)
    if not existing_user and discord_email:
        existing_user = UserModel.get_by_email(discord_email)

    if existing_user:
        # Check if account is deactivated
        if existing_user.get("is_active", 1) == 0:
            flash("This account has been deactivated. Please contact an administrator.", "error")
            return redirect(url_for("auth.login"))

        user_db_id = existing_user["id"]
        # Link discord_id if not already linked
        if not existing_user.get("discord_id"):
            UserModel.update_discord_id(user_db_id, discord_id)
        # Update name if previously blank
        if not existing_user.get("name") and display_name:
            UserModel.update_profile(user_db_id, name=display_name)
        # Update avatar if previously blank and Discord provided one
        if not existing_user.get("profile_photo") and discord_avatar_url:
            photo_file = _download_remote_avatar(discord_avatar_url, user_id=user_db_id)
            if photo_file:
                UserModel.update_profile(user_db_id, profile_photo=photo_file)

        fresh_user = UserModel.get_by_id(user_db_id)
        AuthService.establish_session(fresh_user)
        if is_app_flow:
            app_token = AuthTokenModel.create_token(fresh_user["id"], "magic_login", duration_minutes=15)
            return render_template("auth/mobile_redirect.html", token=app_token)
        flash(f"Welcome back, {fresh_user.get('name') or fresh_user['username']}!", "success")
        return redirect(url_for("music.home"))

    # 6. New user: automatically create account taking name, email, profile photo, and 10-digit UID
    base_email = discord_email if discord_email else f"discord_{discord_id}@hybrid.local"
    unique_username = _generate_unique_username(base_email, display_name)
    photo_file = _download_remote_avatar(discord_avatar_url) if discord_avatar_url else ""
    random_password_hash = hash_password(secrets.token_urlsafe(32))
    new_uid = UserModel.generate_unique_uid()

    new_user_id = UserModel.create(
        username=unique_username,
        email=base_email,
        password_hash=random_password_hash,
        name=display_name,
        phone="",
        gender="",
        profile_photo=photo_file,
        discord_id=discord_id,
        uid=new_uid,
        subscription_plan="free",
        is_admin=False,
        is_subscribed=False,
        is_active=True
    )

    new_user = UserModel.get_by_id(new_user_id)
    AuthService.establish_session(new_user)
    if is_app_flow:
        app_token = AuthTokenModel.create_token(new_user["id"], "magic_login", duration_minutes=15)
        return render_template("auth/mobile_redirect.html", token=app_token)
    flash("Welcome to Huma! Your account was created with Discord.", "success")
    return redirect(url_for("music.home"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@csrf_protect
def forgot_password():
    """Forgot password and one-time magic direct login request page."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    if request.method == "POST":
        client_ip = request.remote_addr or "127.0.0.1"
        identifier = request.form.get("identifier", "").strip()
        if not identifier:
            flash("Please enter your email address or username.", "error")
            return render_template("auth/forgot_password.html", csrf_token=generate_csrf_token()), 400

        # Verify Dlix Bot Protection PoW challenge
        dlix_token = request.form.get("dlix-response", "").strip()
        bot_ok, bot_msg = BotDetectionService.verify_token(dlix_token, client_ip)
        if not bot_ok:
            flash(bot_msg, "error")
            return render_template("auth/forgot_password.html", identifier=identifier, csrf_token=generate_csrf_token()), 400

        if AuthService.is_password_reset_rate_limited(client_ip, identifier):
            flash("Too many password reset requests. Please wait 15 minutes before requesting again.", "error")
            return render_template("auth/forgot_password.html", identifier=identifier, csrf_token=generate_csrf_token()), 429

        AuthService.record_password_reset_attempt(client_ip, identifier)
        user = UserModel.get_by_username_or_email(identifier)
        if not user:
            flash(f"No registered account was found matching {identifier}.", "error")
            return render_template("auth/forgot_password.html", identifier=identifier, csrf_token=generate_csrf_token()), 404

        if user.get("is_active", 1) == 0:
            flash("This account has been deactivated. Please contact an administrator.", "error")
            return render_template("auth/forgot_password.html", identifier=identifier, csrf_token=generate_csrf_token()), 403

        user_email = user.get("email", "").strip()
        if not user_email:
            flash("This account does not have an email address associated with it.", "error")
            return render_template("auth/forgot_password.html", identifier=identifier, csrf_token=generate_csrf_token()), 400

        # Generate tokens strictly expiring in 15 minutes
        reset_token = AuthTokenModel.create_token(user["id"], "password_reset", duration_minutes=15)
        magic_token = AuthTokenModel.create_token(user["id"], "magic_login", duration_minutes=15)

        base_url = current_app.config.get("APP_BASE_URL", "https://pheasant-unique-blowfish.ngrok-free.app").rstrip("/")
        reset_path = url_for("auth.reset_password", token=reset_token)
        magic_login_path = url_for("auth.magic_login", token=magic_token)

        reset_url = f"{base_url}{reset_path}"
        magic_login_url = f"{base_url}{magic_login_path}"

        current_app.logger.info("=" * 60)
        current_app.logger.info(f"[PASSWORD RESET LINK] Sent for {user_email}:")
        current_app.logger.info(f"  Reset URL:       {reset_url}")
        current_app.logger.info(f"  Magic Login URL: {magic_login_url}")
        current_app.logger.info("=" * 60)

        success, err_msg = EmailService.send_password_reset_and_magic_login_email(
            user=user,
            reset_url=reset_url,
            magic_login_url=magic_login_url
        )

        if not success:
            current_app.logger.warning(f"Email delivery notice for {user_email}: {err_msg}")

        _log_auth_audit(
            "PASSWORD_RESET_REQUESTED",
            user.get("uid", ""),
            user["username"],
            "SUCCESS" if success else "FALLBACK",
            f"Reset & magic login links generated for {user_email}"
        )

        masked_email = _mask_email(user_email)
        flash(
            f"A password reset link and a one-time direct login link have been dispatched to {masked_email}. "
            f"Both links expire within 15 minutes. (If you don't see it within a minute, please check your Spam/Junk folder.)",
            "success"
        )
        return redirect(url_for("auth.login"))

    return render_template("auth/forgot_password.html", csrf_token=generate_csrf_token())


@auth_bp.route("/login/magic", methods=["GET"])
@auth_bp.route("/auth/magic-login", methods=["GET"])
def magic_login():
    """Handle one-time magic direct sign-in without a password."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    token = request.args.get("token", "").strip()
    if not token:
        flash("Missing or invalid login token.", "error")
        return redirect(url_for("auth.forgot_password"))

    valid, message, user = AuthTokenModel.verify_and_consume_token(token, "magic_login")
    if not valid or not user:
        flash(message or "This direct login link has expired or has already been used.", "error")
        return redirect(url_for("auth.forgot_password"))

    AuthService.establish_session(user)
    _log_auth_audit(
        "MAGIC_LOGIN",
        user.get("uid", ""),
        user["username"],
        "SUCCESS",
        "Logged in via one-time magic link (link consumed)"
    )
    flash(f"Welcome back, {user.get('name') or user['username']}! You have signed in with your one-time link.", "success")
    return redirect(url_for("music.home"))


@auth_bp.route("/reset-password", methods=["GET", "POST"])
@csrf_protect
def reset_password():
    """Password reset form and submission."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    token = request.args.get("token") or request.form.get("token", "").strip()
    if not token:
        flash("Missing password reset token.", "error")
        return redirect(url_for("auth.forgot_password"))

    # Verify token validity without consuming on initial GET
    valid, message, token_data = AuthTokenModel.verify_token_peek(token, "password_reset")
    if not valid or not token_data:
        flash(message or "This password reset link has expired or has already been used.", "error")
        return redirect(url_for("auth.forgot_password"))

    user = token_data["user"]

    if request.method == "POST":
        client_ip = request.remote_addr or "127.0.0.1"

        # Verify Dlix Bot Protection PoW challenge
        dlix_token = request.form.get("dlix-response", "").strip()
        bot_ok, bot_msg = BotDetectionService.verify_token(dlix_token, client_ip)
        if not bot_ok:
            flash(bot_msg, "error")
            return render_template("auth/reset_password.html", token=token, user=user, csrf_token=generate_csrf_token()), 400

        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm") or request.form.get("confirm_password") or ""

        if password != password_confirm:
            flash("Passwords do not match.", "error")
            return render_template("auth/reset_password.html", token=token, user=user, csrf_token=generate_csrf_token()), 400

        valid_p, err_p = validate_password(password)
        if not valid_p:
            flash(err_p, "error")
            return render_template("auth/reset_password.html", token=token, user=user, csrf_token=generate_csrf_token()), 400

        # Consume token atomically
        consumed, consume_msg, _ = AuthTokenModel.verify_and_consume_token(token, "password_reset")
        if not consumed:
            flash(consume_msg or "Failed to validate reset token.", "error")
            return redirect(url_for("auth.forgot_password"))

        # Update password
        UserModel.update_password(user["id"], hash_password(password))

        # Invalidate any other active tokens for this user for safety
        AuthTokenModel.invalidate_user_tokens(user["id"])

        _log_auth_audit(
            "PASSWORD_RESET_COMPLETED",
            user.get("uid", ""),
            user["username"],
            "SUCCESS",
            "Password changed successfully via reset link"
        )

        flash("Your password has been successfully reset! You can now log in with your new password.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", token=token, user=user, csrf_token=generate_csrf_token())




@auth_bp.route("/api/csrf-token", methods=["GET"])
def get_csrf_token():
    """Return an active CSRF token for dynamic AJAX requests."""
    return jsonify({"csrf_token": generate_csrf_token()})


@auth_bp.route("/dlix.js")
def dlix_js_proxy():
    """Proxy or serve dlix.js locally so it works seamlessly over localhost, LAN, and HTTPS/ngrok."""
    try:
        resp = requests.get("http://localhost:8000/dlix.js", timeout=3)
        if resp.status_code == 200:
            return Response(
                resp.content,
                status=200,
                headers={"Content-Type": "application/javascript; charset=utf-8", "Cache-Control": "no-cache, no-store, must-revalidate"}
            )
    except Exception:
        pass

    dlix_file = Path("C:/Users/User/Desktop/Dlix/static/dlix.js")
    if dlix_file.exists():
        return send_file(str(dlix_file), mimetype="application/javascript")
    return Response("// dlix.js unavailable", status=503, headers={"Content-Type": "application/javascript"})


@auth_bp.route("/api/v1/challenge", methods=["GET", "POST"])
def dlix_challenge_proxy():
    """Forward challenge request to local Dlix service, ensuring origin and CORS headers are handled."""
    try:
        url = "http://localhost:8000/api/v1/challenge"
        headers = {k: v for k, v in request.headers if k.lower() not in ("host", "content-length")}
        if not headers.get("origin") and request.headers.get("referer"):
            headers["origin"] = request.headers.get("referer")

        resp = requests.request(
            method=request.method,
            url=url,
            params=request.args,
            data=request.get_data(),
            headers=headers,
            timeout=5
        )
        return Response(
            resp.content,
            status=resp.status_code,
            headers={
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
                "ngrok-skip-browser-warning": "true"
            }
        )
    except Exception as e:
        return jsonify({"error": "dlix_proxy_error", "message": str(e)}), 502


@auth_bp.route("/api/v1/solve", methods=["POST"])
def dlix_solve_proxy():
    """Forward solution payload to local Dlix service."""
    try:
        url = "http://localhost:8000/api/v1/solve"
        headers = {k: v for k, v in request.headers if k.lower() not in ("host", "content-length")}
        resp = requests.post(
            url,
            data=request.get_data(),
            headers=headers,
            timeout=5
        )
        return Response(
            resp.content,
            status=resp.status_code,
            headers={
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
                "ngrok-skip-browser-warning": "true"
            }
        )
    except Exception as e:
        return jsonify({"error": "dlix_proxy_error", "message": str(e)}), 502



@auth_bp.route("/api/auth/login", methods=["POST"])
def api_login():
    """Mobile / REST authentication endpoint. Establishes session cookie for native client."""
    data = request.get_json(silent=True) or request.form or {}
    identifier = (data.get("identifier") or data.get("username") or "").strip()
    password = data.get("password", "")
    remember_me = bool(data.get("remember_me", True))
    client_ip = request.remote_addr or "127.0.0.1"

    success, message, user = AuthService.authenticate_user(
        identifier=identifier,
        password=password,
        client_ip=client_ip
    )

    if success and user:
        AuthService.establish_session(user, remember_me=remember_me)
        return jsonify({
            "success": True,
            "message": f"Welcome back, {user['username']}!",
            "user": {
                "id": user["id"],
                "uid": user.get("uid", ""),
                "username": user["username"],
                "name": user.get("name", ""),
                "email": user.get("email", ""),
                "phone": user.get("phone", ""),
                "gender": user.get("gender", ""),
                "profile_photo": user.get("profile_photo", ""),
                "subscription_plan": user.get("subscription_plan", "free"),
                "is_admin": bool(user.get("is_admin", 0)),
                "is_subscribed": bool(user.get("is_subscribed", 0))
            }
        })

    return jsonify({"success": False, "error": message or "Invalid credentials."}), 401


@auth_bp.route("/api/auth/token-login", methods=["POST"])
def api_token_login():
    """Mobile / REST login via one-time magic token from OAuth deep link."""
    data = request.get_json(silent=True) or request.form or {}
    token = (data.get("token") or "").strip()
    if not token:
        return jsonify({"success": False, "error": "Missing token."}), 400

    valid, message, user = AuthTokenModel.verify_and_consume_token(token, "magic_login")
    if not valid or not user:
        return jsonify({"success": False, "error": message or "Invalid or expired token."}), 401

    AuthService.establish_session(user, remember_me=True)
    return jsonify({
        "success": True,
        "message": f"Welcome back, {user['username']}!",
        "user": {
            "id": user["id"],
            "uid": user.get("uid", ""),
            "username": user["username"],
            "name": user.get("name", ""),
            "email": user.get("email", ""),
            "phone": user.get("phone", ""),
            "gender": user.get("gender", ""),
            "profile_photo": user.get("profile_photo", ""),
            "subscription_plan": user.get("subscription_plan", "free"),
            "is_admin": bool(user.get("is_admin", 0)),
            "is_subscribed": bool(user.get("is_subscribed", 0))
        }
    })


@auth_bp.route("/api/auth/register", methods=["POST"])
def api_register():
    """Mobile / REST user registration endpoint."""
    data = request.get_json(silent=True) or request.form or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip()
    password = data.get("password", "")
    password_confirm = data.get("password_confirm") or password
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    gender = (data.get("gender") or "").strip()

    success, message, user = AuthService.register_user(
        username=username,
        email=email,
        password=password,
        password_confirm=password_confirm,
        name=name,
        phone=phone,
        gender=gender
    )

    if success and user:
        AuthService.establish_session(user, remember_me=True)
        return jsonify({
            "success": True,
            "message": message,
            "user": {
                "id": user["id"],
                "uid": user.get("uid", ""),
                "username": user["username"],
                "name": user.get("name", ""),
                "email": user.get("email", ""),
                "phone": user.get("phone", ""),
                "gender": user.get("gender", ""),
                "subscription_plan": user.get("subscription_plan", "free"),
                "is_admin": False,
                "is_subscribed": False
            }
        }), 201

    return jsonify({"success": False, "error": message or "Registration failed."}), 400


@auth_bp.route("/api/auth/logout", methods=["POST", "GET"])
def api_logout():
    """Mobile sign-out endpoint to invalidate user session."""
    AuthService.logout()
    return jsonify({"success": True, "message": "Signed out successfully."})


@auth_bp.route("/api/auth/me", methods=["GET"])
@login_required
def api_current_user():
    """Fetch current logged-in user profile details for mobile sync."""
    user_id = session.get("user_id")
    user = UserModel.get_by_id(user_id)
    if not user:
        return jsonify({"success": False, "error": "User record not found."}), 404

    return jsonify({
        "success": True,
        "user": {
            "id": user["id"],
            "uid": user.get("uid", ""),
            "username": user["username"],
            "name": user.get("name", ""),
            "email": user.get("email", ""),
            "phone": user.get("phone", ""),
            "gender": user.get("gender", ""),
            "profile_photo": user.get("profile_photo", ""),
            "subscription_plan": user.get("subscription_plan", "free"),
            "is_admin": bool(user.get("is_admin", 0)),
            "is_subscribed": bool(user.get("is_subscribed", 0))
        }
    })


@auth_bp.route("/api/auth/update-account", methods=["POST"])
@login_required
@csrf_protect
def api_update_account():
    """Update profile information or password from the mobile settings screen."""
    user_id = session.get("user_id")
    user = UserModel.get_by_id(user_id)
    if not user:
        return jsonify({"success": False, "error": "User record not found."}), 404

    data = request.get_json(silent=True) or request.form or {}
    name = (data.get("name") or "").strip() if "name" in data else None
    username = (data.get("username") or "").strip() if "username" in data else None
    email = (data.get("email") or "").strip() if "email" in data else None
    phone = (data.get("phone") or "").strip() if "phone" in data else None
    gender = (data.get("gender") or "").strip() if "gender" in data else None
    current_password = data.get("current_password")
    new_password = data.get("new_password")

    # If updating username, check uniqueness
    if username and username != user["username"]:
        valid_u, err_u = validate_username(username)
        if not valid_u:
            return jsonify({"success": False, "error": err_u}), 400
        if UserModel.is_username_taken(username, exclude_id=user_id):
            return jsonify({"success": False, "error": "Username already taken."}), 400

    # If updating email, check uniqueness
    if email and email.lower() != (user.get("email") or "").lower():
        valid_e, err_e = validate_email(email)
        if not valid_e:
            return jsonify({"success": False, "error": err_e}), 400
        if UserModel.is_email_taken(email, exclude_id=user_id):
            return jsonify({"success": False, "error": "Email already in use."}), 400

    # If updating password
    if current_password or new_password:
        if not current_password or not new_password:
            return jsonify({"success": False, "error": "Both current and new password are required."}), 400
        if not verify_password(user["password_hash"], current_password):
            return jsonify({"success": False, "error": "Current password is incorrect."}), 400
        valid_p, err_p = validate_password(new_password)
        if not valid_p:
            return jsonify({"success": False, "error": err_p}), 400
        UserModel.update_password(user_id, hash_password(new_password))

    UserModel.update_profile(
        user_id=user_id,
        name=name,
        username=username,
        email=email,
        phone=phone,
        gender=gender
    )

    updated_user = UserModel.get_by_id(user_id)
    session["username"] = updated_user["username"]
    session["name"] = updated_user.get("name", "")

    return jsonify({
        "success": True,
        "message": "Account info updated successfully.",
        "user": {
            "id": updated_user["id"],
            "uid": updated_user.get("uid", ""),
            "username": updated_user["username"],
            "name": updated_user.get("name", ""),
            "email": updated_user.get("email", ""),
            "phone": updated_user.get("phone", ""),
            "gender": updated_user.get("gender", ""),
            "profile_photo": updated_user.get("profile_photo", ""),
            "avatar_url": f"/api/users/{updated_user['id']}/avatar",
            "subscription_plan": updated_user.get("subscription_plan", "free"),
            "is_admin": bool(updated_user.get("is_admin", 0)),
            "is_subscribed": True
        }
    })


@auth_bp.route("/api/auth/upload-avatar", methods=["POST"])
@login_required
@csrf_protect
def api_upload_avatar():
    """Upload or update profile photo from mobile app or REST client."""
    user_id = session["user_id"]
    file = request.files.get("profile_photo") or request.files.get("avatar")
    filename = None

    if file and file.filename:
        filename = _save_avatar_file(file, user_id=user_id)
    else:
        data = request.get_json(silent=True) or {}
        b64 = data.get("image_base64")
        if b64:
            import base64
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            try:
                raw_bytes = base64.b64decode(b64)
                filename = f"avatar_{user_id}_{secrets.token_hex(8)}.jpg"
                save_path = Path(current_app.config["AVATARS_FOLDER"]) / filename
                save_path.parent.mkdir(parents=True, exist_ok=True)
                with open(save_path, "wb") as f:
                    f.write(raw_bytes)
            except Exception as e:
                return jsonify({"success": False, "error": f"Failed to process image data: {e}"}), 400

    if not filename:
        return jsonify({"success": False, "error": "No image data provided or invalid file format."}), 400

    user = UserModel.get_by_id(user_id)
    if user and user.get("profile_photo"):
        _delete_avatar_file(user["profile_photo"])

    UserModel.update_profile(user_id, profile_photo=filename)
    session["profile_photo"] = filename

    return jsonify({
        "success": True,
        "message": "Profile photo updated successfully.",
        "profile_photo": filename,
        "avatar_url": f"/api/users/{user_id}/avatar"
    })


@auth_bp.route("/api/auth/forgot-password", methods=["POST"])
def api_forgot_password():
    """Request a password reset link from the mobile app."""
    data = request.get_json(silent=True) or request.form or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"success": False, "error": "Email address is required."}), 400

    user = UserModel.get_by_email(email)
    if not user:
        return jsonify({
            "success": True,
            "message": "If an account exists with this email address, a password reset link has been dispatched."
        })

    token = AuthTokenModel.generate_token(user["id"], purpose="password_reset", expiry_hours=2)
    base_url = current_app.config.get("APP_BASE_URL", "https://pheasant-unique-blowfish.ngrok-free.app").rstrip("/")
    reset_path = url_for("auth.reset_password", token=token)
    reset_url = f"{base_url}{reset_path}"

    current_app.logger.info("=" * 60)
    current_app.logger.info(f"[MOBILE APP PASSWORD RESET LINK] {user['email']}:")
    current_app.logger.info(f"  Reset URL: {reset_url}")
    current_app.logger.info("=" * 60)

    try:
        EmailService.send_password_reset_email(user["email"], user["username"], reset_url)
    except Exception as exc:
        current_app.logger.warning(f"Could not send reset email: {exc}")

    return jsonify({
        "success": True,
        "message": "A password reset link has been dispatched to your email address.",
        "reset_url": reset_url
    })


