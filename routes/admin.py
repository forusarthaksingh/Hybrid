"""
Admin dashboard, system commands terminal, security operations, and user management.
Provides zero-trust direct actions, live stream monitoring, backup creation, and audit logging.
"""

import re
import secrets
from pathlib import Path
from typing import Dict, Any, List
from flask import (
    Blueprint, render_template, request, redirect, url_for,
    flash, jsonify, session, abort, current_app, send_file
)
from models.user import UserModel
from models.song import SongModel
from models.playlist import PlaylistModel
from models.audit import AuditLogModel
from models.feature_flag import FeatureFlag
from models.notification import NotificationModel
from models.recommendation import RecommendationOverrideModel
from services.auth_service import AuthService
from services.backup_service import BackupService
from services.stream_monitor import StreamMonitor
from services.youtube_service import YouTubeService
from services.bot_detection_service import BotDetectionService
from utils.decorators import admin_required, csrf_protect
from utils.security import generate_csrf_token, hash_password

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _log_admin_audit(action: str, target_uid: str, username: str, result: str, details: str, command: str = ""):
    """Log structured administrative command audit trail to database and file."""
    admin_id = session.get("user_id")
    admin_username = session.get("username", "admin")
    ip_addr = request.remote_addr or "127.0.0.1"

    # 1. Insert into persistent database audit table
    try:
        AuditLogModel.log(
            admin_id=admin_id,
            admin_username=admin_username,
            action=action,
            target_uid=target_uid or "",
            command=command or "",
            details=f"[{result}] {details}",
            ip_address=ip_addr
        )
    except Exception as e:
        current_app.logger.warning(f"Could not persist audit log to DB: {e}")

    # 2. Append to hybrid.log
    log_msg = f"[ADMIN AUDIT] [ADMIN: {admin_username}] [ACTION: {action}] [UID: {target_uid}] [USER: {username}] [{result}] {details}"
    current_app.logger.info(log_msg)
    try:
        log_file = Path(current_app.config["BASE_DIR"]) / "hybrid.log"
        with open(log_file, "a", encoding="utf-8") as f:
            from datetime import datetime
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{ts}] [AUDIT] {log_msg}\n")
    except Exception:
        pass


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

        # Verify Dlix Bot Protection PoW challenge
        dlix_token = request.form.get("dlix-response", "").strip()
        bot_ok, bot_msg = BotDetectionService.verify_token(dlix_token, client_ip)
        if not bot_ok:
            flash(bot_msg, "error")
            return render_template("admin/login.html", csrf_token=generate_csrf_token()), 400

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
            _log_admin_audit("LOGIN", user.get("uid", ""), user["username"], "SUCCESS", "Admin portal login authenticated")
            flash(f"Welcome to the Admin Dashboard, {user['username']}.", "success")
            return redirect(url_for("admin.dashboard"))

        flash(msg or "Invalid admin credentials.", "error")
        return render_template("admin/login.html", csrf_token=generate_csrf_token()), 400

    return render_template("admin/login.html", csrf_token=generate_csrf_token())


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    """Admin dashboard overview showing system health, terminal, and user management."""
    total_users = UserModel.count_all()
    total_songs = SongModel.count_all()
    total_playlists = PlaylistModel.count_all()
    storage_bytes = SongModel.get_storage_usage()
    storage_mb = round(storage_bytes / (1024 * 1024), 2)

    users = UserModel.list_all()
    active_streams = StreamMonitor.get_all_active_streams()
    recent_audits = AuditLogModel.list_recent(limit=30)
    feature_flags = FeatureFlag.get_all()
    recommendation_overrides = RecommendationOverrideModel.list_all()

    base_dir = Path(current_app.config["BASE_DIR"])
    latest_backup = BackupService.get_latest_backup(base_dir)
    backup_info = None
    if latest_backup and latest_backup.exists():
        backup_info = {
            "name": latest_backup.name,
            "size_mb": round(latest_backup.stat().st_size / (1024 * 1024), 2),
            "created_at": latest_backup.stat().st_mtime
        }

    return render_template(
        "admin/dashboard.html",
        total_users=total_users,
        total_songs=total_songs,
        total_playlists=total_playlists,
        storage_mb=storage_mb,
        users=users,
        active_streams=active_streams,
        recent_audits=recent_audits,
        feature_flags=feature_flags,
        recommendation_overrides=recommendation_overrides,
        backup_info=backup_info,
        current_admin_id=session["user_id"],
        csrf_token=generate_csrf_token()
    )


@admin_bp.route("/lyrics")
@admin_required
def lyrics_manager():
    """Admin dedicated page for managing song download links and refreshing synced lyrics."""
    all_songs = SongModel.list_all()
    formatted = []
    with_lyrics = 0
    with_source = 0

    for s in all_songs:
        has_lyr = bool(s.get("lyrics") and str(s.get("lyrics")).strip() not in ("", "[]", "null"))
        has_src = bool(s.get("source_url"))
        if has_lyr:
            with_lyrics += 1
        if has_src:
            with_source += 1

        formatted.append({
            "id": s["id"],
            "title": s["title"],
            "artist": s["artist"],
            "album": s.get("album", "Web Import"),
            "duration": s.get("duration", 0),
            "source_url": s.get("source_url", ""),
            "has_lyrics": has_lyr,
            "cover_url": url_for("music.song_cover", song_id=s["id"])
        })

    return render_template(
        "admin/lyrics_manager.html",
        songs=formatted,
        total_songs=len(formatted),
        with_lyrics=with_lyrics,
        with_source=with_source,
        csrf_token=generate_csrf_token()
    )


# =========================================================================
# System Commands Terminal API
# =========================================================================

@admin_bp.route("/api/terminal/execute", methods=["POST"])
@admin_required
@csrf_protect
def terminal_execute():
    """
    Execute an admin command via the interactive UID-Targeted System Terminal.
    Commands format: <cmd> [uid] [args...]
    """
    data = request.get_json(silent=True) or request.form
    raw_cmd = data.get("command", "").strip()
    if not raw_cmd:
        return jsonify({"success": False, "output": "Terminal: Empty command entered."}), 400

    parts = raw_cmd.split()
    cmd = parts[0].lower()
    args = parts[1:]

    current_admin_id = session.get("user_id")
    admin_user = session.get("username", "admin")

    try:
        # 1. HELP
        if cmd in ("help", "?"):
            output = (
                "=== HYBRID SYSTEM TERMINAL MANUAL ===\n\n"
                "UID-TARGETED DIRECT ACTIONS:\n"
                "  info <uid>                  Display complete diagnostic profile for 10-digit UID\n"
                "  logout <uid>                Instantly invalidate all active sessions across devices\n"
                "  invalidate <uid>            Alias for logout (force cycle session version)\n"
                "  reset-pass <uid> [newpass]  Reset password, force logout devices, return credentials\n"
                "  refresh-token <uid>         Rotate security tokens & cycle session authorization\n"
                "  status <uid>                Live stream monitoring & audio telemetry for UID\n"
                "  override <uid> <k=v ...>    Direct database override (plan, is_active, name, email)\n"
                "  impersonate <uid>           Enter safe read-only customer support UI view for UID\n\n"
                "VALUE-ADD OPERATIONS:\n"
                "  streams                     List all currently connected live audio streams\n"
                "  blast <target> <msg>        Broadcast in-app alert (targets: all, plan_129, plan_59, free, <uid>)\n"
                "  lyrics-refresh <song_id>    Re-download fresh synced lyrics for a specific track\n"
                "  lyrics-refresh-all          Batch re-download lyrics for all tracks with stored links\n"
                "  backup                      Create full system & songs ZIP archive (deletes old)\n"
                "  audit [limit]               View recent administrative action logs (default 15)\n"
                "  flags                       List all feature flags and runtime status\n"
                "  flag <key> <1|0|on|off>     Toggle feature flag state\n"
                "  clear                       Clear terminal screen"
            )
            return jsonify({"success": True, "output": output})

        # 2. INFO <UID>
        if cmd == "info":
            if not args:
                return jsonify({"success": False, "output": "Syntax: info <10-digit-uid>"}), 400
            uid = args[0].strip()
            user = UserModel.get_by_uid(uid)
            if not user:
                return jsonify({"success": False, "output": f"Error: No user found matching UID '{uid}'."}), 404

            songs = SongModel.list_by_owner(user["id"])
            playlists = PlaylistModel.list_by_user(user["id"])
            stream = StreamMonitor.get_user_stream(uid)
            storage_used_mb = round(SongModel.get_user_storage_usage(user["id"]) / (1024 * 1024), 2)

            output = (
                f"┌─ USER DIAGNOSTIC PROFILE ────────────────────────────\n"
                f"│ Account ID:     #{user['id']} (UID: {user.get('uid')})\n"
                f"│ Username:       {user['username']}\n"
                f"│ Full Name:      {user.get('name') or 'N/A'}\n"
                f"│ Email:          {user.get('email') or 'N/A'}\n"
                f"│ Phone:          {user.get('phone') or 'N/A'}\n"
                f"│ Role:           {'ADMINISTRATOR' if user.get('is_admin') else 'LISTENER'}\n"
                f"│ Status:         {'ACTIVE' if user.get('is_active') else 'DEACTIVATED'}\n"
                f"│ Plan Tier:      {user.get('subscription_plan', 'free').upper()}\n"
                f"│ Storage:        {storage_used_mb} MB (Unlimited: {user.get('is_admin') or user.get('is_subscribed')})\n"
                f"│ Session Ver:    v{user.get('session_version', 1)}\n"
                f"│ Library:        {len(songs)} tracks, {len(playlists)} playlists\n"
                f"│ Live Stream:    {stream.get('status', 'idle').upper()} &mdash; {stream.get('title', 'None')} by {stream.get('artist', 'N/A')}\n"
                f"│ Created At:     {user.get('created_at')}\n"
                f"└──────────────────────────────────────────────────────"
            )
            _log_admin_audit("DIAGNOSTIC_INFO", uid, user["username"], "SUCCESS", "Retrieved UID profile info", raw_cmd)
            return jsonify({"success": True, "output": output})

        # 3. LOGOUT / INVALIDATE <UID>
        if cmd in ("logout", "invalidate"):
            if not args:
                return jsonify({"success": False, "output": f"Syntax: {cmd} <10-digit-uid>"}), 400
            uid = args[0].strip()
            user = UserModel.get_by_uid(uid)
            if not user:
                return jsonify({"success": False, "output": f"Error: No user found matching UID '{uid}'."}), 404

            new_ver = UserModel.bump_session_version(uid)
            _log_admin_audit("FORCE_LOGOUT", uid, user["username"], "SUCCESS", f"Bumped session version to v{new_ver}; all devices logged out", raw_cmd)
            return jsonify({
                "success": True,
                "output": f"Success: Force logout executed for UID '{uid}' ({user['username']}). Active sessions across all devices revoked (session_version: v{new_ver})."
            })

        # 4. RESET-PASS <UID> [NEW_PASS]
        if cmd in ("reset-pass", "resetpass", "passwd"):
            if not args:
                return jsonify({"success": False, "output": "Syntax: reset-pass <10-digit-uid> [new_password]"}), 400
            uid = args[0].strip()
            user = UserModel.get_by_uid(uid)
            if not user:
                return jsonify({"success": False, "output": f"Error: No user found matching UID '{uid}'."}), 404

            new_pass = args[1].strip() if len(args) > 1 else f"Pass_{secrets.token_hex(4)}!9"
            new_hash = hash_password(new_pass)
            UserModel.set_password_by_uid(uid, new_hash)
            UserModel.bump_session_version(uid)

            _log_admin_audit("PASSWORD_RESET", uid, user["username"], "SUCCESS", "Manual password override & sessions invalidated", raw_cmd)
            return jsonify({
                "success": True,
                "output": f"Success: Password for UID '{uid}' ({user['username']}) has been reset.\nNew Temporary Password: {new_pass}\nAll active sessions have been forcefully invalidated."
            })

        # 5. REFRESH-TOKEN <UID>
        if cmd in ("refresh-token", "refreshtoken"):
            if not args:
                return jsonify({"success": False, "output": "Syntax: refresh-token <10-digit-uid>"}), 400
            uid = args[0].strip()
            user = UserModel.get_by_uid(uid)
            if not user:
                return jsonify({"success": False, "output": f"Error: No user found matching UID '{uid}'."}), 404

            from models.token import AuthTokenModel
            AuthTokenModel.invalidate_user_tokens(user["id"])
            new_ver = UserModel.bump_session_version(uid)

            _log_admin_audit("TOKEN_REFRESH", uid, user["username"], "SUCCESS", "Purged authentication tokens & cycled session version", raw_cmd)
            return jsonify({
                "success": True,
                "output": f"Success: Security tokens for UID '{uid}' ({user['username']}) purged and session version cycled to v{new_ver}."
            })

        # 6. OVERRIDE <UID> <k=v ...>
        if cmd == "override":
            if len(args) < 2:
                return jsonify({"success": False, "output": "Syntax: override <10-digit-uid> <plan=plan_129|plan_59|free> [is_active=1|0] [name=...]"}), 400
            uid = args[0].strip()
            overrides = {}
            for item in args[1:]:
                if "=" in item:
                    k, v = item.split("=", 1)
                    k = k.strip().lower()
                    v = v.strip()
                    if k in ("plan", "subscription_plan"):
                        overrides["subscription_plan"] = v.lower()
                        overrides["is_subscribed"] = 1 if v.lower() in ("plan_129", "plan_59", "pro", "vip") else 0
                    elif k in ("active", "is_active"):
                        overrides["is_active"] = 1 if v in ("1", "true", "yes") else 0
                    elif k in ("name", "email", "phone", "gender"):
                        overrides[k] = v

            ok, msg = UserModel.direct_override(uid, overrides)
            if not ok:
                return jsonify({"success": False, "output": f"Error: {msg}"}), 400

            user = UserModel.get_by_uid(uid)
            _log_admin_audit("DB_OVERRIDE", uid, (user or {}).get("username", "user"), "SUCCESS", f"Overrides: {overrides}", raw_cmd)
            return jsonify({"success": True, "output": f"Success: {msg}\nApplied fields: {list(overrides.keys())}"})

        # 7. STATUS <UID> (Live stream telemetry)
        if cmd == "status":
            if not args:
                return jsonify({"success": False, "output": "Syntax: status <10-digit-uid>"}), 400
            uid = args[0].strip()
            stream = StreamMonitor.get_user_stream(uid)
            output = (
                f"UID {uid} Stream Status: {stream.get('status', 'idle').upper()}\n"
                f"Track:    {stream.get('title', 'None')} by {stream.get('artist', 'N/A')}\n"
                f"Position: {round(stream.get('current_time', 0), 1)}s / {round(stream.get('duration', 0), 1)}s ({stream.get('progress_percent', 0)}%)\n"
                f"Queue:    {stream.get('queue_length', 0)} tracks waiting\n"
                f"Latency:  {stream.get('latency_ms', 0)} ms connection response"
            )
            return jsonify({"success": True, "output": output})

        # 8. STREAMS
        if cmd == "streams":
            active = StreamMonitor.get_all_active_streams()
            if not active:
                return jsonify({"success": True, "output": "No users currently streaming audio."})
            lines = [f"=== ACTIVE STREAM TELEMETRY ({len(active)} CONNECTED) ==="]
            for s in active:
                lines.append(
                    f"• [{s['status'].upper()}] UID {s['uid']} ({s['username']}): "
                    f"'{s['title']}' - {s['progress_percent']}% | Latency: {s['latency_ms']}ms | Idle: {s['idle_seconds']}s"
                )
            return jsonify({"success": True, "output": "\n".join(lines)})

        # 9. BLAST <TARGET> <TITLE> | <MESSAGE>
        if cmd == "blast":
            if len(args) < 2:
                return jsonify({"success": False, "output": "Syntax: blast <all|plan_129|plan_59|free|<uid>> <title> | <message>"}), 400
            target = args[0].strip().lower()
            rest = " ".join(args[1:])
            if "|" in rest:
                title, msg = rest.split("|", 1)
            else:
                title = "System Announcement"
                msg = rest

            t_type = "uid" if (target.isdigit() and len(target) == 10) else ("plan" if "plan" in target or target == "free" else "all")
            t_val = target if t_type in ("plan", "uid") else ""

            NotificationModel.create(t_type, t_val, title.strip(), msg.strip(), level="info")
            _log_admin_audit("NOTIFICATION_BLAST", target, admin_user, "SUCCESS", f"Title: {title.strip()}, Message: {msg.strip()}", raw_cmd)
            return jsonify({"success": True, "output": f"Success: Notification blast dispatched to target '{target}'. Title: '{title.strip()}'."})

        # 10. LYRICS-REFRESH <SONG_ID>
        if cmd == "lyrics-refresh":
            if not args or not args[0].isdigit():
                return jsonify({"success": False, "output": "Syntax: lyrics-refresh <song_id>"}), 400
            song_id = int(args[0])
            ok, msg, _ = YouTubeService.redownload_lyrics_for_song(song_id)
            _log_admin_audit("LYRICS_REFRESH", "", admin_user, "SUCCESS" if ok else "FAILED", f"Song ID #{song_id}: {msg}", raw_cmd)
            return jsonify({"success": ok, "output": f"{'Success' if ok else 'Warning'}: {msg}"})

        # 11. LYRICS-REFRESH-ALL
        if cmd in ("lyrics-refresh-all", "refresh-all-lyrics"):
            updated, total, log_lines = YouTubeService.redownload_lyrics_all()
            _log_admin_audit("LYRICS_REFRESH_ALL", "", admin_user, "SUCCESS", f"Updated {updated}/{total} tracks", raw_cmd)
            return jsonify({
                "success": True,
                "output": f"Batch lyrics refresh finished.\nUpdated: {updated} / {total} catalog tracks with lyrics.\n" + "\n".join(log_lines[:15]) + ("\n..." if len(log_lines) > 15 else "")
            })

        # 12. BACKUP
        if cmd == "backup":
            base_dir = Path(current_app.config["BASE_DIR"])
            res = BackupService.create_full_backup(base_dir)
            _log_admin_audit("CREATE_BACKUP", "", admin_user, "SUCCESS", f"Archive {res['filename']} ({res['size_mb']} MB)", raw_cmd)
            return jsonify({
                "success": True,
                "output": (
                    f"Success: Full system & songs backup created successfully.\n"
                    f"Archive:       {res['filename']}\n"
                    f"Size:          {res['size_mb']} MB compressed ({res['uncompressed_mb']} MB uncompressed)\n"
                    f"Archived:      {res['items_count']} code & media files\n"
                    f"All previous backup archives were purged."
                )
            })

        # 13. AUDIT [LIMIT]
        if cmd == "audit":
            limit = int(args[0]) if args and args[0].isdigit() else 15
            logs = AuditLogModel.list_recent(limit=limit)
            if not logs:
                return jsonify({"success": True, "output": "No audit records found."})
            lines = [f"=== RECENT ADMIN AUDIT LOGS (LAST {len(logs)}) ==="]
            for a in logs:
                lines.append(f"[{a['created_at'][:19]}] [{a['admin_username']}] {a['action']} (UID: {a['target_uid'] or 'N/A'}): {a['details']}")
            return jsonify({"success": True, "output": "\n".join(lines)})

        # 14. FLAGS / FLAG <KEY> <ON|OFF>
        if cmd == "flags":
            flags = FeatureFlag.get_all()
            lines = ["=== SYSTEM FEATURE FLAGS ==="]
            for f in flags:
                lines.append(f"• {f['key']} [{'ON' if f['is_enabled'] else 'OFF'}]: {f['name']} &mdash; {f['description']}")
            return jsonify({"success": True, "output": "\n".join(lines)})

        if cmd == "flag":
            if len(args) < 2:
                return jsonify({"success": False, "output": "Syntax: flag <key> <1|0|on|off>"}), 400
            key = args[0].strip().lower()
            val = args[1].strip().lower() in ("1", "on", "true", "enable")
            FeatureFlag.toggle(key, val)
            _log_admin_audit("FEATURE_FLAG_TOGGLE", "", admin_user, "SUCCESS", f"Flag '{key}' set to {val}", raw_cmd)
            return jsonify({"success": True, "output": f"Success: Feature flag '{key}' set to {'ON' if val else 'OFF'}."})

        # 15. IMPERSONATE <UID>
        if cmd == "impersonate":
            if not args:
                return jsonify({"success": False, "output": "Syntax: impersonate <10-digit-uid>"}), 400
            uid = args[0].strip()
            user = UserModel.get_by_uid(uid)
            if not user:
                return jsonify({"success": False, "output": f"Error: No user found matching UID '{uid}'."}), 404

            session["impersonating_uid"] = uid
            session["impersonating_user_id"] = user["id"]
            session["impersonation_username"] = user["username"]
            _log_admin_audit("IMPERSONATION_START", uid, user["username"], "SUCCESS", "Entered read-only impersonation mode", raw_cmd)
            return jsonify({
                "success": True,
                "output": f"Success: Impersonation mode active for UID {uid} ({user['username']}). Navigate to main app to inspect layout.",
                "redirect_url": url_for("music.home")
            })

        return jsonify({
            "success": False,
            "output": f"Command not recognized: '{cmd}'. Type 'help' to see all available commands."
        }), 400

    except Exception as e:
        current_app.logger.exception(f"Terminal execution error for command '{raw_cmd}': {e}")
        return jsonify({"success": False, "output": f"Internal Error: {str(e)}"}), 500


# =========================================================================
# Dedicated Admin Action Endpoints
# =========================================================================

@admin_bp.route("/api/users/<uid>/force-logout", methods=["POST"])
@admin_required
@csrf_protect
def api_force_logout(uid: str):
    """Instantly invalidate all sessions across all devices for a targeted UID."""
    user = UserModel.get_by_uid(uid)
    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404

    new_ver = UserModel.bump_session_version(uid)
    _log_admin_audit("FORCE_LOGOUT", uid, user["username"], "SUCCESS", f"Bumped session version to v{new_ver}")
    return jsonify({
        "success": True,
        "message": f"All sessions for '{user['username']}' (UID: {uid}) have been terminated across all devices."
    })


@admin_bp.route("/api/users/<uid>/reset-password", methods=["POST"])
@admin_required
@csrf_protect
def api_reset_password(uid: str):
    """Manually trigger password reset and session invalidation for targeted UID."""
    user = UserModel.get_by_uid(uid)
    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404

    data = request.get_json(silent=True) or request.form
    new_pass = (data.get("password") or "").strip() or f"Pass_{secrets.token_hex(4)}!9"

    new_hash = hash_password(new_pass)
    UserModel.set_password_by_uid(uid, new_hash)
    UserModel.bump_session_version(uid)

    _log_admin_audit("PASSWORD_RESET", uid, user["username"], "SUCCESS", "Manually triggered password reset")
    return jsonify({
        "success": True,
        "temporary_password": new_pass,
        "message": f"Password reset for '{user['username']}'. New password: {new_pass}"
    })


@admin_bp.route("/api/users/<uid>/refresh-token", methods=["POST"])
@admin_required
@csrf_protect
def api_refresh_token(uid: str):
    """Cycle authentication tokens and expire pending magic links for a UID."""
    user = UserModel.get_by_uid(uid)
    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404

    from models.token import AuthTokenModel
    AuthTokenModel.invalidate_user_tokens(user["id"])
    new_ver = UserModel.bump_session_version(uid)

    _log_admin_audit("TOKEN_REFRESH", uid, user["username"], "SUCCESS", f"Security tokens purged and session bumped to v{new_ver}")
    return jsonify({
        "success": True,
        "message": f"Authentication tokens for '{user['username']}' purged. Session authorization cycled."
    })


@admin_bp.route("/api/users/<uid>/override", methods=["POST"])
@admin_required
@csrf_protect
def api_direct_override(uid: str):
    """Direct database overrides for internal metrics and subscription gates."""
    user = UserModel.get_by_uid(uid)
    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404

    data = request.get_json(silent=True) or request.form
    overrides = {}
    for k in ("subscription_plan", "is_active", "name", "email", "phone", "gender"):
        if k in data:
            overrides[k] = data[k]
    if "is_subscribed" in data:
        overrides["is_subscribed"] = 1 if data["is_subscribed"] in (True, 1, "1", "true") else 0

    ok, msg = UserModel.direct_override(uid, overrides)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400

    _log_admin_audit("DB_OVERRIDE", uid, user["username"], "SUCCESS", f"Updated fields: {list(overrides.keys())}")
    return jsonify({"success": True, "message": msg})


@admin_bp.route("/api/streams/active", methods=["GET"])
@admin_required
def api_active_streams():
    """Retrieve all real-time connected listener streams."""
    streams = StreamMonitor.get_all_active_streams()
    return jsonify({"success": True, "count": len(streams), "streams": streams})


@admin_bp.route("/api/notifications/blast", methods=["POST"])
@admin_required
@csrf_protect
def api_notification_blast():
    """Broadcast an in-app push alert or modal blast."""
    data = request.get_json(silent=True) or request.form
    target_type = data.get("target_type", "all").strip().lower()
    target_value = data.get("target_value", "").strip()
    title = data.get("title", "System Announcement").strip()
    message = data.get("message", "").strip()
    level = data.get("level", "info").strip().lower()

    if not message:
        return jsonify({"success": False, "error": "Notification message cannot be empty."}), 400

    nid = NotificationModel.create(target_type, target_value, title, message, level)
    _log_admin_audit("NOTIFICATION_BLAST", target_value or target_type, session.get("username", "admin"), "SUCCESS", f"Title: {title}")
    return jsonify({"success": True, "id": nid, "message": "Notification blast dispatched successfully."})


@admin_bp.route("/api/impersonate/<uid>", methods=["POST"])
@admin_required
@csrf_protect
def api_impersonate(uid: str):
    """Safely assume a read-only customer support view of a user's exact app layout."""
    user = UserModel.get_by_uid(uid)
    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404

    session["impersonating_uid"] = uid
    session["impersonating_user_id"] = user["id"]
    session["impersonation_username"] = user["username"]
    _log_admin_audit("IMPERSONATION_START", uid, user["username"], "SUCCESS", "Entered read-only impersonation mode")
    return jsonify({
        "success": True,
        "message": f"Read-only impersonation mode active for UID {uid}.",
        "redirect_url": url_for("music.home")
    })


@admin_bp.route("/exit-impersonation")
@admin_required
def exit_impersonation():
    """Exit customer support impersonation mode and return to admin portal."""
    uid = session.pop("impersonating_uid", "")
    username = session.pop("impersonation_username", "")
    session.pop("impersonating_user_id", None)
    _log_admin_audit("IMPERSONATION_END", uid, username, "SUCCESS", "Exited customer support impersonation mode")
    flash("Exited customer support impersonation mode.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/api/recommendation-overrides", methods=["GET", "POST", "DELETE"])
@admin_required
@csrf_protect
def api_recommendation_overrides():
    """Manage AI discovery recommendation weight boosts, damps, and blocks."""
    if request.method == "GET":
        overrides = RecommendationOverrideModel.list_all()
        return jsonify({"success": True, "overrides": overrides})

    if request.method == "POST":
        data = request.get_json(silent=True) or request.form
        t_type = data.get("target_type", "").strip().lower()
        t_val = data.get("target_value", "").strip()
        weight = float(data.get("weight_multiplier", 1.0) or 1.0)
        notes = data.get("notes", "").strip()

        if t_type not in ("track", "artist", "genre") or not t_val:
            return jsonify({"success": False, "error": "Invalid target type or target value."}), 400

        oid = RecommendationOverrideModel.set_override(t_type, t_val, weight, notes)
        _log_admin_audit("RECOMMENDATION_OVERRIDE", "", session.get("username", "admin"), "SUCCESS", f"{t_type} '{t_val}' weight={weight}")
        return jsonify({"success": True, "id": oid, "message": f"Recommendation override set for {t_type} '{t_val}'."})

    if request.method == "DELETE":
        data = request.get_json(silent=True) or request.form
        oid = int(data.get("id", 0) or 0)
        RecommendationOverrideModel.delete(oid)
        _log_admin_audit("RECOMMENDATION_OVERRIDE_DELETE", "", session.get("username", "admin"), "SUCCESS", f"Rule ID #{oid} deleted")
        return jsonify({"success": True, "message": "Override rule removed."})


@admin_bp.route("/api/feature-flags", methods=["GET", "POST"])
@admin_required
@csrf_protect
def api_feature_flags():
    """Toggle feature flags for gradual rollouts and A/B testing."""
    if request.method == "GET":
        flags = FeatureFlag.get_all()
        return jsonify({"success": True, "flags": flags})

    data = request.get_json(silent=True) or request.form
    key = (data.get("key") or "").strip().lower()
    val = data.get("is_enabled") in (True, 1, "1", "true")

    FeatureFlag.toggle(key, val)
    _log_admin_audit("FEATURE_FLAG_TOGGLE", "", session.get("username", "admin"), "SUCCESS", f"{key}={val}")
    return jsonify({"success": True, "key": key, "is_enabled": val})


# =========================================================================
# Backup & Restore Operations
# =========================================================================

@admin_bp.route("/api/backup/create", methods=["POST"])
@admin_required
@csrf_protect
def api_create_backup():
    """Create a full system and songs archive, deleting any previous backup archive."""
    base_dir = Path(current_app.config["BASE_DIR"])
    res = BackupService.create_full_backup(base_dir)
    _log_admin_audit("CREATE_BACKUP", "", session.get("username", "admin"), "SUCCESS", f"Created {res['filename']} ({res['size_mb']} MB)")
    return jsonify({
        "success": True,
        "backup": res,
        "message": f"Full backup '{res['filename']}' ({res['size_mb']} MB) created. Previous archives were purged."
    })


@admin_bp.route("/backup/download", methods=["GET"])
@admin_required
def download_backup():
    """Download the single latest full system and songs archive."""
    base_dir = Path(current_app.config["BASE_DIR"])
    latest = BackupService.get_latest_backup(base_dir)
    if not latest or not latest.exists():
        flash("No backup archive found. Please create a backup first.", "warning")
        return redirect(url_for("admin.dashboard"))

    _log_admin_audit("DOWNLOAD_BACKUP", "", session.get("username", "admin"), "SUCCESS", f"Downloaded {latest.name}")
    return send_file(
        str(latest),
        as_attachment=True,
        download_name=latest.name,
        mimetype="application/zip"
    )


# =========================================================================
# Lyrics Redownload API
# =========================================================================

@admin_bp.route("/api/lyrics/refresh/<int:song_id>", methods=["POST"])
@admin_required
@csrf_protect
def api_refresh_single_lyrics(song_id: int):
    """Re-download and update synced lyrics for a specific catalog song."""
    ok, msg, _ = YouTubeService.redownload_lyrics_for_song(song_id)
    _log_admin_audit("LYRICS_REFRESH", "", session.get("username", "admin"), "SUCCESS" if ok else "FAILED", f"Track #{song_id}: {msg}")
    return jsonify({"success": ok, "message": msg})


@admin_bp.route("/api/lyrics/refresh-all", methods=["POST"])
@admin_required
@csrf_protect
def api_refresh_all_lyrics():
    """Batch re-download synced lyrics for all catalog tracks that have a source link."""
    updated, total, logs = YouTubeService.redownload_lyrics_all()
    _log_admin_audit("LYRICS_REFRESH_ALL", "", session.get("username", "admin"), "SUCCESS", f"Updated {updated}/{total} tracks")
    return jsonify({
        "success": True,
        "updated": updated,
        "total": total,
        "logs": logs,
        "message": f"Synced lyrics refreshed for {updated} of {total} catalog tracks."
    })


# =========================================================================
# User Cleanup & Subscription API (Preserved for backwards compatibility)
# =========================================================================

@admin_bp.route("/api/users/<int:user_id>", methods=["DELETE", "POST"])
@admin_required
@csrf_protect
def delete_user(user_id: int):
    """Atomically delete a user and physically remove all files from disk."""
    current_admin_id = session.get("user_id")
    if user_id == current_admin_id:
        return jsonify({
            "success": False,
            "error": "Security safeguard: You cannot delete your own administrator account."
        }), 400

    target_user = UserModel.get_by_id(user_id)
    if not target_user:
        return jsonify({"success": False, "error": "User does not exist."}), 404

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
    """Grant or revoke subscription plans for a user account."""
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
        new_status = raw_val in (True, 1, "1", "true")
        new_plan = "plan_59" if new_status else "free"
        UserModel.set_subscription_plan(user_id, new_plan)
        action_text = "granted Standard Plan (₹59/mo)" if new_status else "subscription revoked (Free)"
    else:
        current_sub = bool(target_user.get("is_subscribed", 0))
        new_status = not current_sub
        new_plan = "plan_59" if new_status else "free"
        UserModel.set_subscription_plan(user_id, new_plan)
        action_text = "granted Standard Plan (₹59/mo)" if new_status else "subscription revoked (Free)"

    _log_admin_audit("SET_MEMBERSHIP", target_user.get("uid", ""), target_user["username"], "SUCCESS", f"Plan set to {new_plan}")
    return jsonify({
        "success": True,
        "is_subscribed": new_status,
        "subscription_plan": new_plan,
        "message": f"User '{target_user['username']}' {action_text}."
    })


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
    if not new_active:
        UserModel.bump_session_version(user_uid)

    action_label = "REACTIVATED" if new_active else "DEACTIVATED"
    _log_admin_audit(action_label, user_uid, target_user["username"], "SUCCESS", f"Active status changed to {1 if new_active else 0}")

    return jsonify({
        "success": True,
        "is_active": new_active,
        "message": f"User '{target_user['username']}' (UID: {user_uid}) has been {action_label.lower()}."
    })
