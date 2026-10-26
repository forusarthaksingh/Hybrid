"""
Application-wide custom error handlers for 400, 401, 403, 404, 413, 429, and 500.
Returns JSON for API requests and styled dark-themed templates for browser requests.
"""

import logging
from flask import Blueprint, render_template, request, jsonify

logger = logging.getLogger("hybrid.errors")
errors_bp = Blueprint("errors", __name__)


def handle_error(code: int, title: str, message: str, exc=None):
    """Unified handler supporting both JSON API and HTML views."""
    if exc:
        logger.error(f"HTTP {code} error encountered: {exc}", exc_info=(code == 500))

    if request.is_json or request.path.startswith("/api/") or request.path.startswith("/admin/api/"):
        return jsonify({"success": False, "error": message}), code

    return render_template(
        f"errors/{code}.html" if code in (400, 401, 403, 404, 413, 429, 500) else "errors/500.html",
        error_code=code,
        error_title=title,
        error_message=message
    ), code


@errors_bp.app_errorhandler(400)
def bad_request(e):
    desc = getattr(e, "description", "The server could not understand your request.")
    return handle_error(400, "Bad Request", desc, e)


@errors_bp.app_errorhandler(401)
def unauthorized(e):
    return handle_error(401, "Authentication Required", "You must be logged in to view this resource.", e)


@errors_bp.app_errorhandler(403)
def forbidden(e):
    desc = getattr(e, "description", "You do not have permission to access this resource.")
    return handle_error(403, "Access Forbidden", desc, e)


@errors_bp.app_errorhandler(404)
def not_found(e):
    return handle_error(404, "Page Not Found", "The requested page or audio track could not be found.", e)


@errors_bp.app_errorhandler(413)
def request_entity_too_large(e):
    return handle_error(
        413,
        "File Too Large",
        "The uploaded audio file exceeds the configured server size limit.",
        e
    )


@errors_bp.app_errorhandler(429)
def too_many_requests(e):
    return handle_error(
        429,
        "Too Many Requests",
        "Rate limit exceeded. Please slow down and try again later.",
        e
    )


@errors_bp.app_errorhandler(500)
def internal_server_error(e):
    return handle_error(
        500,
        "Server Error",
        "An unexpected error occurred. Our team has logged the details.",
        e
    )
