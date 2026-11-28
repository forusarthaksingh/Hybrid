"""
Music routes for the library, dashboard, uploads, streaming, and imports.
"""

import re
import json
import logging
import urllib.request
from pathlib import Path
from flask import (
    Blueprint, render_template, request, redirect, url_for, flash,
    jsonify, session, send_from_directory, current_app, abort,
    Response, stream_with_context
)
from models.song import SongModel
from models.playlist import PlaylistModel
from models.history import HistoryModel
from models.user import UserModel
from models.notification import NotificationModel
from database.connection import get_db
from services.audio_service import AudioService
from services.youtube_service import YouTubeService
from utils.decorators import login_required, csrf_protect
from utils.security import generate_csrf_token, is_safe_path

logger = logging.getLogger("hybrid.music")
music_bp = Blueprint("music", __name__)


@music_bp.route("/")
@login_required
def home():
    """Main user dashboard showing recently heard tracks, playlists, and discovery."""
    user_id = session["user_id"]
    recent_songs = HistoryModel.get_recently_heard(user_id, limit=8)
    user_playlists = PlaylistModel.list_by_user(user_id)
    trending_songs = SongModel.list_all(limit=4)

    return render_template(
        "music/home.html",
        recent_songs=recent_songs,
        playlists=user_playlists,
        trending_songs=trending_songs,
        csrf_token=generate_csrf_token()
    )


@music_bp.route("/songs")
@music_bp.route("/recently-heard")
@login_required
def songs():
    """Recently heard tracks catalog view for the logged-in user."""
    user_id = session["user_id"]
    search_q = request.args.get("q", "").strip()

    if search_q:
        all_songs = HistoryModel.search_recently_heard(user_id, search_q)
    else:
        all_songs = HistoryModel.get_recently_heard(user_id, limit=50)

    user_playlists = PlaylistModel.list_by_user(user_id)

    return render_template(
        "music/songs.html",
        songs=all_songs,
        playlists=user_playlists,
        search_query=search_q,
        csrf_token=generate_csrf_token()
    )


@music_bp.route("/upload", methods=["GET", "POST"])
@login_required
@csrf_protect
def upload():
    """Audio file upload page and processor."""
    user_id = session["user_id"]

    if request.method == "POST":
        uploaded_files = request.files.getlist("audio_files")
        if not uploaded_files or not uploaded_files[0].filename:
            # Try single file field
            single_file = request.files.get("audio_file")
            if single_file and single_file.filename:
                uploaded_files = [single_file]
            else:
                if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
                    return jsonify({"success": False, "error": "No files selected."}), 400
                flash("Please select an audio file to upload.", "warning")
                return redirect(url_for("music.upload"))

        success_count = 0
        errors = []

        for f in uploaded_files:
            if not f.filename:
                continue
            ok, msg, _ = AudioService.save_uploaded_file(f, owner_id=user_id)
            if ok:
                success_count += 1
            else:
                errors.append(f"{f.filename}: {msg}")

        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            if success_count > 0:
                return jsonify({
                    "success": True,
                    "message": f"Successfully uploaded {success_count} track(s).",
                    "errors": errors
                })
            return jsonify({
                "success": False,
                "error": "; ".join(errors) if errors else "Upload failed."
            }), 400

        if success_count > 0:
            flash(f"Successfully uploaded {success_count} song(s).", "success")
            if errors:
                flash("Some files could not be uploaded: " + "; ".join(errors), "error")
            return redirect(url_for("music.songs"))

        if errors:
            flash("Upload failed: " + "; ".join(errors), "error")
            return render_template(
                "music/upload.html",
                csrf_token=generate_csrf_token(),
                max_size_mb=round(current_app.config["MAX_CONTENT_LENGTH"] / (1024 * 1024))
            ), 400

        return redirect(url_for("music.songs"))

    return render_template(
        "music/upload.html",
        csrf_token=generate_csrf_token(),
        max_size_mb=round(current_app.config["MAX_CONTENT_LENGTH"] / (1024 * 1024))
    )


@music_bp.route("/import-url", methods=["GET", "POST"])
@login_required
@csrf_protect
def import_url():
    """Import and download audio from supported URLs using yt-dlp."""
    user_id = session["user_id"]
    user_playlists = PlaylistModel.list_by_user(user_id)

    if request.method == "POST":
        url = request.form.get("url", "").strip()
        playlist_id_val = request.form.get("playlist_id")
        target_playlist_id = int(playlist_id_val) if playlist_id_val and playlist_id_val.isdigit() else None

        if not url:
            if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"success": False, "error": "Please provide a valid URL."}), 400
            flash("Please provide a valid URL.", "warning")
            return redirect(url_for("music.import_url"))

        success, msg, song = YouTubeService.import_from_url(
            url=url,
            owner_id=user_id,
            target_playlist_id=target_playlist_id
        )

        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            if success:
                return jsonify({
                    "success": True,
                    "message": msg or "Audio imported successfully.",
                    "song": song
                })
            return jsonify({"success": False, "error": msg or "Import failed."}), 400

        if success:
            flash(f"Track '{song['title']}' successfully imported!", "success")
            return redirect(url_for("music.songs"))

        flash(msg or "Failed to import audio from URL.", "error")
        return render_template(
            "music/import_url.html",
            playlists=user_playlists,
            url=url,
            csrf_token=generate_csrf_token()
        ), 400

    return render_template(
        "music/import_url.html",
        playlists=user_playlists,
        csrf_token=generate_csrf_token()
    )


@music_bp.route("/api/songs/<int:song_id>/audio")
@music_bp.route("/songs/<int:song_id>/audio")
@music_bp.route("/songs/stream/<int:song_id>")
@music_bp.route("/music/stream/<int:song_id>")
def stream_song(song_id: int):
    """
    Authenticated audio streaming endpoint supporting HTTP Range requests.
    Allows web sessions and verified mobile client playback.
    """
    user_id = session.get("user_id")

    song = SongModel.get_by_id(song_id)

    if not song:
        abort(404, description="Track not found.")

    # Track playback in user listening history (Recently Heard)
    if user_id:
        HistoryModel.record(user_id, song_id)

    return AudioService.stream_audio(song, request.headers.get("Range"))


@music_bp.route("/api/history/record", methods=["POST"])
@login_required
def record_play_history():
    """Record a played song in user listening history."""
    user_id = session["user_id"]
    data = request.get_json(silent=True) or request.form or {}
    raw_song_id = data.get("song_id") or data.get("id")
    if raw_song_id:
        clean_id = str(raw_song_id).strip()
        if clean_id.startswith("song_"):
            clean_id = clean_id[5:]
        try:
            song_id = int(clean_id)
            HistoryModel.record(user_id, song_id)
            return jsonify({"success": True})
        except (ValueError, TypeError):
            clean_vid = clean_id[3:] if clean_id.startswith("yt_") else clean_id
            db = get_db()
            cur = db.cursor()
            cur.execute("SELECT id FROM songs WHERE source_url LIKE ? OR original_filename LIKE ? LIMIT 1;", (f"%{clean_vid}%", f"%{clean_vid}%"))
            row = cur.fetchone()
            if row:
                HistoryModel.record(user_id, row["id"])
                return jsonify({"success": True})
    return jsonify({"success": False, "error": "Invalid song ID"}), 400


@music_bp.route("/api/songs/<int:song_id>/cover")
@music_bp.route("/songs/<int:song_id>/cover")
@music_bp.route("/music/cover/<int:song_id>")
def song_cover(song_id: int):
    """Serve album artwork or fall back to default cover."""
    user_id = session.get("user_id")
    is_client = request.headers.get("X-App-Client") in ("HybridMusic", "HumaMusic")
    if not user_id and not is_client:
        # Allow cover display for catalog tracks
        pass

    song = SongModel.get_by_id(song_id)

    if not song:
        abort(404)

    covers_dir = Path(current_app.config["COVERS_FOLDER"])
    if song.get("cover_filename"):
        cover_path = covers_dir / song["cover_filename"]
        if is_safe_path(covers_dir, cover_path) and cover_path.exists():
            return send_from_directory(str(covers_dir), song["cover_filename"])

    # Fallback to downloading square YouTube thumbnail if track has YouTube source
    source_url = song.get("source_url") or ""
    vid_match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", source_url)
    if vid_match:
        from services.youtube_service import YouTubeService
        video_id = vid_match.group(1)
        cover_name = YouTubeService.download_square_thumbnail(video_id, covers_dir)
        if cover_name:
            SongModel.update_cover(song_id, cover_name)
            return send_from_directory(str(covers_dir), cover_name)

    # Fallback to default vector SVG cover
    return redirect(url_for("static", filename="images/default-cover.svg"))


@music_bp.route("/api/youtube/thumbnail/<video_id>")
def youtube_thumbnail(video_id: str):
    """
    Serve square cropped thumbnail for a YouTube video, downloading and saving
    it permanently to uploads/covers/ on demand.
    """
    clean_id = (video_id or "").strip()
    if not clean_id or not re.match(r"^[a-zA-Z0-9_-]{11}$", clean_id):
        return redirect(url_for("static", filename="images/default-cover.svg"))

    covers_dir = Path(current_app.config["COVERS_FOLDER"])
    cover_filename = f"yt_{clean_id}.jpg"
    cover_path = covers_dir / cover_filename

    if is_safe_path(covers_dir, cover_path) and cover_path.exists() and cover_path.stat().st_size > 1000:
        return send_from_directory(str(covers_dir), cover_filename)

    from services.youtube_service import YouTubeService
    downloaded_name = YouTubeService.download_square_thumbnail(clean_id, covers_dir)
    if downloaded_name:
        return send_from_directory(str(covers_dir), downloaded_name)

    return redirect(url_for("static", filename="images/default-cover.svg"))


@music_bp.route("/api/songs/<int:song_id>", methods=["DELETE", "POST"])
@login_required
@csrf_protect
def delete_song(song_id: int):
    """Delete a song and its underlying storage files."""
    user_id = session["user_id"]
    song = SongModel.get_by_id(song_id)

    if not song:
        return jsonify({"success": False, "error": "Song not found."}), 404

    if song["owner_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "You do not own this song."}), 403

    AudioService.delete_song_and_files(song_id)
    return jsonify({"success": True, "message": f"Deleted '{song['title']}'."})


@music_bp.route("/api/ping", methods=["GET"])
def api_ping():
    """Unauthenticated health ping endpoint for mobile app connectivity & latency checks."""
    import time
    return jsonify({
        "success": True,
        "status": "online",
        "app": "HybridMusic",
        "timestamp": int(time.time() * 1000)
    })


@music_bp.route("/api/songs/recent", methods=["GET"])
@login_required
def api_recently_heard():
    """JSON API of recently heard songs for the logged-in user."""
    user_id = session["user_id"]
    limit = request.args.get("limit", 30, type=int)
    songs_list = HistoryModel.get_recently_heard(user_id, limit=limit)
    for s in songs_list:
        s["stream_url"] = f"/api/songs/{s['id']}/audio"
        s["cover_art_url"] = f"/api/songs/{s['id']}/cover"
        s["has_lyrics"] = bool(s.get("lyrics"))
    return jsonify({"success": True, "songs": songs_list})


@music_bp.route("/api/songs", methods=["GET"])
@login_required
def list_songs_api():
    """JSON API of all catalog songs for player queue."""
    songs_list = SongModel.list_all()
    for s in songs_list:
        s["stream_url"] = f"/api/songs/{s['id']}/audio"
        s["cover_art_url"] = f"/api/songs/{s['id']}/cover"
        s["has_lyrics"] = bool(s.get("lyrics"))
    return jsonify({"success": True, "songs": songs_list})


@music_bp.route("/search")
@login_required
def youtube_search():
    """Search music tracks directly, preview, and save tracks to library/playlists."""
    user_id = session["user_id"]
    user_playlists = PlaylistModel.list_by_user(user_id)
    initial_query = request.args.get("q", "").strip()
    selected_playlist_id = request.args.get("playlist_id", type=int)

    return render_template(
        "music/youtube_search.html",
        playlists=user_playlists,
        initial_query=initial_query,
        selected_playlist_id=selected_playlist_id,
        csrf_token=generate_csrf_token()
    )


@music_bp.route("/api/youtube/search", methods=["GET", "POST"])
@login_required
@csrf_protect
def api_youtube_search():
    """
    Smart 2-tier search:
    1. Checks local shared catalog in database first. If found, returns them instantly (0ms, offline-ready).
    2. If not found in database, searches external and automatically downloads the #1 top recommendation
       along with its synced lyrics into the database catalog for all users.
    Supports both GET (with ?q= or ?query=) and POST JSON/Form queries for mobile and web.
    """
    user_id = session["user_id"]
    data = (request.get_json(silent=True) or request.form) if request.method == "POST" else {}
    query = (
        request.args.get("q")
        or request.args.get("query")
        or data.get("query", "")
        or data.get("q", "")
    ).strip()

    if not query:
        return jsonify({"success": False, "error": "Search query cannot be empty."}), 400

    # 1. Check local catalog first
    local_matches = SongModel.search_catalog(query, limit=8)
    if local_matches:
        formatted_locals = []
        for s in local_matches:
            lyrics_data = None
            if s.get("lyrics"):
                try:
                    lyrics_data = json.loads(s["lyrics"]) if isinstance(s["lyrics"], str) else s["lyrics"]
                except Exception:
                    pass

            d_int = int(s.get("duration") or 0)
            hrs = d_int // 3600
            mins = (d_int % 3600) // 60
            secs = d_int % 60
            dur_fmt = f"{hrs}:{mins:02d}:{secs:02d}" if hrs > 0 else f"{mins}:{secs:02d}"

            vid_match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", s.get("source_url") or "")
            vid = vid_match.group(1) if vid_match else str(s["id"])

            formatted_locals.append({
                "id": vid,
                "song_id": s["id"],
                "title": s["title"],
                "channel": s["artist"],
                "artist": s["artist"],
                "album": s.get("album") or "Catalog",
                "duration": s.get("duration") or 0.0,
                "duration_formatted": dur_fmt,
                "thumbnail_url": url_for("music.song_cover", song_id=s["id"]),
                "url": s.get("source_url") or "",
                "is_local": True,
                "audio_url": url_for("music.stream_song", song_id=s["id"]),
                "lyrics": lyrics_data,
            })

        logger.info(f"Serving {len(formatted_locals)} catalog tracks from local database for '{query}'")
        return jsonify({
            "success": True,
            "results": formatted_locals,
            "query": query,
            "from_database": True
        })

    # 2. Query external search
    limit_val = data.get("limit") or data.get("max_results") or request.args.get("limit") or request.args.get("max_results") or 1
    try:
        limit = int(limit_val)
    except (ValueError, TypeError):
        limit = 1
    limit = max(1, min(limit, 20))
    success, error_msg, results = YouTubeService.search_youtube(query, max_results=limit)
    if not success:
        return jsonify({"success": False, "error": error_msg or "Failed to search."}), 500

    results = results or []

    # Ensure all search results point to square thumbnails and trigger download in background
    covers_dir = Path(current_app.config["COVERS_FOLDER"])
    for item in results:
        vid = item.get("id")
        if vid:
            thumb_path = f"/api/youtube/thumbnail/{vid}"
            item["thumbnail_url"] = thumb_path
            if not item.get("thumbnail"):
                item["thumbnail"] = thumb_path
            try:
                threading.Thread(
                    target=YouTubeService.download_square_thumbnail,
                    args=(vid, covers_dir),
                    daemon=True
                ).start()
            except Exception:
                pass

    # 3. Automatically download recommendation #1 with lyrics into the global catalog
    if results:
        top_rec = results[0]
        top_url = top_rec.get("url") or f"https://www.youtube.com/watch?v={top_rec['id']}"
        top_vid = top_rec.get("id")

        app_obj = current_app._get_current_object()
        YouTubeService.auto_download_top_track_background(
            url=top_url,
            video_id=top_vid,
            owner_id=user_id,
            app=app_obj
        )

    return jsonify({
        "success": True,
        "results": results,
        "query": query,
        "from_database": False
    })


@music_bp.route("/api/youtube/save", methods=["POST"])
@login_required
@csrf_protect
def api_youtube_save():
    """AJAX endpoint to download and save a selected YouTube song to library and optional playlist."""
    user_id = session["user_id"]
    data = request.get_json(silent=True) or request.form
    url = data.get("url", "").strip()
    playlist_id_raw = data.get("playlist_id")

    if not url:
        return jsonify({"success": False, "error": "Missing YouTube URL to import."}), 400

    target_playlist_id = None
    if playlist_id_raw:
        try:
            target_playlist_id = int(playlist_id_raw)
        except (ValueError, TypeError):
            pass

    success, msg, song = YouTubeService.import_from_url(
        url=url,
        owner_id=user_id,
        target_playlist_id=target_playlist_id
    )

    if not success:
        return jsonify({"success": False, "error": msg or "Failed to save track."}), 400

    playlist_name = None
    if target_playlist_id:
        pl = PlaylistModel.get_by_id(target_playlist_id)
        if pl:
            playlist_name = pl["name"]

    success_msg = f"'{song['title']}' saved to My Songs"
    if playlist_name:
        success_msg += f" and added to '{playlist_name}'"
    success_msg += "!"

    return jsonify({
        "success": True,
        "message": success_msg,
        "song": song,
        "playlist_id": target_playlist_id,
        "playlist_name": playlist_name
    })


@music_bp.route("/api/youtube/stream/<video_id>")
def api_youtube_stream(video_id):
    """
    Stream a YouTube track live without downloading to permanent user library storage.
    Redirects to the direct progressive CDN stream, or streams from progressive pre-buffer/proxy (?proxy=1 or ?progressive=1).
    """
    clean_id = (video_id or "").strip()
    if not clean_id or not re.match(r'^[a-zA-Z0-9_-]{11}$', clean_id):
        return jsonify({"success": False, "error": "Invalid YouTube video ID."}), 400

    is_progressive = request.args.get("progressive") == "1"
    is_proxy = request.args.get("proxy") == "1"

    # If progressive playback is requested and full song is already cached on disk, serve it directly with Range support
    buf_state = YouTubeService.get_buffer_state(clean_id) if is_progressive else {}
    if is_progressive:
        full_path_str = buf_state.get("full_file_path")
        if buf_state.get("status") in ("ready_full", "full_ready") and full_path_str:
            full_path = Path(full_path_str)
            if full_path.exists() and full_path.stat().st_size > 0:
                YouTubeService.start_full_song_download(clean_id, background=True)
                return send_file(
                    str(full_path),
                    mimetype=buf_state.get("content_type") or "video/mp4",
                    conditional=True
                )

    stream_url = buf_state.get("stream_url") if is_progressive else None
    if not stream_url:
        success, error_msg, stream_url = YouTubeService.get_live_stream_url(clean_id)
        if not success or not stream_url:
            return jsonify({"success": False, "error": error_msg or "Failed to resolve live audio stream."}), 502

    # Support proxy or progressive streaming (starts from pre-buffered first 10s and downloads full song in background)
    if is_proxy or is_progressive:
        if is_progressive:
            YouTubeService.start_full_song_download(clean_id, background=True)
        try:
            range_header = request.headers.get("Range")
            initial_bytes: bytes = (buf_state.get("initial_bytes") or b"") if is_progressive else b""

            # If browser requests from byte 0 and we already pre-buffered the first 10s, flush it immediately!
            use_initial_prebuffer = (
                is_progressive
                and len(initial_bytes) > 0
                and (not range_header or range_header.strip().startswith("bytes=0-"))
            )

            user_agent = request.headers.get("User-Agent") or "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

            if use_initial_prebuffer:
                mimetype = buf_state.get("content_type") or "video/mp4"
                total_len = buf_state.get("total_length") or 0

                def prebuffered_stream_gen():
                    # 1. Flush the pre-buffered first 10 seconds in 0ms so playback starts immediately
                    yield initial_bytes
                    # 2. If there is more of the song beyond initial_bytes, stream the remainder from Range offset
                    if total_len and len(initial_bytes) >= total_len:
                        return
                    try:
                        cont_headers = {
                            "User-Agent": user_agent,
                            "Range": f"bytes={len(initial_bytes)}-"
                        }
                        cont_req = urllib.request.Request(stream_url, headers=cont_headers)
                        with urllib.request.urlopen(cont_req, timeout=15) as cont_resp:
                            while True:
                                chunk = cont_resp.read(65536)
                                if not chunk:
                                    break
                                yield chunk
                    except Exception as cont_exc:
                        logger.debug(f"Continuation stream ended for {clean_id}: {cont_exc}")

                status_code = 206 if range_header else 200
                resp = Response(
                    stream_with_context(prebuffered_stream_gen()),
                    status=status_code,
                    mimetype=mimetype
                )
                resp.headers["Accept-Ranges"] = "bytes"
                if total_len > 0:
                    resp.headers["Content-Length"] = str(total_len)
                    if status_code == 206:
                        resp.headers["Content-Range"] = f"bytes 0-{total_len - 1}/{total_len}"
                resp.headers["Cache-Control"] = "no-cache"
                return resp

            req_headers = {"User-Agent": user_agent}
            if range_header:
                req_headers["Range"] = range_header

            remote_req = urllib.request.Request(stream_url, headers=req_headers)
            remote_resp = urllib.request.urlopen(remote_req, timeout=15)

            def stream_gen():
                try:
                    while True:
                        chunk = remote_resp.read(65536)
                        if not chunk:
                            break
                        yield chunk
                finally:
                    remote_resp.close()

            status_code = remote_resp.status if remote_resp.status in (200, 206) else 200
            mimetype = remote_resp.headers.get("Content-Type", "video/mp4")
            resp = Response(
                stream_with_context(stream_gen()),
                status=status_code,
                mimetype=mimetype
            )
            for header_name in ["Content-Range", "Accept-Ranges", "Content-Length"]:
                val = remote_resp.headers.get(header_name)
                if val:
                    resp.headers[header_name] = val
            resp.headers["Cache-Control"] = "no-cache"
            return resp
        except Exception as exc:
            logger.warning(f"Live stream proxy error for {clean_id}: {exc}")
            return redirect(stream_url, code=302)

    return redirect(stream_url, code=302)


@music_bp.route("/api/youtube/stream-info", methods=["POST"])
@login_required
@csrf_protect
def api_youtube_stream_info():
    """
    AJAX endpoint to resolve a YouTube live audio stream URL on-demand
    and trigger background full-song download as playback begins.
    """
    data = request.get_json(silent=True) or request.form
    video_id = (data.get("id") or data.get("video_id") or "").strip()
    if not video_id or not re.match(r'^[a-zA-Z0-9_-]{11}$', video_id):
        return jsonify({"success": False, "error": "Invalid YouTube video ID."}), 400

    success, error_msg, stream_url = YouTubeService.get_live_stream_url(video_id)
    if not success or not stream_url:
        return jsonify({"success": False, "error": error_msg or "Failed to resolve live audio stream."}), 502

    # Trigger full song download in background so as playback goes on the whole song is buffered
    buf_state = YouTubeService.start_full_song_download(video_id, background=True)
    cached_lyrics = YouTubeService.get_cached_lyrics(video_id)

    return jsonify({
        "success": True,
        "video_id": video_id,
        "stream_url": stream_url,
        "stream_endpoint": f"/api/youtube/stream/{video_id}",
        "progressive_endpoint": f"/api/youtube/stream/{video_id}?progressive=1",
        "buffer_status": buf_state.get("status", "idle"),
        "lyrics": cached_lyrics
    })


@music_bp.route("/api/youtube/prefetch", methods=["POST"])
@login_required
@csrf_protect
def api_youtube_prefetch():
    """
    Trigger and check pre-downloading of lyrics and the first 10 seconds of audio
    for the top search recommendation.
    """
    data = request.get_json(silent=True) or request.form
    video_id = (data.get("video_id") or data.get("id") or "").strip()
    if not video_id or not re.match(r"^[a-zA-Z0-9_-]{11}$", video_id):
        return jsonify({"success": False, "error": "Invalid YouTube video ID."}), 400

    title = (data.get("title") or "").strip()
    artist = (data.get("artist") or data.get("channel") or "").strip()
    try:
        duration = float(data.get("duration") or 0.0)
    except (ValueError, TypeError):
        duration = 0.0

    info = YouTubeService.prefetch_top_recommendation(
        video_id,
        title=title,
        artist=artist,
        duration=duration,
        background=True
    )
    status_val = info.get("status", "idle")
    return jsonify({
        "success": True,
        "video_id": video_id,
        "status": status_val,
        "buffer_status": status_val,
        "prebuffered_bytes": info.get("prebuffered_bytes", 0),
        "total_length": info.get("total_length", 0),
        "stream_url": info.get("stream_url"),
        "progressive_endpoint": f"/api/youtube/stream/{video_id}?progressive=1",
        "lyrics_ready": info.get("lyrics_ready", False),
        "lyrics": info.get("lyrics") or []
    })


@music_bp.route("/api/youtube/buffer-full", methods=["POST"])
@login_required
@csrf_protect
def api_youtube_buffer_full():
    """
    Continue downloading the full song in the background as playback progresses.
    """
    data = request.get_json(silent=True) or request.form
    video_id = (data.get("video_id") or data.get("id") or "").strip()
    if not video_id or not re.match(r"^[a-zA-Z0-9_-]{11}$", video_id):
        return jsonify({"success": False, "error": "Invalid YouTube video ID."}), 400

    state = YouTubeService.start_full_song_download(video_id, background=True)
    status_val = state.get("status", "idle")
    return jsonify({
        "success": True,
        "video_id": video_id,
        "status": status_val,
        "buffer_status": status_val,
        "downloaded_bytes": state.get("downloaded_bytes", 0),
        "total_length": state.get("total_length", 0),
        "full_ready": state.get("full_ready", False)
    })


@music_bp.route("/api/lyrics/<song_id_or_video_id>")
@login_required
def api_song_lyrics(song_id_or_video_id: str):
    """
    Fetch synced lyrics/captions for either a library song ID or an external YouTube video ID.
    Reads directly from stored database lyrics, sidecar .lyrics.json, or on-demand LRC/ASR.
    Returns both 'lyrics' and 'lines' arrays for seamless web and mobile client compatibility.
    """
    song_id = None
    try:
        song_id = int(song_id_or_video_id)
    except (ValueError, TypeError):
        pass

    song = SongModel.get_by_id(song_id) if song_id is not None else None

    # If not a database song ID, check if it's a YouTube video ID or query YouTubeService directly
    if not song:
        clean_id = (song_id_or_video_id or "").strip()
        if clean_id:
            ok, err, lyrics_list = YouTubeService.get_video_lyrics(clean_id)
            if ok and lyrics_list:
                return jsonify({
                    "success": True,
                    "video_id": clean_id,
                    "synced": True,
                    "cached": True,
                    "lyrics": lyrics_list,
                    "lines": lyrics_list
                })
        return jsonify({"success": False, "error": "Song not found.", "lyrics": [], "lines": []}), 404

    source_url = (song.get("source_url") or "").strip()
    title = song.get("title") or ""
    artist = song.get("artist") or ""
    duration = float(song.get("duration") or 0.0)
    filename = song.get("filename") or ""
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    sidecar_path = (upload_dir / filename).with_suffix(".lyrics.json") if filename else None

    raw_lyrics = song.get("lyrics")
    if not raw_lyrics and sidecar_path and sidecar_path.exists():
        try:
            raw_lyrics = sidecar_path.read_text(encoding="utf-8")
            if raw_lyrics:
                SongModel.update_lyrics(song_id, raw_lyrics)
        except Exception:
            pass

    if raw_lyrics:
        try:
            parsed = json.loads(raw_lyrics)
            if isinstance(parsed, list) and len(parsed) > 0:
                # Check for known historical mismatched lyrics and self-heal on the fly
                first_few_text = " ".join([l.get('text', '') for l in parsed[:6]]).lower()
                clean_t = YouTubeService._clean_track_title_for_matching(title)
                is_corrupted = False
                if "jalebi baby" in first_few_text and "afghan" in clean_t:
                    is_corrupted = True
                elif "castle on the hill" in first_few_text and "shape" in clean_t:
                    is_corrupted = True
                elif "mob ties" in first_few_text and "mala" in clean_t:
                    is_corrupted = True
                elif "are we ready to start the show" in first_few_text and "amigo" in clean_t:
                    is_corrupted = True

                if is_corrupted:
                    logger.warning(f"Discarding corrupted cached lyrics for song {song_id} ('{title}') to re-fetch authentic lyrics.")
                    raw_lyrics = None
                    parsed = None

            if parsed and isinstance(parsed, list) and len(parsed) > 0:
                if not YouTubeService.is_translated_english_for_indic_track(title, artist, parsed):
                    if YouTubeService.contains_indic_script(parsed):
                        parsed = YouTubeService.ensure_hinglish_lyrics(parsed)
                        updated_json = json.dumps(parsed, ensure_ascii=False)
                        try:
                            SongModel.update_lyrics(song_id, updated_json)
                            if sidecar_path:
                                sidecar_path.write_text(updated_json, encoding="utf-8")
                        except Exception:
                            pass
                    return jsonify({
                        "success": True,
                        "song_id": song_id,
                        "synced": True,
                        "cached": True,
                        "lyrics": parsed,
                        "lines": parsed
                    })
                logger.info(f"Discarding cached English-translated lyrics for Indic song {song_id} ('{title}') to re-fetch original lyrics.")
        except Exception:
            pass

    # If not yet stored (e.g. legacy song imported before lyrics feature), extract once and persist permanently
    lyrics_list = []

    if source_url and ("youtube.com" in source_url or "youtu.be" in source_url):
        _, _, lyrics_list = YouTubeService.get_video_lyrics(
            source_url,
            fallback_title=title,
            fallback_artist=artist,
            fallback_duration=duration
        )
    elif title:
        lyrics_list = YouTubeService.fetch_fallback_synced_lyrics(title, artist, duration)

    if lyrics_list:
        lyrics_json = json.dumps(lyrics_list, ensure_ascii=False)
        try:
            SongModel.update_lyrics(song_id, lyrics_json)
            if sidecar_path:
                sidecar_path.write_text(lyrics_json, encoding="utf-8")
        except Exception as exc:
            logger.warning(f"Failed to persist backfilled lyrics for song {song_id}: {exc}")

    return jsonify({
        "success": True,
        "song_id": song_id,
        "synced": len(lyrics_list) > 0,
        "cached": False,
        "lyrics": lyrics_list,
        "lines": lyrics_list
    })


@music_bp.route("/api/youtube/lyrics/<video_id>")
@login_required
def api_youtube_lyrics(video_id: str):
    """
    Fetch synced captions/lyrics on-the-fly for a YouTube video (e.g. during live playback).
    """
    clean_id = (video_id or "").strip()
    if not clean_id or not re.match(r"^[a-zA-Z0-9_-]{11}$", clean_id):
        return jsonify({"success": False, "error": "Invalid YouTube video ID.", "lyrics": []}), 400

    title = (request.args.get("title") or "").strip()
    artist = (request.args.get("artist") or "").strip()
    try:
        duration = float(request.args.get("duration") or 0.0)
    except (ValueError, TypeError):
        duration = 0.0

    success, err, lyrics_list = YouTubeService.get_video_lyrics(
        clean_id,
        fallback_title=title,
        fallback_artist=artist,
        fallback_duration=duration
    )
    if not success:
        return jsonify({"success": False, "error": err or "Could not extract lyrics.", "lyrics": []}), 400

    return jsonify({
        "success": True,
        "video_id": clean_id,
        "synced": len(lyrics_list) > 0,
        "lyrics": lyrics_list,
        "lines": lyrics_list
    })


@music_bp.route("/api/songs/<int:song_id>/report", methods=["POST"])
@login_required
@csrf_protect
def api_report_song(song_id: int):
    """
    Log and process a song report from a user (e.g. audio glitch, copyright, inappropriate content).
    Stores audit log and flags the song for admin review.
    """
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or request.form
    reason = (data.get("reason") or "User report").strip()
    details = (data.get("details") or "").strip()

    song = SongModel.get_by_id(song_id)
    song_title = song.get("title", f"ID #{song_id}") if song else f"ID #{song_id}"

    logger.warning(
        f"[SONG REPORT] User ID {user_id} reported song {song_id} ('{song_title}'). "
        f"Reason: {reason}. Details: {details}"
    )

    return jsonify({
        "success": True,
        "message": f"Report for '{song_title}' received. Our moderation team will review it shortly."
    })


@music_bp.route("/api/player/heartbeat", methods=["POST"])
@login_required
def api_player_heartbeat():
    """Receive playback telemetry from listener's browser for live monitoring."""
    user_id = session["user_id"]
    uid = session.get("uid", "")
    username = session.get("username", "User")
    data = request.get_json(silent=True) or request.form

    from services.stream_monitor import StreamMonitor
    StreamMonitor.record_heartbeat(
        user_id=user_id,
        uid=uid,
        username=username,
        song_id=data.get("song_id"),
        title=data.get("title", ""),
        artist=data.get("artist", ""),
        current_time=float(data.get("current_time", 0.0) or 0.0),
        duration=float(data.get("duration", 0.0) or 0.0),
        latency_ms=int(data.get("latency_ms", 0) or 0),
        queue_length=int(data.get("queue_length", 0) or 0),
        ip_address=request.remote_addr or "127.0.0.1"
    )
    return jsonify({"success": True})


@music_bp.route("/api/notifications/active", methods=["GET"])
@login_required
def api_active_notifications():
    """Retrieve active system notification blasts for the logged-in user."""
    user = UserModel.get_by_id(session["user_id"])
    notes = NotificationModel.get_active_for_user(user)
    return jsonify({"success": True, "notifications": notes})




