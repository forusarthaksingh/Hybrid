"""
Authentication routes for signup, login, logout, and CSRF token endpoints.
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from services.auth_service import AuthService
from utils.security import generate_csrf_token
from utils.decorators import csrf_protect

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/signup", methods=["GET", "POST"])
@csrf_protect
def signup():
    """User registration view and handler."""
    if session.get("user_id"):
        return redirect(url_for("music.home"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        success, message, user = AuthService.register_user(
            username=username,
            email=email,
            password=password,
            password_confirm=password_confirm
        )

        if success and user:
            AuthService.establish_session(user)
            flash("Welcome to Hybrid! Your account was created successfully.", "success")
            return redirect(url_for("music.home"))

        flash(message or "Registration failed.", "error")
        return render_template(
            "auth/signup.html",
            username=username,
            email=email,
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

        success, message, user = AuthService.authenticate_user(
            identifier=identifier,
            password=password,
            client_ip=client_ip
        )

        if success and user:
            AuthService.establish_session(user, remember_me=remember_me)
            flash(f"Welcome back, {user['username']}!", "success")

            # Validate next URL redirect target to prevent open redirect
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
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


@auth_bp.route("/api/csrf-token", methods=["GET"])
def get_csrf_token():
    """Return an active CSRF token for dynamic AJAX requests."""
    return jsonify({"csrf_token": generate_csrf_token()})
