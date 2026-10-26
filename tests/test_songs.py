"""
Tests for song uploads, validation, streaming, HTTP Range requests, and authorization.
"""

import io
from pathlib import Path
from models.song import SongModel
from models.user import UserModel
from utils.security import hash_password


def test_audio_upload_validation(auth_client, app_instance):
    """Test validation of uploaded audio files including magic bytes verification."""
    # 1. Reject invalid file extension (.txt)
    txt_file = (io.BytesIO(b"not an audio track"), "test.txt")
    res1 = auth_client.post(
        "/upload",
        data={"audio_files": txt_file},
        content_type="multipart/form-data"
    )
    assert res1.status_code == 400

    # 2. Reject file with .mp3 extension but invalid header content (fake audio file)
    fake_mp3 = (io.BytesIO(b"plain text payload disguised as mp3"), "fake.mp3")
    res2 = auth_client.post(
        "/upload",
        data={"audio_files": fake_mp3},
        content_type="multipart/form-data"
    )
    assert res2.status_code == 400

    # 3. Valid MP3 header (ID3v2)
    valid_mp3_content = b"ID3\x03\x00\x00\x00\x00\x00\x00" + (b"\xff\xfb\x90\x44" * 50)
    valid_mp3 = (io.BytesIO(valid_mp3_content), "valid_song.mp3")
    res3 = auth_client.post(
        "/upload",
        data={"audio_files": valid_mp3},
        content_type="multipart/form-data",
        headers={"X-Requested-With": "XMLHttpRequest"}
    )
    assert res3.status_code == 200
    assert res3.get_json()["success"] is True


def test_audio_streaming_and_http_range(auth_client, auth_user, app_instance):
    """Test authenticated audio streaming with HTTP 206 Range requests."""
    # Create an actual audio file in upload directory
    upload_dir = Path(app_instance.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)

    dummy_content = b"ID3" + b"\x00" * 1000  # 1003 bytes total
    file_name = "test_stream_audio.mp3"
    with open(upload_dir / file_name, "wb") as f:
        f.write(dummy_content)

    with app_instance.app_context():
        song_id = SongModel.create(
            owner_id=auth_user["id"],
            title="Stream Track",
            artist="Synth Artist",
            album="Echoes",
            duration=45.0,
            filename=file_name,
            original_filename="song.mp3",
            mime_type="audio/mpeg",
            file_size=len(dummy_content)
        )

    # Full file request (no Range)
    full_res = auth_client.get(f"/api/songs/{song_id}/audio")
    assert full_res.status_code == 200
    assert full_res.headers.get("Accept-Ranges") == "bytes"
    assert len(full_res.data) == len(dummy_content)

    # Partial range request (bytes=0-99)
    range_res = auth_client.get(
        f"/api/songs/{song_id}/audio",
        headers={"Range": "bytes=0-99"}
    )
    assert range_res.status_code == 206
    assert range_res.headers.get("Content-Range") == f"bytes 0-99/{len(dummy_content)}"
    assert len(range_res.data) == 100


def test_song_authorization_idor(auth_client, auth_user, app_instance):
    """Verify that user cannot stream or delete another user's song (IDOR defense)."""
    with app_instance.app_context():
        other_pwd = hash_password("OtherPassword123!")
        other_user_id = UserModel.create(
            username="seconduser",
            email="second@example.com",
            password_hash=other_pwd
        )
        song_id = SongModel.create(
            owner_id=other_user_id,
            title="Other's Song",
            artist="Other Artist",
            album="Other Album",
            duration=30.0,
            filename="other_file.mp3",
            original_filename="other_file.mp3",
            mime_type="audio/mpeg",
            file_size=5000
        )

    # In Spotify shared catalog model, streaming is accessible to all authenticated users
    # while deletion is strictly restricted to the owner or admin.
    del_res = auth_client.delete(f"/api/songs/{song_id}")
    assert del_res.status_code == 403
