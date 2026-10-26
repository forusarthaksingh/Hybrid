"""
Tests for user subscription management and storage quota enforcement.
"""

import io
from pathlib import Path
from models.user import UserModel
from models.song import SongModel
from utils.security import hash_password


def test_admin_can_grant_and_revoke_subscription(admin_client, auth_user, app_instance):
    """Test that administrator can grant and revoke subscription status for a user."""
    target_id = auth_user["id"]

    # Initial state: not subscribed
    with app_instance.app_context():
        user = UserModel.get_by_id(target_id)
        assert user["is_subscribed"] == 0
        assert UserModel.has_unlimited_storage(target_id) is False

    # Grant subscription
    res_grant = admin_client.post(
        f"/admin/api/users/{target_id}/subscription",
        json={"is_subscribed": True}
    )
    assert res_grant.status_code == 200
    data_grant = res_grant.get_json()
    assert data_grant["success"] is True
    assert data_grant["is_subscribed"] is True

    # Verify database update
    with app_instance.app_context():
        user = UserModel.get_by_id(target_id)
        assert user["is_subscribed"] == 1
        assert UserModel.has_unlimited_storage(target_id) is True

    # Revoke subscription
    res_revoke = admin_client.post(
        f"/admin/api/users/{target_id}/subscription",
        json={"is_subscribed": False}
    )
    assert res_revoke.status_code == 200
    data_revoke = res_revoke.get_json()
    assert data_revoke["success"] is True
    assert data_revoke["is_subscribed"] is False

    # Verify database update after revocation
    with app_instance.app_context():
        user = UserModel.get_by_id(target_id)
        assert user["is_subscribed"] == 0
        assert UserModel.has_unlimited_storage(target_id) is False


def test_regular_user_cannot_modify_subscription(auth_client, auth_user):
    """Verify regular non-admin users cannot access or alter subscription endpoints."""
    target_id = auth_user["id"]
    res = auth_client.post(
        f"/admin/api/users/{target_id}/subscription",
        json={"is_subscribed": True}
    )
    assert res.status_code == 403


def test_free_user_storage_quota_enforcement(auth_client, auth_user, app_instance):
    """Verify that free listener accounts cannot exceed the configured storage ceiling."""
    app_instance.config["DEFAULT_STORAGE_LIMIT_BYTES"] = 1000  # 1000 bytes limit for test

    valid_mp3_content = b"ID3\x03\x00\x00\x00\x00\x00\x00" + (b"\xff\xfb\x90\x44" * 300)  # ~1210 bytes
    mp3_file = (io.BytesIO(valid_mp3_content), "large_track.mp3")

    # Upload should fail due to exceeding 1000 bytes quota
    res = auth_client.post(
        "/upload",
        data={"audio_files": mp3_file},
        content_type="multipart/form-data",
        headers={"X-Requested-With": "XMLHttpRequest"}
    )
    assert res.status_code == 400
    json_data = res.get_json()
    assert json_data["success"] is False
    assert "quota" in json_data["error"].lower()


def test_subscribed_user_bypasses_storage_quota(auth_client, auth_user, app_instance):
    """Verify that subscribed users have unlimited storage and can upload beyond the quota."""
    target_id = auth_user["id"]

    # Mark user as subscribed in DB
    with app_instance.app_context():
        UserModel.set_subscription(target_id, True)

    app_instance.config["DEFAULT_STORAGE_LIMIT_BYTES"] = 1000  # Low limit for testing

    valid_mp3_content = b"ID3\x03\x00\x00\x00\x00\x00\x00" + (b"\xff\xfb\x90\x44" * 300)  # ~1210 bytes
    mp3_file = (io.BytesIO(valid_mp3_content), "unlimited_track.mp3")

    res = auth_client.post(
        "/upload",
        data={"audio_files": mp3_file},
        content_type="multipart/form-data",
        headers={"X-Requested-With": "XMLHttpRequest"}
    )
    assert res.status_code == 200
    json_data = res.get_json()
    assert json_data["success"] is True
