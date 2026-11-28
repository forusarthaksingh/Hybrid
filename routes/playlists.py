"""
Playlists routes for creating, viewing, renaming, deleting playlists,
and managing playlist tracks (adding, removing, reordering).
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session, abort, current_app
from database.connection import get_db
from models.playlist import PlaylistModel
from models.song import SongModel
from utils.decorators import login_required, csrf_protect
from utils.security import generate_csrf_token

playlists_bp = Blueprint("playlists", __name__)


@playlists_bp.route("/playlists")
@login_required
def index():
    """List all playlists owned by the current user."""
    user_id = session["user_id"]
    user_playlists = PlaylistModel.list_by_user(user_id)
    return render_template(
        "playlists/playlists.html",
        playlists=user_playlists,
        csrf_token=generate_csrf_token()
    )


@playlists_bp.route("/playlists/<int:playlist_id>")
@login_required
def view_playlist(playlist_id: int):
    """View details and track listing for a specific playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        abort(404, description="Playlist not found.")

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        abort(403, description="Access to this playlist is denied.")

    songs = PlaylistModel.get_songs(playlist_id)
    all_user_songs = SongModel.list_all()

    return render_template(
        "playlists/playlist.html",
        playlist=playlist,
        songs=songs,
        all_user_songs=all_user_songs,
        csrf_token=generate_csrf_token()
    )


@playlists_bp.route("/api/playlists", methods=["GET"])
@login_required
def list_user_playlists_api():
    """List all playlists for the logged-in user in JSON format."""
    user_id = session["user_id"]
    playlists = PlaylistModel.list_by_user(user_id)
    return jsonify({"success": True, "playlists": playlists})


@playlists_bp.route("/api/playlists", methods=["POST"])
@login_required
@csrf_protect
def create_playlist():
    """Create a new playlist via AJAX or form post."""
    user_id = session["user_id"]
    name = (
        request.json.get("name") if request.is_json
        else request.form.get("name")
    )

    if not name or not name.strip():
        return jsonify({"success": False, "error": "Playlist name cannot be empty."}), 400

    clean_name = name.strip()[:100]
    playlist_id = PlaylistModel.create(user_id, clean_name)
    playlist = PlaylistModel.get_by_id(playlist_id)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "message": f"Playlist '{clean_name}' created.",
            "playlist": playlist
        }), 201

    flash(f"Playlist '{clean_name}' created successfully.", "success")
    return redirect(url_for("playlists.view_playlist", playlist_id=playlist_id))


@playlists_bp.route("/api/playlists/<int:playlist_id>/rename", methods=["POST", "PUT"])
@login_required
@csrf_protect
def rename_playlist(playlist_id: int):
    """Rename an existing playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    name = (
        request.json.get("name") if request.is_json
        else request.form.get("name")
    )

    if not name or not name.strip():
        return jsonify({"success": False, "error": "Playlist name cannot be empty."}), 400

    clean_name = name.strip()[:100]
    PlaylistModel.rename(playlist_id, clean_name)

    return jsonify({"success": True, "message": "Playlist renamed successfully.", "name": clean_name})


@playlists_bp.route("/api/playlists/<int:playlist_id>", methods=["DELETE", "POST"])
@login_required
@csrf_protect
def delete_playlist(playlist_id: int):
    """Delete a playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    PlaylistModel.delete(playlist_id)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"success": True, "message": "Playlist deleted successfully."})

    flash("Playlist deleted.", "info")
    return redirect(url_for("playlists.index"))


@playlists_bp.route("/api/playlists/<int:playlist_id>/songs", methods=["POST"])
@login_required
@csrf_protect
def add_song_to_playlist(playlist_id: int):
    """Add a song to a playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    song_id = request.json.get("song_id") if request.is_json else request.form.get("song_id")
    if not song_id:
        return jsonify({"success": False, "error": "Song ID is required."}), 400

    song = SongModel.get_by_id(int(song_id))
    if not song:
        return jsonify({"success": False, "error": "Song not found."}), 404

    if PlaylistModel.is_song_in_playlist(playlist_id, int(song_id)):
        return jsonify({"success": False, "error": "Song is already in this playlist."}), 409

    added = PlaylistModel.add_song(playlist_id, int(song_id))
    if added:
        return jsonify({"success": True, "message": f"Added '{song['title']}' to playlist."}), 201

    return jsonify({"success": False, "error": "Could not add song to playlist."}), 500


@playlists_bp.route("/api/playlists/<int:playlist_id>/songs/<int:song_id>", methods=["DELETE", "POST"])
@login_required
@csrf_protect
def remove_song_from_playlist(playlist_id: int, song_id: int):
    """Remove a song from a playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    removed = PlaylistModel.remove_song(playlist_id, song_id)
    if removed:
        return jsonify({"success": True, "message": "Song removed from playlist."})

    return jsonify({"success": False, "error": "Song was not in this playlist."}), 404


@playlists_bp.route("/api/playlists/<int:playlist_id>/reorder", methods=["POST"])
@login_required
@csrf_protect
def reorder_playlist(playlist_id: int):
    """Update track order positions in a playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    data = request.get_json(silent=True) or {}
    song_ids = data.get("song_ids", [])

    if not isinstance(song_ids, list):
        return jsonify({"success": False, "error": "Invalid format for song_ids."}), 400

    clean_ids = [int(sid) for sid in song_ids if isinstance(sid, (int, str)) and str(sid).isdigit()]
    PlaylistModel.reorder_songs(playlist_id, clean_ids)

    return jsonify({"success": True, "message": "Playlist order updated."})


@playlists_bp.route("/api/playlists/<int:playlist_id>/tracks", methods=["GET"])
@login_required
def get_playlist_tracks_json(playlist_id: int):
    """Return JSON track list for playlist playback."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)

    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404

    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    # Increment play count for this playlist
    PlaylistModel.record_play(playlist_id)

    tracks = PlaylistModel.get_songs(playlist_id)
    for s in tracks:
        s["stream_url"] = f"/api/songs/{s['id']}/audio"
        s["cover_art_url"] = f"/api/songs/{s['id']}/cover"
        s["has_lyrics"] = bool(s.get("lyrics"))
    return jsonify({"success": True, "tracks": tracks, "playlist_name": playlist["name"]})


@playlists_bp.route("/api/playlists/<int:playlist_id>/play", methods=["POST"])
@login_required
@csrf_protect
def record_playlist_play(playlist_id: int):
    """Record a play event on a playlist."""
    user_id = session["user_id"]
    playlist = PlaylistModel.get_by_id(playlist_id)
    if not playlist:
        return jsonify({"success": False, "error": "Playlist not found."}), 404
    if playlist["user_id"] != user_id and not session.get("is_admin"):
        return jsonify({"success": False, "error": "Access denied."}), 403

    PlaylistModel.record_play(playlist_id)
    return jsonify({"success": True})


@playlists_bp.route("/api/favorites/toggle", methods=["POST"])
@login_required
@csrf_protect
def api_toggle_favorite():
    """Toggle a song inside the user's default 'Favourites' playlist."""
    user_id = session["user_id"]
    data = request.get_json(silent=True) or request.form or {}
    raw_song_id = data.get("song_id") or data.get("id")
    if not raw_song_id:
        return jsonify({"success": False, "error": "Song ID required"}), 400

    clean_id = str(raw_song_id).strip()
    if clean_id.startswith("song_"):
        clean_id = clean_id[5:]

    song_id = None
    try:
        song_id = int(clean_id)
    except (ValueError, TypeError):
        pass

    if song_id is None:
        clean_vid = clean_id[3:] if clean_id.startswith("yt_") else clean_id
        db = get_db()
        cur = db.cursor()
        cur.execute("SELECT id FROM songs WHERE source_url LIKE ? OR original_filename LIKE ? LIMIT 1;", (f"%{clean_vid}%", f"%{clean_vid}%"))
        row = cur.fetchone()
        if row:
            song_id = row["id"]
        else:
            try:
                from services.youtube_service import YouTubeService
                yt_url = f"https://www.youtube.com/watch?v={clean_vid}"
                fav_id = PlaylistModel.get_or_create_favourites(user_id)
                success, msg, song = YouTubeService.import_from_url(
                    url=yt_url,
                    owner_id=user_id,
                    target_playlist_id=fav_id
                )
                if success and song:
                    return jsonify({
                        "success": True,
                        "favorited": True,
                        "song_id": song["id"],
                        "playlist_id": fav_id,
                        "message": "Added to Favourites"
                    })
            except Exception as e:
                current_app.logger.warning(f"Could not auto-import favorite youtube track: {e}")
            return jsonify({"success": False, "error": "Invalid Song ID"}), 400

    is_favorited = PlaylistModel.toggle_favourite(user_id, song_id)
    fav_id = PlaylistModel.get_or_create_favourites(user_id)
    return jsonify({
        "success": True,
        "favorited": is_favorited,
        "song_id": song_id,
        "playlist_id": fav_id,
        "message": "Added to Favourites" if is_favorited else "Removed from Favourites"
    })


@playlists_bp.route("/api/favorites/ids", methods=["GET"])
@login_required
def api_favorite_ids():
    """Get list of song IDs in user's 'Favourites' playlist."""
    user_id = session["user_id"]
    ids = PlaylistModel.get_favourite_song_ids(user_id)
    return jsonify({"success": True, "favorite_ids": ids})
