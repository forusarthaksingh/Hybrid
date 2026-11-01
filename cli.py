#!/usr/bin/env python3
"""
Hybrid Music Listener - Administrative Command Line Interface (CLI).
Manage accounts directly by 10-digit UID with structured audit logging.

Supported Commands:
  python cli.py list
  python cli.py info <UID>
  python cli.py set-password <UID> <NEW_PASSWORD>
  python cli.py set-membership <UID> <free|plan_59|plan_129>
  python cli.py deactivate <UID>
  python cli.py reactivate <UID>
  python cli.py delete <UID> [--yes]
  python cli.py run "<COMMAND_STRING>"
  python cli.py watch [COMMANDS_FILE]
"""

import sys
import os
import argparse
import logging
import time
from datetime import datetime
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from config import Config
from app import app as _default_app, create_app
from database.connection import get_db
from models.user import UserModel
from models.song import SongModel
from utils.security import hash_password
from utils.validators import validate_password


def _get_target_app(app=None):
    return app or _default_app or create_app()



LOG_FILE = BASE_DIR / "hybrid.log"

def setup_cli_logging():
    """Configure structured logging to both stdout and hybrid.log."""
    logger = logging.getLogger("hybrid.cli")
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        # Formatter
        formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [CLI]: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )

        # File Handler (append to hybrid.log)
        fh = logging.FileHandler(str(LOG_FILE), encoding="utf-8")
        fh.setFormatter(formatter)
        logger.addHandler(fh)

        # Stream Handler (stdout)
        ch = logging.StreamHandler(sys.stdout)
        ch.setFormatter(formatter)
        logger.addHandler(ch)

    return logger

cli_logger = setup_cli_logging()


def log_audit(action: str, uid: str, username: str, result: str, details: str):
    """Write high-visibility structured audit log entry to hybrid.log and console."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = f"[COMMAND AUDIT] [{ts}] [ACTION: {action}] [UID: {uid}] [USER: {username}] [RESULT: {result}] [DETAILS: {details}]"
    cli_logger.info(msg)


def cmd_list(args, app=None):
    """List all user accounts in the system."""
    target_app = _get_target_app(app)
    with target_app.app_context():
        users = UserModel.list_all()
        if not users:
            print("No registered users found.")
            return

        print("\n" + "=" * 96)
        print(f"{'UID':<14} {'USERNAME':<18} {'EMAIL':<26} {'PLAN':<12} {'ACTIVE':<10} {'ROLE':<8}")
        print("=" * 96)
        for u in users:
            uid_str = u.get("uid") or "N/A"
            status_str = "ACTIVE" if u.get("is_active", 1) == 1 else "DEACTIVATED"
            role_str = "ADMIN" if u.get("is_admin") else "USER"
            plan_str = u.get("subscription_plan") or "free"
            email_display = (u.get("email") or "")[:25]
            user_display = (u.get("username") or "")[:17]
            print(f"{uid_str:<14} {user_display:<18} {email_display:<26} {plan_str:<12} {status_str:<10} {role_str:<8}")
        print("=" * 96)
        print(f"Total Users: {len(users)}\n")


def cmd_info(args, app=None):
    """Show detailed information for a specific user by UID."""
    uid = str(args.uid).strip()
    target_app = _get_target_app(app)
    with target_app.app_context():
        user = UserModel.get_by_uid(uid)
        if not user:
            print(f"[ERROR] User with UID '{uid}' was not found.")
            return

        songs = SongModel.list_by_owner(user["id"])
        total_bytes = sum(s.get("file_size", 0) for s in songs)
        total_mb = round(total_bytes / (1024 * 1024), 2)

        print("\n" + "-" * 48)
        print(f" USER DETAILS (UID: {user.get('uid')})")
        print("-" * 48)
        print(f"  Database ID:       {user['id']}")
        print(f"  10-Digit UID:      {user.get('uid')}")
        print(f"  Username:          {user['username']}")
        print(f"  Full Name:         {user.get('name') or '(None)'}")
        print(f"  Email:             {user['email']}")
        print(f"  Phone:             {user.get('phone') or '(None)'}")
        print(f"  Gender:            {user.get('gender') or '(None)'}")
        print(f"  Membership Plan:   {user.get('subscription_plan', 'free')}")
        print(f"  Subscription Flag: {bool(user.get('is_subscribed', 0))}")
        print(f"  Role:              {'Administrator' if user.get('is_admin') else 'Standard Listener'}")
        print(f"  Account Status:    {'ACTIVE' if user.get('is_active', 1) == 1 else 'DEACTIVATED'}")
        print(f"  Google Linked:     {'Yes' if user.get('google_id') else 'No'}")
        print(f"  Discord Linked:    {'Yes' if user.get('discord_id') else 'No'}")
        print(f"  Total Tracks:      {len(songs)} ({total_mb} MB)")
        print(f"  Registered At:     {user.get('created_at')}")
        print(f"  Last Updated:      {user.get('updated_at')}")
        print("-" * 48 + "\n")


def cmd_set_password(args, app=None):
    """Change the password for a user identified by UID."""
    uid = str(args.uid).strip()
    new_pwd = str(args.password).strip()

    valid, err_msg = validate_password(new_pwd)
    if not valid:
        print(f"[ERROR] Invalid password: {err_msg}")
        return

    target_app = _get_target_app(app)
    with target_app.app_context():
        user = UserModel.get_by_uid(uid)
        if not user:
            print(f"[ERROR] User with UID '{uid}' not found.")
            log_audit("SET_PASSWORD", uid, "UNKNOWN", "FAILED", "User UID not found")
            return

        new_hash = hash_password(new_pwd)
        updated = UserModel.set_password_by_uid(uid, new_hash)
        if updated:
            print(f"[SUCCESS] Password for user '{user['username']}' (UID: {uid}) has been updated successfully.")
            log_audit("SET_PASSWORD", uid, user["username"], "SUCCESS", "Password hash securely updated")
        else:
            print(f"[ERROR] Failed to update password for UID '{uid}'.")
            log_audit("SET_PASSWORD", uid, user["username"], "FAILED", "Database update failed")


def cmd_set_membership(args, app=None):
    """Change the subscription membership plan for a user identified by UID."""
    uid = str(args.uid).strip()
    raw_plan = str(args.plan).strip().lower()

    if raw_plan in ("129", "plan_129", "vip", "pro"):
        plan = "plan_129"
        plan_label = "VIP Pro (₹129/mo)"
    elif raw_plan in ("59", "plan_59", "standard"):
        plan = "plan_59"
        plan_label = "Standard (₹59/mo)"
    elif raw_plan in ("free", "0", "basic"):
        plan = "free"
        plan_label = "Free Listener"
    else:
        print(f"[ERROR] Unknown plan '{raw_plan}'. Available options: free, plan_59, plan_129.")
        return

    target_app = _get_target_app(app)
    with target_app.app_context():
        user = UserModel.get_by_uid(uid)
        if not user:
            print(f"[ERROR] User with UID '{uid}' not found.")
            log_audit("SET_MEMBERSHIP", uid, "UNKNOWN", "FAILED", f"UID not found when setting plan to {plan}")
            return

        old_plan = user.get("subscription_plan", "free")
        updated = UserModel.set_subscription_plan_by_uid(uid, plan)
        if updated:
            print(f"[SUCCESS] Membership for user '{user['username']}' (UID: {uid}) changed from '{old_plan}' to '{plan_label}'.")
            log_audit("SET_MEMBERSHIP", uid, user["username"], "SUCCESS", f"Plan updated: {old_plan} -> {plan}")
        else:
            print(f"[ERROR] Failed to update membership for UID '{uid}'.")
            log_audit("SET_MEMBERSHIP", uid, user["username"], "FAILED", "Database update failed")


def cmd_deactivate(args, app=None):
    """Deactivate a user account identified by UID."""
    uid = str(args.uid).strip()
    target_app = _get_target_app(app)
    with target_app.app_context():
        user = UserModel.get_by_uid(uid)
        if not user:
            print(f"[ERROR] User with UID '{uid}' not found.")
            log_audit("DEACTIVATE", uid, "UNKNOWN", "FAILED", "UID not found")
            return

        if user.get("is_admin"):
            print(f"[WARNING] Safeguard: Target user '{user['username']}' is an Administrator. Account cannot be deactivated.")
            log_audit("DEACTIVATE", uid, user["username"], "REJECTED", "Safeguard: Admin accounts cannot be deactivated")
            return

        updated = UserModel.set_active_status_by_uid(uid, False)
        if updated:
            print(f"[SUCCESS] Account for user '{user['username']}' (UID: {uid}) has been DEACTIVATED.")
            log_audit("DEACTIVATE", uid, user["username"], "SUCCESS", "Account active status set to 0 (Deactivated)")
        else:
            print(f"[ERROR] Failed to deactivate user with UID '{uid}'.")
            log_audit("DEACTIVATE", uid, user["username"], "FAILED", "Database update error")


def cmd_reactivate(args, app=None):
    """Reactivate a previously deactivated user account identified by UID."""
    uid = str(args.uid).strip()
    target_app = _get_target_app(app)
    with target_app.app_context():
        user = UserModel.get_by_uid(uid)
        if not user:
            print(f"[ERROR] User with UID '{uid}' not found.")
            log_audit("REACTIVATE", uid, "UNKNOWN", "FAILED", "UID not found")
            return

        updated = UserModel.set_active_status_by_uid(uid, True)
        if updated:
            print(f"[SUCCESS] Account for user '{user['username']}' (UID: {uid}) has been REACTIVATED.")
            log_audit("REACTIVATE", uid, user["username"], "SUCCESS", "Account active status set to 1 (Active)")
        else:
            print(f"[ERROR] Failed to reactivate user with UID '{uid}'.")
            log_audit("REACTIVATE", uid, user["username"], "FAILED", "Database update error")


def cmd_delete(args, app=None):
    """Permanently delete a user account and purge all associated audio/cover files."""
    uid = str(args.uid).strip()
    target_app = _get_target_app(app)
    with target_app.app_context():
        user = UserModel.get_by_uid(uid)
        if not user:
            print(f"[ERROR] User with UID '{uid}' not found.")
            log_audit("DELETE", uid, "UNKNOWN", "FAILED", "UID not found")
            return

        if user.get("is_admin") and not getattr(args, "force", False):
            print(f"[WARNING] Safeguard: User '{user['username']}' is an Administrator. Use --force to proceed.")
            log_audit("DELETE", uid, user["username"], "REJECTED", "Safeguard: Admin deletion rejected without --force")
            return

        if not getattr(args, "yes", False) and not getattr(args, "force", False):
            confirm = input(f"Are you sure you want to PERMANENTLY DELETE user '{user['username']}' (UID: {uid})? (y/N): ")
            if confirm.strip().lower() != "y":
                print("Operation cancelled.")
                return

        # Purge files from disk
        user_id = user["id"]
        songs = SongModel.list_by_owner(user_id)
        upload_dir = Path(target_app.config["UPLOAD_FOLDER"])
        covers_dir = Path(target_app.config["COVERS_FOLDER"])
        purged_files = 0

        for s in songs:
            try:
                if s.get("filename"):
                    fpath = upload_dir / s["filename"]
                    if fpath.exists():
                        fpath.unlink()
                        purged_files += 1
                if s.get("cover_filename"):
                    cpath = covers_dir / s["cover_filename"]
                    if cpath.exists():
                        cpath.unlink()
                        purged_files += 1
            except Exception as e:
                cli_logger.warning(f"Error removing file: {e}")

        # Delete database row (cascades to songs, playlists, playlist_songs, listening_history)
        UserModel.delete(user_id)
        print(f"[SUCCESS] User '{user['username']}' (UID: {uid}) was permanently deleted ({purged_files} files purged).")
        log_audit("DELETE", uid, user["username"], "SUCCESS", f"Account purged from DB and disk ({purged_files} files removed)")


def execute_raw_command_string(raw_cmd: str, app=None) -> bool:
    """
    Parse and execute a flexible string command directly.
    Supports formats:
      - 'set-password <UID> <NEW_PASSWORD>'
      - 'UID <UID> set-password <NEW_PASSWORD>'
      - 'set-membership <UID> <PLAN>'
      - 'UID <UID> set-membership <PLAN>'
      - 'deactivate <UID>'
      - 'UID <UID> deactivate'
      - 'reactivate <UID>'
      - 'UID <UID> reactivate'
      - 'delete <UID> [--yes]'
      - 'UID <UID> delete'
      - 'info <UID>'
      - 'list'
    """
    clean_line = raw_cmd.strip()
    if not clean_line or clean_line.startswith("#"):
        return True

    tokens = clean_line.split()
    if not tokens:
        return True

    action = tokens[0].lower()
    target_uid = None

    # Handle 'UID <uid> <command> ...' prefix
    if action == "uid" and len(tokens) >= 3:
        target_uid = tokens[1]
        action = tokens[2].lower()
        remaining = tokens[3:]
    else:
        remaining = tokens[1:]

    class SimpleArgs:
        pass

    args = SimpleArgs()

    if action in ("list", "show-all", "users"):
        cmd_list(args, app=app)
        return True

    if not target_uid and remaining:
        target_uid = remaining[0]
        remaining = remaining[1:]

    if not target_uid:
        print(f"[ERROR] Missing UID for action '{action}'. Command was: '{clean_line}'")
        return False

    args.uid = target_uid

    if action in ("set-password", "changepassword", "password"):
        if not remaining:
            print(f"[ERROR] Missing new password argument for UID {target_uid}")
            return False
        args.password = remaining[0]
        cmd_set_password(args, app=app)
        return True

    elif action in ("set-membership", "membership", "plan", "subscription"):
        if not remaining:
            print(f"[ERROR] Missing membership plan argument for UID {target_uid}")
            return False
        args.plan = remaining[0]
        cmd_set_membership(args, app=app)
        return True

    elif action in ("deactivate", "disable", "suspend", "block"):
        cmd_deactivate(args, app=app)
        return True

    elif action in ("reactivate", "activate", "enable", "unblock"):
        cmd_reactivate(args, app=app)
        return True

    elif action in ("delete", "remove", "purge"):
        args.yes = True
        args.force = ("--force" in remaining)
        cmd_delete(args, app=app)
        return True

    elif action in ("info", "show", "user"):
        cmd_info(args, app=app)
        return True

    else:
        print(f"[ERROR] Unrecognized command action '{action}'. Full command: '{clean_line}'")
        return False


def cmd_run(args, app=None):
    """Run a single string command directly."""
    execute_raw_command_string(args.command, app=app)


def cmd_watch(args):
    """
    Continuously watch a commands file (default: commands.log) and execute
    any new command lines appended to it in real-time, logging results to hybrid.log.
    """
    cmd_file = Path(args.file or (BASE_DIR / "commands.log"))
    if not cmd_file.exists():
        cmd_file.touch()

    print(f"[*] Watching for commands in: {cmd_file}")
    print(f"[*] Logs are written to:      {LOG_FILE}")
    print("[*] Press Ctrl+C to stop.")

    with open(cmd_file, "r", encoding="utf-8") as f:
        # Seek to end of file
        f.seek(0, os.SEEK_END)
        while True:
            line = f.readline()
            if line:
                cmd_str = line.strip()
                if cmd_str:
                    print(f"\n[RECEIVED COMMAND] {cmd_str}")
                    execute_raw_command_string(cmd_str)
            else:
                time.sleep(0.5)


def build_parser():
    """Build and configure the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Hybrid Music Listener - Administration CLI (Manage accounts via 10-digit UID)",
        formatter_class=argparse.RawTextHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="subcommand", help="Available subcommands")

    # list
    p_list = subparsers.add_parser("list", help="List all users with their UID and status")
    p_list.set_defaults(func=cmd_list)

    # info
    p_info = subparsers.add_parser("info", help="Show full details for a user by UID")
    p_info.add_argument("uid", help="10-digit user UID")
    p_info.set_defaults(func=cmd_info)

    # set-password
    p_pwd = subparsers.add_parser("set-password", help="Set user password by UID")
    p_pwd.add_argument("uid", help="10-digit user UID")
    p_pwd.add_argument("password", help="New strong password")
    p_pwd.set_defaults(func=cmd_set_password)

    # set-membership
    p_mem = subparsers.add_parser("set-membership", help="Set user membership plan by UID")
    p_mem.add_argument("uid", help="10-digit user UID")
    p_mem.add_argument("plan", help="Membership tier: free, plan_59, or plan_129")
    p_mem.set_defaults(func=cmd_set_membership)

    # deactivate
    p_deact = subparsers.add_parser("deactivate", help="Deactivate user account by UID")
    p_deact.add_argument("uid", help="10-digit user UID")
    p_deact.set_defaults(func=cmd_deactivate)

    # reactivate
    p_react = subparsers.add_parser("reactivate", help="Reactivate user account by UID")
    p_react.add_argument("uid", help="10-digit user UID")
    p_react.set_defaults(func=cmd_reactivate)

    # delete
    p_del = subparsers.add_parser("delete", help="Permanently delete user account by UID")
    p_del.add_argument("uid", help="10-digit user UID")
    p_del.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt")
    p_del.add_argument("--force", action="store_true", help="Force deletion even if admin")
    p_del.set_defaults(func=cmd_delete)

    # run
    p_run = subparsers.add_parser("run", help="Execute a command from a raw string")
    p_run.add_argument("command", help="Raw command string (e.g. 'deactivate 1029384756')")
    p_run.set_defaults(func=cmd_run)

    # watch
    p_watch = subparsers.add_parser("watch", help="Watch a command log file and execute commands live")
    p_watch.add_argument("file", nargs="?", default="commands.log", help="Path to commands file")
    p_watch.set_defaults(func=cmd_watch)

    return parser


def main():
    parser = build_parser()
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(0)

    parsed = parser.parse_args()
    if hasattr(parsed, "func"):
        parsed.func(parsed)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
