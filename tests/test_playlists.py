"""
Tests for playlist operations, sequencing, track management, and IDOR access control.
"""

from models.playlist import PlaylistModel
from models.song import SongModel
from models.user import UserModel
from utils.security import hash_password


def test_playlist_creation_and_renaming(auth_client, auth_user):
    """Test creating and renaming playlists."""
    # Create playlist via API
    res = auth_client.post(
        "/api/playlists",
        json={"name": "Nightwave Chill"}
    )
    assert res.status_code == 201
    data = res.get_json()
    assert data["success"] is True
    playlist_id = data["playlist"]["id"]
    assert data["playlist"]["name"] == "Nightwave Chill"

    # Rename playlist
    res2 = auth_client.post(
        f"/api/playlists/{playlist_id}/rename",
        json={"name": "Nightwave Synth"}
    )
    assert res2.status_code == 200
    assert res2.get_json()["name"] == "Nightwave Synth"


def test_playlist_authorization_idor_protection(auth_client, auth_user, app_instance):
    """Verify that a user cannot view, rename, or delete another user's playlist (IDOR defense)."""
    with app_instance.app_context():
        # Create a second user
        other_pwd = hash_password("OtherUserPass123!")
        other_id = UserModel.create(
            username="otheruser",
            email="other@example.com",
            password_hash=other_pwd
        )
        # Create playlist owned by other user
        other_pl_id = PlaylistModel.create(other_id, "Private Other Playlist")

    # Regular user tries to view other user's playlist
    view_res = auth_client.get(f"/playlists/{other_pl_id}")
    assert view_res.status_code == 403

    # Regular user tries to rename other user's playlist
    rename_res = auth_client.post(
        f"/api/playlists/{other_pl_id}/rename",
        json={"name": "Hacked Playlist"}
    )
    assert rename_res.status_code == 403

    # Regular user tries to delete other user's playlist
    delete_res = auth_client.delete(f"/api/playlists/{other_pl_id}")
    assert delete_res.status_code == 403


def test_playlist_tracks_add_remove_reorder(auth_client, auth_user, app_instance):
    """Test adding songs, reordering songs, and removing songs from a playlist."""
    with app_instance.app_context():
        pl_id = PlaylistModel.create(auth_user["id"], "Electronic")
        s1 = SongModel.create(auth_user["id"], "Song 1", "Artist 1", "Album", 120, "f1.mp3", "f1.mp3", "audio/mpeg", 1000)
        s2 = SongModel.create(auth_user["id"], "Song 2", "Artist 2", "Album", 150, "f2.mp3", "f2.mp3", "audio/mpeg", 1000)
        s3 = SongModel.create(auth_user["id"], "Song 3", "Artist 3", "Album", 180, "f3.mp3", "f3.mp3", "audio/mpeg", 1000)

    # Add songs
    r1 = auth_client.post(f"/api/playlists/{pl_id}/songs", json={"song_id": s1})
    assert r1.status_code == 201
    r2 = auth_client.post(f"/api/playlists/{pl_id}/songs", json={"song_id": s2})
    assert r2.status_code == 201
    r3 = auth_client.post(f"/api/playlists/{pl_id}/songs", json={"song_id": s3})
    assert r3.status_code == 201

    # Verify initial sequence
    with app_instance.app_context():
        songs = PlaylistModel.get_songs(pl_id)
        assert [s["id"] for s in songs] == [s1, s2, s3]

    # Reorder sequence: s3, s1, s2
    reorder_res = auth_client.post(
        f"/api/playlists/{pl_id}/reorder",
        json={"song_ids": [s3, s1, s2]}
    )
    assert reorder_res.status_code == 200

    with app_instance.app_context():
        reordered = PlaylistModel.get_songs(pl_id)
        assert [s["id"] for s in reordered] == [s3, s1, s2]

    # Remove song
    remove_res = auth_client.delete(f"/api/playlists/{pl_id}/songs/{s1}")
    assert remove_res.status_code == 200

    with app_instance.app_context():
        remaining = PlaylistModel.get_songs(pl_id)
        assert [s["id"] for s in remaining] == [s3, s2]
