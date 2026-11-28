"""
Route decorators for authentication, admin privileges, and CSRF protection.
"""

from functools import wraps
from typing import Callable
from flask import session, request, redirect, url_for, flash, jsonify, abort, current_app
from models.user import UserModel
from utils.security import validate_csrf_token


def login_required(f: Callable) -> Callable:
    """Decorator to enforce that the user is logged in and the account is active."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "Authentication required."}), 401
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        # Ensure account exists and is not deactivated
        user = UserModel.get_by_id(user_id)
        if not user or user.get("is_active", 1) == 0:
            session.clear()
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "This account has been deactivated."}), 403
            flash("This account has been deactivated. Please contact an administrator.", "error")
            return redirect(url_for("auth.login"))

        # Check read-only impersonation mode
        if session.get("impersonating_user_id") and request.method in ("POST", "PUT", "DELETE", "PATCH") and not request.path.startswith("/admin") and not request.path.startswith("/api/player/heartbeat"):
            return jsonify({"success": False, "error": "Customer Support Impersonation is in Read-Only mode. Mutations are blocked."}), 403

        return f(*args, **kwargs)
    return decorated_function


def admin_required(f: Callable) -> Callable:
    """Decorator to enforce that the user is logged in AND is an active administrator verified in the database."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            if request.is_json or request.path.startswith("/admin/api/"):
                return jsonify({"success": False, "error": "Administrator authentication required."}), 401
            return redirect(url_for("admin.login", next=request.url))

        # Check admin flag directly from database on every request to prevent privilege bypass
        user = UserModel.get_by_id(user_id)
        if not user or user.get("is_active", 1) == 0 or not user.get("is_admin"):
            session.clear()
            current_app.logger.warning(
                f"[SECURITY ALERT] Unauthorized admin access attempt from IP {request.remote_addr} "
                f"for user ID {user_id} on {request.path}"
            )
            if request.is_json or request.path.startswith("/admin/api/"):
                return jsonify({"success": False, "error": "Access denied: Administrator privileges required."}), 403
            abort(403)

        session["is_admin"] = True
        return f(*args, **kwargs)
    return decorated_function


def csrf_protect(f: Callable) -> Callable:
    """Decorator to validate CSRF token on state-changing requests."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            # If testing with CSRF disabled
            if current_app.config.get("TESTING") and not current_app.config.get("WTF_CSRF_ENABLED", True):
                return f(*args, **kwargs)

            # Direct API requests from verified native client
            if request.headers.get("X-App-Client") == "HybridMusic":
                return f(*args, **kwargs)

            # Check header first (common for fetch/AJAX), then form field
            token = (
                request.headers.get("X-CSRF-Token")
                or request.headers.get("X-CSRFToken")
                or request.form.get("csrf_token")
            )

            # If JSON body contains csrf_token
            if not token and request.is_json:
                data = request.get_json(silent=True) or {}
                token = data.get("csrf_token")

            if not validate_csrf_token(token):
                if request.is_json or request.path.startswith("/api/"):
                    return jsonify({
                        "success": False,
                        "error": "Invalid or expired CSRF token. Please refresh the page."
                    }), 400
                abort(400, description="CSRF token validation failed. Please submit the form again.")

        return f(*args, **kwargs)
    return decorated_function
