"""
Tests for administrative login, authorization, and atomic user cleanup.
"""

from pathlib import Path
from models.user import UserModel
from models.song import SongModel
from models.playlist import PlaylistModel
from utils.security import hash_password


def test_admin_authorization_barrier(client, auth_client):
    """Test that unauthenticated users and regular users cannot access admin dashboard."""
    # Anonymous request
    r1 = client.get("/admin/dashboard")
    assert r1.status_code == 302
    assert "/admin/login" in r1.headers["Location"]

    # Regular logged-in user
    r2 = auth_client.get("/admin/dashboard")
    assert r2.status_code == 403


def test_admin_login_and_dashboard(admin_client):
    """Test that administrator can view admin dashboard and metrics."""
    res = admin_client.get("/admin/dashboard")
    assert res.status_code == 200
    assert b"System Health" in res.data
    assert b"User Accounts" in res.data


def test_admin_cannot_delete_self(admin_client, app_instance):
    """Test that the active administrator cannot delete their own account."""
    with app_instance.app_context():
        admin = UserModel.get_by_username("testadmin")
        assert admin is not None

    res = admin_client.delete(f"/admin/api/users/{admin['id']}")
    assert res.status_code == 400
    assert b"cannot delete your own" in res.data


def test_admin_user_deletion_cascades_and_cleans_files(admin_client, app_instance):
    """Test that deleting a user atomically cleans up database records and disk files."""
    upload_dir = Path(app_instance.config["UPLOAD_FOLDER"])
    covers_dir = Path(app_instance.config["COVERS_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    covers_dir.mkdir(parents=True, exist_ok=True)

    test_audio = upload_dir / "user_to_delete.mp3"
    test_cover = covers_dir / "cover_to_delete.jpg"
    test_audio.write_bytes(b"sample audio")
    test_cover.write_bytes(b"sample cover")

    with app_instance.app_context():
        # Create user
        uid = UserModel.create(
            username="victimuser",
            email="victim@example.com",
            password_hash=hash_password("Pass123!Safe")
        )
        # Create song
        sid = SongModel.create(
            owner_id=uid,
            title="Victim Song",
            artist="Artist",
            album="Album",
            duration=30.0,
            filename="user_to_delete.mp3",
            original_filename="user_to_delete.mp3",
            mime_type="audio/mpeg",
            file_size=len(b"sample audio"),
            cover_filename="cover_to_delete.jpg"
        )
        # Create playlist
        pid = PlaylistModel.create(uid, "Victim Playlist")
        PlaylistModel.add_song(pid, sid)

    assert test_audio.exists()
    assert test_cover.exists()

    # Admin deletes user
    del_res = admin_client.delete(f"/admin/api/users/{uid}")
    assert del_res.status_code == 200
    assert del_res.get_json()["success"] is True

    # Check that database records are purged
    with app_instance.app_context():
        assert UserModel.get_by_id(uid) is None
        assert SongModel.get_by_id(sid) is None
        assert PlaylistModel.get_by_id(pid) is None

    # Check physical file cleanup
    assert not test_audio.exists()
    assert not test_cover.exists()
