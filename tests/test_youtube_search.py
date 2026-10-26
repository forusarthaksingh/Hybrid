"""
Tests for YouTube search, preview, and direct database saving in the Library section.
"""

from unittest.mock import patch
from models.playlist import PlaylistModel
from models.song import SongModel
from models.user import UserModel


def test_youtube_search_page_access(client, auth_client):
    """Test access control for the search page."""
    # Anonymous request redirects to login
    res_anon = client.get("/search")
    assert res_anon.status_code == 302
    assert "/login" in res_anon.headers["Location"]

    # Authenticated user can view page via /search
    res_search = auth_client.get("/search")
    assert res_search.status_code == 200
    assert b"Search" in res_search.data
    assert b"Add to Playlist" in res_search.data


def test_api_youtube_search_validation(auth_client):
    """Test validation on YouTube search AJAX endpoint."""
    # Empty query rejected
    res_empty = auth_client.post(
        "/api/youtube/search",
        json={"query": "   "}
    )
    assert res_empty.status_code == 400
    assert res_empty.get_json()["success"] is False

    # Valid query executes search service
    mock_results = [
        {
            "id": "vid123",
            "title": "Chill Beat",
            "channel": "Beatmaker",
            "duration": 180,
            "duration_formatted": "3:00",
            "thumbnail_url": "https://example.com/thumb.jpg",
            "url": "https://www.youtube.com/watch?v=vid123",
            "formatted_views": "1.2M views"
        }
    ]

    with patch("services.youtube_service.YouTubeService.search_youtube", return_value=(True, None, mock_results)):
        res = auth_client.post(
            "/api/youtube/search",
            json={"query": "Chill Beat"}
        )
        assert res.status_code == 200
        data = res.get_json()
        assert data["success"] is True
        assert len(data["results"]) == 1
        assert data["results"][0]["id"] == "vid123"


def test_api_youtube_save_to_library_and_playlist(auth_client, auth_user, app_instance):
    """Test saving a YouTube track directly to My Songs and an optional playlist."""
    with app_instance.app_context():
        # Create a playlist for the test user
        playlist_id = PlaylistModel.create(auth_user["id"], "My YouTube Favorites")

    mock_song = {
        "id": 999,
        "owner_id": auth_user["id"],
        "title": "Saved YouTube Track",
        "artist": "YouTube Artist",
        "album": "Web Import",
        "duration": 210.0,
        "filename": "mock_yt_track.mp3",
        "mime_type": "audio/mpeg",
        "file_size": 3500000
    }

    # 1. Missing URL rejected
    res_missing = auth_client.post(
        "/api/youtube/save",
        json={"url": ""}
    )
    assert res_missing.status_code == 400

    # 2. Successful save with playlist linkage
    with patch("services.youtube_service.YouTubeService.import_from_url") as mock_import:
        mock_import.return_value = (True, "Audio imported successfully.", mock_song)

        res_save = auth_client.post(
            "/api/youtube/save",
            json={
                "url": "https://www.youtube.com/watch?v=mock123",
                "playlist_id": playlist_id
            }
        )
        assert res_save.status_code == 200
        save_data = res_save.get_json()
        assert save_data["success"] is True
        assert "saved to My Songs" in save_data["message"]
        assert "My YouTube Favorites" in save_data["message"]
        assert save_data["song"]["title"] == "Saved YouTube Track"
        mock_import.assert_called_once_with(
            url="https://www.youtube.com/watch?v=mock123",
            owner_id=auth_user["id"],
            target_playlist_id=playlist_id
        )


def test_api_youtube_stream_live_without_saving(auth_client, auth_user, app_instance):
    """Test live streaming of YouTube audio without saving anything to the database or storage."""
    with app_instance.app_context():
        initial_count = SongModel.count_by_owner(auth_user["id"])

    mock_stream_url = "https://rr3---sn-mock.googlevideo.com/videoplayback?expire=123"

    with patch("services.youtube_service.YouTubeService.get_live_stream_url", return_value=(True, None, mock_stream_url)):
        # 1. Invalid video ID rejected
        res_invalid = auth_client.get("/api/youtube/stream/invalid_id!!")
        assert res_invalid.status_code == 400

        # 2. Valid video ID returns 302 Found redirect to direct audio CDN stream
        valid_vid_id = "JGwWNGJdvx8"
        res_stream = auth_client.get(f"/api/youtube/stream/{valid_vid_id}")
        assert res_stream.status_code == 302
        assert res_stream.headers["Location"] == mock_stream_url

    # 3. Assert zero songs were created in the database during live streaming
    with app_instance.app_context():
        after_count = SongModel.count_by_owner(auth_user["id"])
        assert after_count == initial_count


def test_api_youtube_stream_info(auth_client):
    """Test AJAX metadata endpoint for resolving direct stream URLs on-demand."""
    mock_stream_url = "https://rr3---sn-mock.googlevideo.com/videoplayback?expire=123"

    with patch("services.youtube_service.YouTubeService.get_live_stream_url", return_value=(True, None, mock_stream_url)):
        res = auth_client.post(
            "/api/youtube/stream-info",
            json={"video_id": "JGwWNGJdvx8"}
        )
        assert res.status_code == 200
        data = res.get_json()
        assert data["success"] is True
        assert data["stream_url"] == mock_stream_url
        assert data["video_id"] == "JGwWNGJdvx8"
        assert "/api/youtube/stream/JGwWNGJdvx8" in data["stream_endpoint"]


def test_api_youtube_stream_proxy(auth_client):
    """Test proxy mode of live stream endpoint with chunked streaming."""
    mock_stream_url = "https://rr3---sn-mock.googlevideo.com/videoplayback?expire=123"

    class MockRemoteResponse:
        def __init__(self):
            self.status = 206
            self.headers = {
                "Content-Type": "video/mp4",
                "Content-Range": "bytes 0-100/1000",
                "Accept-Ranges": "bytes",
                "Content-Length": "101"
            }
            self._chunks = [b"mock_audio_bytes_data", b""]

        def read(self, size):
            return self._chunks.pop(0) if self._chunks else b""

        def close(self):
            pass

    with patch("services.youtube_service.YouTubeService.get_live_stream_url", return_value=(True, None, mock_stream_url)), \
         patch("urllib.request.urlopen", return_value=MockRemoteResponse()):
        res = auth_client.get("/api/youtube/stream/JGwWNGJdvx8?proxy=1")
        assert res.status_code == 206
        assert res.mimetype == "video/mp4"
        assert b"mock_audio_bytes_data" in res.data


def test_youtube_caption_parsing():
    """Test parsing YouTube json3, WebVTT, and LRC captions into synced lyric lines."""
    from services.youtube_service import YouTubeService
    import json

    sample_json3 = json.dumps({
        "events": [
            {"tStartMs": 1200, "segs": [{"utf8": "We're no strangers to love"}]},
            {"tStartMs": 4500, "segs": [{"utf8": "You know the rules"}, {"utf8": " and so do I"}]}
        ]
    })
    parsed_json3 = YouTubeService._parse_json3_captions(sample_json3)
    assert len(parsed_json3) == 2
    assert parsed_json3[0] == {"time": 1.2, "text": "We're no strangers to love"}
    assert parsed_json3[1] == {"time": 4.5, "text": "You know the rules and so do I"}

    sample_vtt = """WEBVTT

00:00:02.500 --> 00:00:05.000
<c>First synced line</c>

00:00:06.250 --> 00:00:09.000
Second synced line
"""
    parsed_vtt = YouTubeService._parse_vtt_captions(sample_vtt)
    assert len(parsed_vtt) == 2
    assert parsed_vtt[0] == {"time": 2.5, "text": "First synced line"}
    assert parsed_vtt[1] == {"time": 6.25, "text": "Second synced line"}


def test_api_lyrics_endpoints(auth_client, auth_user, app_instance):
    """Test retrieving synced lyrics for both stored songs and live YouTube streams."""
    import json
    sample_lyrics = [
        {"time": 0.5, "text": "Opening line"},
        {"time": 3.8, "text": "Second highlighted line"}
    ]

    with app_instance.app_context():
        song_id = SongModel.create(
            owner_id=auth_user["id"],
            title="Lyrics Track",
            artist="Test Singer",
            album="Web Import",
            duration=180.0,
            filename="lyrics_test.mp3",
            original_filename="lyrics_test.mp3",
            mime_type="audio/mpeg",
            file_size=1024,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            lyrics=json.dumps(sample_lyrics)
        )

    res_song = auth_client.get(f"/api/lyrics/{song_id}")
    assert res_song.status_code == 200
    song_data = res_song.get_json()
    assert song_data["success"] is True
    assert song_data["synced"] is True
    assert len(song_data["lyrics"]) == 2
    assert song_data["lyrics"][0]["text"] == "Opening line"

    with patch("services.youtube_service.YouTubeService.get_video_lyrics", return_value=(True, None, sample_lyrics)):
        res_yt = auth_client.get("/api/youtube/lyrics/dQw4w9WgXcQ?title=Test")
        assert res_yt.status_code == 200
        yt_data = res_yt.get_json()
        assert yt_data["success"] is True
        assert len(yt_data["lyrics"]) == 2


def test_hindi_lyrics_never_use_english_translation():
    """Verify Hindi/Bollywood songs reject English translation subtitles & tlang=en auto-translations."""
    import json
    from services.youtube_service import YouTubeService

    en_translation_json3 = json.dumps({
        "events": [
            {"tStartMs": 1000, "segs": [{"utf8": "You are my beloved and my heart belongs to you forever"}]},
            {"tStartMs": 4000, "segs": [{"utf8": "Without your eyes I cannot feel this world anymore"}]}
        ]
    }).encode("utf-8")

    hi_native_json3 = json.dumps({
        "events": [
            {"tStartMs": 1000, "segs": [{"utf8": "केसरिया तेरा इश्क़ है पिया"}]},
            {"tStartMs": 4000, "segs": [{"utf8": "रंग जाऊं जो मैं हाथ लगाऊं"}]}
        ]
    }).encode("utf-8")

    hinglish_json3 = json.dumps({
        "events": [
            {"tStartMs": 1000, "segs": [{"utf8": "Kesariya tera ishq hai piya"}]},
            {"tStartMs": 4000, "segs": [{"utf8": "Rang jaaun jo main haath lagaun"}]}
        ]
    }).encode("utf-8")

    class FakeResp:
        def __init__(self, payload: bytes):
            self._payload = payload

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def fake_urlopen(req, timeout=10):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "lang=en_trans" in url or "tlang=en" in url:
            return FakeResp(en_translation_json3)
        if "lang=hinglish" in url:
            return FakeResp(hinglish_json3)
        return FakeResp(hi_native_json3)

    # Case 1: Hindi video has manual English translation subtitle ("en") + native Hindi auto-captions ("hi") + tlang=en auto-captions
    info_with_en_translation = {
        "title": "Kesariya - Brahmāstra | Arijit Singh | Pritam",
        "uploader": "Sony Music India",
        "language": "hi",
        "subtitles": {
            "en": [{"ext": "json3", "url": "https://www.youtube.com/api/timedtext?v=abc&lang=en_trans"}]
        },
        "automatic_captions": {
            "en": [{"ext": "json3", "url": "https://www.youtube.com/api/timedtext?v=abc&lang=hi&tlang=en"}],
            "hi": [{"ext": "json3", "url": "https://www.youtube.com/api/timedtext?v=abc&lang=hi"}]
        }
    }

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        # Manual-only extraction must reject the English translation subtitle
        manual_only = YouTubeService.extract_captions_from_info(info_with_en_translation, only_manual=True)
        assert manual_only == []

        # Full caption extraction must skip English translation and transliterate the Hindi track into Hinglish
        full_extract = YouTubeService.extract_captions_from_info(info_with_en_translation, only_manual=False)
        assert len(full_extract) == 2
        assert full_extract[0]["text"].lower() == "kesariya tera ishq hai piya"
        assert full_extract[1]["text"].lower() == "rang jaaun jo main haath lagaun"

    # Case 2: Hindi video where creator uploaded Romanized Hinglish inside subtitles["en"] -> should be kept!
    info_with_hinglish_sub = {
        "title": "Kesariya Lyric Video | Arijit Singh",
        "uploader": "Sony Music India",
        "language": "hi",
        "subtitles": {
            "en": [{"ext": "json3", "url": "https://www.youtube.com/api/timedtext?v=abc&lang=hinglish"}]
        },
        "automatic_captions": {}
    }

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        hinglish_extract = YouTubeService.extract_captions_from_info(info_with_hinglish_sub, only_manual=True)
        assert len(hinglish_extract) == 2
        assert "Kesariya tera ishq hai piya" in hinglish_extract[0]["text"]


def test_top_recommendation_prefetch_and_progressive_stream(auth_client):
    """Verify top search recommendation pre-downloads lyrics + first 10s audio and streams progressively."""
    from services.youtube_service import YouTubeService, _BUFFER_LOCK, _AUDIO_BUFFER_STATE
    import time

    vid = "TopRecVid01"
    sample_lyrics = [
        {"time": 0.8, "text": "Pre-downloaded opening line"},
        {"time": 4.2, "text": "Second pre-buffered line"}
    ]

    # Seed pre-buffered 10s audio and cached lyrics state
    YouTubeService._save_lyrics_to_cache(vid, sample_lyrics)
    with _BUFFER_LOCK:
        _AUDIO_BUFFER_STATE[vid] = {
            "status": "ready_10s",
            "initial_bytes": b"FIRST_10_SECONDS_AUDIO_HEADER_AND_FRAMES",
            "downloaded_bytes": 40,
            "total_length": 40,
            "content_type": "audio/webm",
            "full_file_path": None,
            "stream_url": "https://rr3---sn-mock.googlevideo.com/videoplayback?expire=9999999999",
            "updated_at": time.time(),
        }

    res = auth_client.post(
        "/api/youtube/prefetch",
        json={
            "video_id": vid,
            "title": "Top Hit Song",
            "artist": "Top Artist",
            "duration": 200
        }
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["lyrics_ready"] is True
    assert data["lyrics"] == sample_lyrics
    assert data["buffer_status"] == "ready_10s"
    assert data["prebuffered_bytes"] == 40

    # Now verify progressive stream yields the pre-buffered 10s bytes and triggers full-song download
    with patch("services.youtube_service.YouTubeService.start_full_song_download") as mock_full_dl:
        res_prog = auth_client.get(f"/api/youtube/stream/{vid}?progressive=1")
        assert res_prog.status_code == 200
        assert b"FIRST_10_SECONDS_AUDIO_HEADER_AND_FRAMES" in res_prog.data
        mock_full_dl.assert_called_once_with(vid, background=True)


def test_buffer_full_endpoint_and_saved_lyrics_no_realtime_pull(auth_client, auth_user, app_instance):
    """Verify /api/youtube/buffer-full triggers full download and saved songs never pull lyrics in realtime."""
    import json
    vid = "FullBufVid2"

    with patch(
        "services.youtube_service.YouTubeService.start_full_song_download",
        return_value={"status": "buffering_full", "total_size": 360000}
    ) as mock_start_full:
        res_buf = auth_client.post(
            "/api/youtube/buffer-full",
            json={"video_id": vid, "title": "Full Song", "artist": "Artist", "duration": 180}
        )
        assert res_buf.status_code == 200
        buf_data = res_buf.get_json()
        assert buf_data["success"] is True
        assert buf_data["buffer_status"] == "buffering_full"
        mock_start_full.assert_called_once()

    # Create a saved song with pre-downloaded lyrics in SQLite
    stored_lyrics = [{"time": 1.0, "text": "Permanently saved lyric line"}]
    with app_instance.app_context():
        song_id = SongModel.create(
            owner_id=auth_user["id"],
            title="Saved From Search",
            artist="Search Artist",
            album="Web Import",
            duration=195.0,
            filename="saved_search_track.mp3",
            original_filename="saved_search_track.mp3",
            mime_type="audio/mpeg",
            file_size=2048,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=FullBufVid2",
            lyrics=json.dumps(stored_lyrics)
        )

    # Ensure /api/lyrics/<song_id> serves stored lyrics immediately without calling get_video_lyrics
    with patch("services.youtube_service.YouTubeService.get_video_lyrics") as mock_realtime_pull:
        res_lyrics = auth_client.get(f"/api/lyrics/{song_id}")
        assert res_lyrics.status_code == 200
        l_data = res_lyrics.get_json()
        assert l_data["success"] is True
        assert l_data.get("cached") is True
        assert l_data["lyrics"] == stored_lyrics
        mock_realtime_pull.assert_not_called()


def test_shared_catalog_search_caching_and_fast_path(auth_client, app_instance):
    """
    Test the Spotify-like shared catalog:
    1. If a song exists in database, search serves it directly from the database (fast-path).
    2. Any user can search and find catalog songs without re-scraping YouTube.
    3. Any user can add any catalog song to their playlists.
    """
    import json
    from models.user import UserModel
    from utils.security import hash_password

    # Seed a song created by User 1 into the database
    with app_instance.app_context():
        user1_id = UserModel.create("creator1", "c1@test.com", hash_password("Pass123!Safe"))
        user2_id = UserModel.create("listener2", "l2@test.com", hash_password("Pass123!Safe"))
        pl2_id = PlaylistModel.create(user2_id, "Listener Playlist")

        song_id = SongModel.create(
            owner_id=user1_id,
            title="Believer Global Track",
            artist="Imagine Dragons",
            album="Evolve",
            duration=204.0,
            filename="believer.mp3",
            original_filename="believer.mp3",
            mime_type="audio/mpeg",
            file_size=5000000,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=7wtfhZwyrcc",
            lyrics=json.dumps([{"time": 0.5, "text": "First things first"}])
        )

    # 1. Search for "Believer": should return from local database without scraping YouTube
    with patch("services.youtube_service.YouTubeService.search_youtube") as mock_scrape:
        res = auth_client.post(
            "/api/youtube/search",
            json={"query": "Believer"}
        )
        assert res.status_code == 200
        data = res.get_json()
        assert data["success"] is True
        assert data["from_database"] is True
        assert len(data["results"]) == 1
        track = data["results"][0]
        assert track["is_local"] is True
        assert track["title"] == "Believer Global Track"
        assert track["song_id"] == song_id
        assert f"/api/songs/{song_id}/audio" in track["audio_url"]
        assert len(track["lyrics"]) == 1
        mock_scrape.assert_not_called()

    # 2. Verify Listener 2 can add the catalog song to their playlist
    client2 = app_instance.test_client()
    with client2.session_transaction() as sess:
        sess["user_id"] = user2_id
        sess["username"] = "listener2"

    res_add = client2.post(
        f"/api/playlists/{pl2_id}/songs",
        json={"song_id": song_id}
    )
    assert res_add.status_code in (200, 201)
    assert res_add.get_json()["success"] is True

    # Check playlist contains the song
    with app_instance.app_context():
        pl_songs = PlaylistModel.get_songs(pl2_id)
        assert len(pl_songs) == 1
        assert pl_songs[0]["id"] == song_id


def test_fuzzy_search_typo_tolerance_prevents_youtube_scraping(auth_client, app_instance):
    """
    Test that typo-tolerant fuzzy search finds cached catalog tracks
    even with spelling mistakes (e.g. 'beliver', 'imagin dragon', 'starboyy')
    and NEVER calls yt-dlp to scrape YouTube.
    """
    import json
    from models.user import UserModel
    from utils.security import hash_password

    with app_instance.app_context():
        user_id = UserModel.create("creator_typo", "typo@test.com", hash_password("Pass123!Safe"))
        s1 = SongModel.create(
            owner_id=user_id,
            title="Believer",
            artist="Imagine Dragons",
            album="Evolve",
            duration=204.0,
            filename="believer2.mp3",
            original_filename="believer2.mp3",
            mime_type="audio/mpeg",
            file_size=3000,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=Believer123",
            lyrics=json.dumps([{"time": 0.5, "text": "First things first"}])
        )
        s2 = SongModel.create(
            owner_id=user_id,
            title="Starboy",
            artist="The Weeknd",
            album="Starboy",
            duration=230.0,
            filename="starboy.mp3",
            original_filename="starboy.mp3",
            mime_type="audio/mpeg",
            file_size=4000,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=Starboy123",
            lyrics=json.dumps([{"time": 1.0, "text": "I'm tryna put you in the worst mood"}])
        )

    # Typo 1: "beliver" -> should match "Believer" without calling YouTube
    with patch("services.youtube_service.YouTubeService.search_youtube") as mock_scrape:
        res1 = auth_client.post("/api/youtube/search", json={"query": "beliver"})
        assert res1.status_code == 200
        d1 = res1.get_json()
        assert d1["success"] is True
        assert d1["from_database"] is True
        assert len(d1["results"]) >= 1
        assert d1["results"][0]["song_id"] == s1
        mock_scrape.assert_not_called()

    # Typo 2: "imagin dragon" -> should match "Imagine Dragons"
    with patch("services.youtube_service.YouTubeService.search_youtube") as mock_scrape:
        res2 = auth_client.post("/api/youtube/search", json={"query": "imagin dragon"})
        assert res2.status_code == 200
        d2 = res2.get_json()
        assert d2["success"] is True
        assert d2["from_database"] is True
        assert len(d2["results"]) >= 1
        assert d2["results"][0]["song_id"] == s1
        mock_scrape.assert_not_called()

    # Typo 3: "starboyy" -> should match "Starboy"
    with patch("services.youtube_service.YouTubeService.search_youtube") as mock_scrape:
        res3 = auth_client.post("/api/youtube/search", json={"query": "starboyy"})
        assert res3.status_code == 200
        d3 = res3.get_json()
        assert d3["success"] is True
        assert d3["from_database"] is True
        assert len(d3["results"]) >= 1
        assert d3["results"][0]["song_id"] == s2
        mock_scrape.assert_not_called()

    # Crucial Guard: searching for a new/unrelated song like "shape of you" MUST NOT match
    # existing songs like "Believer" or "Starboy"; it MUST call YouTube search to scrape/download the new song!
    with patch("services.youtube_service.YouTubeService.search_youtube", return_value=(True, None, [{"id": "shape_yt_123", "title": "Shape of You", "channel": "Ed Sheeran", "duration": 233, "duration_formatted": "3:53", "thumbnail_url": "thumb.jpg", "url": "https://www.youtube.com/watch?v=shape_yt_123"}])) as mock_scrape:
        res4 = auth_client.post("/api/youtube/search", json={"query": "shape of you"})
        assert res4.status_code == 200
        d4 = res4.get_json()
        assert d4["success"] is True
        assert d4["from_database"] is False
        mock_scrape.assert_called_once_with("shape of you", max_results=1)


def test_recently_heard_history_tracking(auth_client, auth_user, app_instance):
    """
    Test listening history tracking and Recently Heard views.
    """
    from models.history import HistoryModel

    with app_instance.app_context():
        song_id = SongModel.create(
            owner_id=auth_user["id"],
            title="Midnight City",
            artist="M83",
            album="Hurry Up, We're Dreaming",
            duration=243.0,
            filename="midnight.mp3",
            original_filename="midnight.mp3",
            mime_type="audio/mpeg",
            file_size=5000,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=Midnight123"
        )

    # 1. Record play history via API
    res_rec = auth_client.post("/api/history/record", json={"song_id": song_id})
    assert res_rec.status_code == 200
    assert res_rec.get_json()["success"] is True

    # 2. Verify HistoryModel retrieves it
    with app_instance.app_context():
        recent = HistoryModel.get_recently_heard(auth_user["id"], limit=10)
        assert len(recent) >= 1
        assert recent[0]["id"] == song_id
        assert recent[0]["title"] == "Midnight City"

    # 3. Verify /recently-heard and /songs load successfully
    res_page = auth_client.get("/recently-heard")
    assert res_page.status_code == 200
    assert b"Recently Heard" in res_page.data
    assert b"Midnight City" in res_page.data


def test_new_account_no_songs_heard_shows_empty(client, app_instance):
    """
    Verify that new accounts with no listening history return empty list
    and display empty state on Recently Heard view instead of dumping all DB songs.
    """
    from models.history import HistoryModel
    from models.user import UserModel
    from utils.security import hash_password

    with app_instance.app_context():
        # Insert a song into the shared database
        SongModel.create(
            owner_id=1,
            title="Shared Catalog Song",
            artist="Artist X",
            album="Album Y",
            duration=180.0,
            filename="catalog_x.mp3",
            original_filename="catalog_x.mp3",
            mime_type="audio/mpeg",
            file_size=2000,
            source_type="url",
            source_url="https://www.youtube.com/watch?v=Shared123"
        )
        new_uid = UserModel.create("freshuser", "fresh@test.com", hash_password("Pass123!Safe"))
        # Verify fresh user has 0 recently heard songs
        heard = HistoryModel.get_recently_heard(new_uid)
        assert heard == []


def test_sidebar_top_played_playlists(auth_client, auth_user, app_instance):
    """
    Verify that top two played playlists of a user are tracked and injected into the sidebar.
    """
    from models.playlist import PlaylistModel

    with app_instance.app_context():
        pl1_id = PlaylistModel.create(auth_user["id"], "Daily Mix 1")
        pl2_id = PlaylistModel.create(auth_user["id"], "Workout Hits")
        pl3_id = PlaylistModel.create(auth_user["id"], "Oldies")

        # Record plays
        PlaylistModel.record_play(pl1_id)
        PlaylistModel.record_play(pl1_id)
        PlaylistModel.record_play(pl2_id)

        top_two = PlaylistModel.get_top_played_by_user(auth_user["id"], limit=2)
        assert len(top_two) == 2
        assert top_two[0]["id"] == pl1_id
        assert top_two[0]["play_count"] == 2
        assert top_two[1]["id"] == pl2_id
        assert top_two[1]["play_count"] == 1

    # Verify sidebar renders them
    res = auth_client.get("/")
    assert res.status_code == 200
    assert b"Daily Mix 1" in res.data
    assert b"Workout Hits" in res.data
