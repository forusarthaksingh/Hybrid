"""
Subscription routes for viewing and managing Hybrid subscription plans (₹59 and ₹129).
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from models.user import UserModel
from utils.decorators import login_required, csrf_protect
from utils.security import generate_csrf_token

subscription_bp = Blueprint("subscription", __name__, url_prefix="/subscription")

SUBSCRIPTION_PLANS = {
    "plan_59": {
        "id": "plan_59",
        "name": "Standard Plan",
        "price_inr": 59,
        "period": "month",
        "badge": "MOST POPULAR",
        "summary": "Great for daily music lovers and students",
        "features": [
            "Unlimited song stream caching & downloads",
            "High Quality 320kbps Audio streaming",
            "Real-time Synchronized Lyrics on all songs",
            "100% Ad-Free listening experience",
            "Create unlimited custom playlists",
            "Standard cloud playback sync"
        ]
    },
    "plan_129": {
        "id": "plan_129",
        "name": "VIP Pro Plan",
        "price_inr": 129,
        "period": "month",
        "badge": "ULTIMATE EXPERIENCE",
        "summary": "Maximum fidelity, priority speed, and VIP perks",
        "features": [
            "Everything included in Standard (₹59)",
            "Lossless Studio Master Audio profile",
            "Ultra-Fast YouTube Search & Instant Caching",
            "Exclusive VIP Crown Badge & Glowing Avatar",
            "Unlimited Playlist Exports & Cloud Backup",
            "Priority Processing Queue & Early Beta Access",
            "Dedicated 24/7 VIP Support"
        ]
    }
}


@subscription_bp.route("/", methods=["GET"])
@subscription_bp.route("/plans", methods=["GET"])
@login_required
def plans():
    """All plans are free and unlimited by default."""
    from flask import current_app
    if current_app.config.get("FREE_APP_MODE", True):
        flash("Hybrid Music is completely free for everyone with unlimited streaming and storage!", "info")
        return redirect(url_for("music.home"))
    user_id = session.get("user_id")
    user = UserModel.get_by_id(user_id) if user_id else None
    csrf_token = generate_csrf_token()
    return render_template("subscription/plans.html", plans=SUBSCRIPTION_PLANS, user=user, csrf_token=csrf_token)


@subscription_bp.route("/select", methods=["POST"])
@login_required
@csrf_protect
def select_plan():
    """Activate or switch user's subscription plan."""
    user_id = session["user_id"]
    data = request.get_json(silent=True) or request.form
    plan_id = (data.get("plan") or data.get("plan_id") or "").strip().lower()

    if plan_id not in SUBSCRIPTION_PLANS:
        msg = "Invalid subscription plan selected."
        if request.is_json:
            return jsonify({"success": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(url_for("subscription.plans"))

    plan_meta = SUBSCRIPTION_PLANS[plan_id]
    UserModel.set_subscription_plan(user_id, plan_id)

    session["subscription_plan"] = plan_id
    session["is_subscribed"] = True

    if plan_id == "plan_129":
        success_msg = f"Welcome to VIP Pro! You are now subscribed to the ₹{plan_meta['price_inr']}/month plan with all perks unlocked."
    else:
        success_msg = f"Congratulations! You are now subscribed to the Standard Plan (₹{plan_meta['price_inr']}/month)."

    if request.is_json:
        return jsonify({
            "success": True,
            "plan": plan_id,
            "plan_name": plan_meta["name"],
            "message": success_msg
        })

    flash(success_msg, "success")
    return redirect(url_for("subscription.plans"))


@subscription_bp.route("/cancel", methods=["POST"])
@login_required
@csrf_protect
def cancel_subscription():
    """Cancel subscription and revert user to Free tier."""
    user_id = session["user_id"]
    UserModel.set_subscription_plan(user_id, "free")

    session["subscription_plan"] = "free"
    session["is_subscribed"] = False

    msg = "Your subscription has been canceled. Your account has returned to the Free tier."
    if request.is_json:
        return jsonify({"success": True, "plan": "free", "message": msg})

    flash(msg, "info")
    return redirect(url_for("subscription.plans"))
