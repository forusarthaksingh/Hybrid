"""
Admin dashboard and system management routes.
Provides metrics, user monitoring, and atomic user cleanup.
"""

from pathlib import Path
from flask import (
    Blueprint, render_template, request, redirect, url_for,
    flash, jsonify, session, abort, current_app
)
from models.user import UserModel
from models.song import SongModel
from models.playlist import PlaylistModel
from services.auth_service import AuthService
from services.audio_service import AudioService
from utils.decorators import admin_required, csrf_protect
from utils.security import generate_csrf_token

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/login", methods=["GET", "POST"])
@csrf_protect
def login():
    """Admin-specific login portal."""
    if session.get("user_id") and session.get("is_admin"):
        return redirect(url_for("admin.dashboard"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        client_ip = request.remote_addr or "127.0.0.1"

        success, msg, user = AuthService.authenticate_user(
            identifier=identifier,
            password=password,
            client_ip=client_ip
        )

        if success and user:
            if not user.get("is_admin"):
                flash("Access denied: You do not have administrator permissions.", "error")
                return render_template("admin/login.html", csrf_token=generate_csrf_token()), 403

            AuthService.establish_session(user)
            flash(f"Welcome to the Admin Dashboard, {user['username']}.", "success")
            return redirect(url_for("admin.dashboard"))

        flash(msg or "Invalid admin credentials.", "error")
        return render_template("admin/login.html", csrf_token=generate_csrf_token()), 400

    return render_template("admin/login.html", csrf_token=generate_csrf_token())


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    """Admin dashboard overview showing system health, storage, and user list."""
    total_users = UserModel.count_all()
    total_songs = SongModel.count_all()
    total_playlists = PlaylistModel.count_all()
    storage_bytes = SongModel.get_storage_usage()
    storage_mb = round(storage_bytes / (1024 * 1024), 2)

    users = UserModel.list_all()

    return render_template(
        "admin/dashboard.html",
        total_users=total_users,
        total_songs=total_songs,
        total_playlists=total_playlists,
        storage_mb=storage_mb,
        users=users,
        current_admin_id=session["user_id"],
        csrf_token=generate_csrf_token()
    )


@admin_bp.route("/api/users/<int:user_id>", methods=["DELETE", "POST"])
@admin_required
@csrf_protect
def delete_user(user_id: int):
    """
    Atomically delete a user, cascading through playlists, songs,
    and physically removing all associated audio and cover files from disk.
    Admin cannot delete their own active account.
    """
    current_admin_id = session.get("user_id")
    if user_id == current_admin_id:
        return jsonify({
            "success": False,
            "error": "Security safeguard: You cannot delete your own administrator account."
        }), 400

    target_user = UserModel.get_by_id(user_id)
    if not target_user:
        return jsonify({"success": False, "error": "User does not exist."}), 404

    # 1. Gather all user's songs to clean up their physical files
    user_songs = SongModel.list_by_owner(user_id)
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    covers_dir = Path(current_app.config["COVERS_FOLDER"])

    for s in user_songs:
        try:
            if s.get("filename"):
                file_path = upload_dir / s["filename"]
                if file_path.exists():
                    file_path.unlink()
            if s.get("cover_filename"):
                cover_path = covers_dir / s["cover_filename"]
                if cover_path.exists():
                    cover_path.unlink()
        except OSError as err:
            current_app.logger.warning(f"Error removing user asset during purge: {err}")

    # 2. Delete user from database (cascades to songs, playlists, playlist_songs)
    UserModel.delete(user_id)
    _log_admin_audit("DELETE", target_user.get("uid", ""), target_user["username"], "SUCCESS", "Account and media assets permanently purged")

    return jsonify({
        "success": True,
        "message": f"User '{target_user['username']}' and all associated assets have been permanently deleted."
    })


@admin_bp.route("/api/users/<int:user_id>/subscription", methods=["POST", "PUT"])
@admin_required
@csrf_protect
def toggle_subscription(user_id: int):
    """
    Grant or revoke subscription plans (Free, ₹59 Standard, ₹129 VIP Pro) for a user account.
    """
    target_user = UserModel.get_by_id(user_id)
    if not target_user:
        return jsonify({"success": False, "error": "User does not exist."}), 404

    data = request.get_json(silent=True) or request.form

    if "plan" in data:
        plan_req = str(data.get("plan", "")).strip().lower()
        if plan_req in ("plan_129", "129", "pro", "vip"):
            new_plan = "plan_129"
            new_status = True
            action_text = "granted VIP Pro Plan (₹129/mo)"
        elif plan_req in ("plan_59", "59", "standard"):
            new_plan = "plan_59"
            new_status = True
            action_text = "granted Standard Plan (₹59/mo)"
        else:
            new_plan = "free"
            new_status = False
            action_text = "subscription revoked (reverted to Free)"
        UserModel.set_subscription_plan(user_id, new_plan)
    elif "is_subscribed" in data:
        raw_val = data.get("is_subscribed")
        if isinstance(raw_val, str):
            new_status = raw_val.lower() in ("true", "1", "yes")
        else:
            new_status = bool(raw_val)
        new_plan = "plan_59" if new_status else "free"
        UserModel.set_subscription_plan(user_id, new_plan)
        action_text = "granted Standard Plan (₹59/mo)" if new_status else "subscription revoked (Free)"
    else:
        current_sub = bool(target_user.get("is_subscribed", 0))
        new_status = not current_sub
        new_plan = "plan_59" if new_status else "free"
        UserModel.set_subscription_plan(user_id, new_plan)
        action_text = "granted Standard Plan (₹59/mo)" if new_status else "subscription revoked (Free)"

    current_app.logger.info(f"Admin {session.get('username')} updated subscription for user {target_user['username']} to plan '{new_plan}'")
    _log_admin_audit("SET_MEMBERSHIP", target_user.get("uid", ""), target_user["username"], "SUCCESS", f"Plan set to {new_plan}")
    return jsonify({
        "success": True,
        "is_subscribed": new_status,
        "subscription_plan": new_plan,
        "message": f"User '{target_user['username']}' {action_text}."
    })


def _log_admin_audit(action: str, uid: str, username: str, result: str, details: str):
    """Log structured administrative command audit trail to application logs and hybrid.log."""
    from datetime import datetime
    log_msg = f"[COMMAND AUDIT] [ACTION: {action}] [UID: {uid}] [USER: {username}] [RESULT: {result}] [DETAILS: {details}]"
    current_app.logger.info(log_msg)
    try:
        log_file = Path(current_app.config["BASE_DIR"]) / "hybrid.log"
        with open(log_file, "a", encoding="utf-8") as f:
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{ts}] [INFO] [AUDIT]: {log_msg}\n")
    except Exception:
        pass


@admin_bp.route("/api/users/<int:user_id>/status", methods=["POST"])
@admin_bp.route("/api/users/uid/<uid>/status", methods=["POST"])
@admin_required
@csrf_protect
def toggle_user_status(user_id: int = None, uid: str = None):
    """Deactivate or reactivate a user account directly."""
    current_admin_id = session.get("user_id")
    target_user = UserModel.get_by_uid(uid) if uid else UserModel.get_by_id(user_id)
    if not target_user:
        return jsonify({"success": False, "error": "User does not exist."}), 404

    if target_user["id"] == current_admin_id:
        return jsonify({"success": False, "error": "Safeguard: You cannot deactivate your own active admin session."}), 400

    data = request.get_json(silent=True) or request.form
    if "is_active" in data:
        raw_val = data.get("is_active")
        new_active = (raw_val in (True, 1, "1", "true", "True"))
    else:
        new_active = not bool(target_user.get("is_active", 1))

    user_uid = target_user.get("uid", "")
    UserModel.set_active_status_by_uid(user_uid, new_active)
    action_label = "REACTIVATED" if new_active else "DEACTIVATED"

    _log_admin_audit(action_label, user_uid, target_user["username"], "SUCCESS", f"Account active status changed to {1 if new_active else 0}")

    return jsonify({
        "success": True,
        "is_active": new_active,
        "message": f"User '{target_user['username']}' (UID: {user_uid}) has been {action_label.lower()}."
    })


