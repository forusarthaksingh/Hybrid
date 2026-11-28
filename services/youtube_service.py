"""
External audio import service leveraging yt-dlp with SSRF defense,
strict timeouts, size limits, and safe argument array execution.
"""

import re
import io
import sys
import json
import uuid
import shutil
import time
import logging
import threading
import subprocess
import urllib.request
from pathlib import Path
from typing import Tuple, Optional, Dict, Any, List
from flask import current_app
from PIL import Image

from models.song import SongModel
from models.playlist import PlaylistModel
from models.user import UserModel
from utils.validators import validate_remote_url
from utils.security import is_safe_path
from services.audio_service import AudioService

logger = logging.getLogger("hybrid.youtube")

# In-memory search cache with 15-minute TTL to provide instant responses
_SEARCH_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 900

# In-memory live stream URL cache with 2-hour TTL
_STREAM_CACHE: Dict[str, Tuple[float, str]] = {}
_STREAM_CACHE_TTL_SECONDS = 7200

# In-memory synced lyrics cache with 2-hour TTL
_LYRICS_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_LYRICS_CACHE_TTL_SECONDS = 7200

# Metadata lookup cache from search results keyed by video_id
_VIDEO_META_CACHE: Dict[str, Dict[str, Any]] = {}

# Progressive pre-buffer & full-song download state keyed by video_id
_AUDIO_BUFFER_STATE: Dict[str, Dict[str, Any]] = {}
_BUFFER_LOCK = threading.Lock()

# Thread-safe in-flight imports tracking to prevent duplicate simultaneous downloads
_IN_FLIGHT_IMPORTS: set = set()
_IMPORT_LOCK = threading.Lock()

# ~360 KB covers the MP4 moov header + first ~10-15 seconds of audio for instant start
_FIRST_10S_BYTE_LIMIT = 360 * 1024

# Local cache folder for pre-buffered 10s chunks, progressive full tracks, and lyrics
_LIVE_CACHE_DIR = Path(__file__).resolve().parent.parent / "uploads" / "live_cache"
try:
    _LIVE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    pass


class YouTubeService:
    """Safely executes yt-dlp to extract and download audio from supported URLs."""

    @classmethod
    def import_from_url(
        cls,
        url: str,
        owner_id: int,
        target_playlist_id: Optional[int] = None,
        bypass_quota: bool = False
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """
        Validate URL, execute yt-dlp safely, extract metadata + synced lyrics, and persist the audio track.
        Reuses pre-fetched lyrics/metadata when available so saved songs never need to pull lyrics in realtime.
        Prevents duplicate downloads if track already exists in the catalog.
        """
        # 1. Validate URL and block SSRF attempts
        is_valid_url, url_error = validate_remote_url(url)
        if not is_valid_url:
            return False, url_error or "Invalid URL.", None

        id_match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", url or "")
        video_id = id_match.group(1) if id_match else ""

        # Deduplication: return existing catalog song if already downloaded by any user
        existing_song = SongModel.find_by_source_url(url) or (SongModel.find_by_video_id(video_id) if video_id else None)
        if existing_song:
            logger.info(f"Song already in shared catalog: '{existing_song['title']}' (ID: {existing_song['id']})")
            if target_playlist_id:
                playlist = PlaylistModel.get_by_id(target_playlist_id)
                if playlist:
                    PlaylistModel.add_song(target_playlist_id, existing_song["id"])
            return True, "Audio already available in catalog.", existing_song

        # If an import is already running for this video ID, wait for it to finish rather than duplicating
        if video_id:
            already_in_flight = False
            with _IMPORT_LOCK:
                if video_id in _IN_FLIGHT_IMPORTS:
                    already_in_flight = True
                else:
                    _IN_FLIGHT_IMPORTS.add(video_id)

            if already_in_flight:
                logger.info(f"Import for {video_id} is already in-flight. Waiting for completion...")
                for _ in range(60):  # wait up to 30s
                    time.sleep(0.5)
                    found = SongModel.find_by_video_id(video_id) or SongModel.find_by_source_url(url)
                    if found:
                        if target_playlist_id:
                            playlist = PlaylistModel.get_by_id(target_playlist_id)
                            if playlist:
                                PlaylistModel.add_song(target_playlist_id, found["id"])
                        return True, "Audio already available in catalog.", found
                # If still not found after timeout, proceed to acquire slot
                with _IMPORT_LOCK:
                    _IN_FLIGHT_IMPORTS.add(video_id)

        try:
            return cls._execute_import(url, video_id, owner_id, target_playlist_id, bypass_quota)
        finally:
            if video_id:
                with _IMPORT_LOCK:
                    _IN_FLIGHT_IMPORTS.discard(video_id)

    @classmethod
    def download_square_thumbnail(cls, video_id: str, covers_dir: Path) -> Optional[str]:
        """
        Download the YouTube video thumbnail, crop black letterbox borders and center-crop
        to a pristine 1:1 square, save to covers_dir, and return the cover filename.
        """
        if not video_id:
            return None

        cover_filename = f"yt_{video_id}.jpg"
        out_path = Path(covers_dir) / cover_filename
        if out_path.exists() and out_path.stat().st_size > 1000:
            return cover_filename

        urls_to_try = [
            f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg",
            f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        ]

        img_bytes = None
        for u in urls_to_try:
            try:
                req = urllib.request.Request(
                    u,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    if resp.status == 200:
                        data = resp.read()
                        if len(data) > 1000:
                            img_bytes = data
                            break
            except Exception:
                continue

        if not img_bytes:
            return None

        try:
            im = Image.open(io.BytesIO(img_bytes))
            w, h = im.size
            # YouTube standard 4:3 (480x360) has 45px black letterbox top and bottom
            if abs(w / h - 4/3) < 0.05:
                im = im.crop((0, int(0.125 * h), w, int(0.875 * h)))
                w, h = im.size

            # Center-crop to 1:1 square
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            im = im.crop((left, top, left + side, top + side))
            im = im.resize((500, 500), Image.Resampling.LANCZOS)
            if im.mode in ('RGBA', 'P'):
                im = im.convert('RGB')

            out_path.parent.mkdir(parents=True, exist_ok=True)
            im.save(out_path, format="JPEG", quality=90)
            return cover_filename
        except Exception as exc:
            logger.warning(f"Failed to process square thumbnail for video {video_id}: {exc}")
            return None

    @classmethod
    def _execute_import(
        cls,
        url: str,
        video_id: str,
        owner_id: int,
        target_playlist_id: Optional[int] = None,
        bypass_quota: bool = False
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """Internal execution worker for importing tracks from YouTube."""

        # Check storage quota before downloading (bypassed for automatic catalog caching)
        if not bypass_quota and not UserModel.has_unlimited_storage(owner_id):
            limit_bytes = current_app.config.get("DEFAULT_STORAGE_LIMIT_BYTES", 524288000)
            current_bytes = SongModel.get_user_storage_usage(owner_id)
            if current_bytes >= limit_bytes:
                limit_mb = round(limit_bytes / (1024 * 1024))
                used_mb = round(current_bytes / (1024 * 1024), 1)
                return False, f"Storage quota reached. Free accounts are limited to {limit_mb} MB ({used_mb} MB used). Upgrade to unlimited storage to import more tracks.", None

        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        covers_dir = Path(current_app.config["COVERS_FOLDER"])
        timeout_seconds = current_app.config.get("YTDLP_TIMEOUT_SECONDS", 120)
        cached_meta = _VIDEO_META_CACHE.get(video_id) or {}

        # Unique prefix for the downloaded audio file
        unique_id = uuid.uuid4().hex[:12]
        output_template = str(upload_dir / f"{unique_id}_%(title).50s.%(ext)s")

        # 2. Build safe command array - strictly no shell=True
        has_ffmpeg = shutil.which("ffmpeg") is not None

        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--no-playlist",
            "--no-simulate",
            "--print-json",
            "--max-filesize", "50M",
            "--no-warnings",
            "--output", output_template
        ]

        if has_ffmpeg:
            cmd.extend([
                "--extract-audio",
                "--audio-format", "mp3",
                "--audio-quality", "0"
            ])
        else:
            # Download best native audio stream directly (e.g. M4A or Opus/WebM) without requiring ffmpeg
            cmd.extend([
                "-f", "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio[ext=webm]/bestaudio/best"
            ])

        cmd.append(url)

        logger.info(f"Executing yt-dlp for URL import (User: {owner_id}, has_ffmpeg: {has_ffmpeg})")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False
            )
        except subprocess.TimeoutExpired:
            logger.error(f"yt-dlp timed out after {timeout_seconds}s for URL: {url}")
            return False, "The download took too long and timed out. Try a shorter track.", None
        except Exception as exc:
            logger.error(f"Failed to execute yt-dlp: {exc}", exc_info=True)
            return False, f"Audio downloader execution failed: {str(exc)}", None

        if result.returncode != 0:
            stderr_lower = (result.stderr or "").lower()
            logger.warning(f"yt-dlp failed (code {result.returncode}): {result.stderr}")

            if "private video" in stderr_lower or "sign in" in stderr_lower:
                return False, "This video is private or restricted and cannot be accessed.", None
            if "age-restricted" in stderr_lower:
                return False, "This media is age-restricted and requires sign-in.", None
            if "not available" in stderr_lower or "video unavailable" in stderr_lower:
                return False, "This media is unavailable or has been removed.", None
            if "unsupported url" in stderr_lower:
                return False, "Unsupported media URL. Please provide a supported audio or video link.", None
            if "file is larger than max-filesize" in stderr_lower:
                return False, "The requested audio exceeds the 50MB size limit.", None

            return False, "Failed to download audio from the specified URL.", None

        # 3. Locate the created audio file
        matched_files = [
            f for f in upload_dir.glob(f"{unique_id}_*")
            if not f.name.endswith(".part") and not f.name.endswith(".ytdl") and not f.name.endswith(".json")
        ]

        if not matched_files:
            logger.error(f"yt-dlp reported success but no output audio file was found for prefix {unique_id}.")
            return False, "Downloaded audio file could not be located on the server.", None

        downloaded_file = matched_files[0]
        if not is_safe_path(upload_dir, downloaded_file):
            return False, "Security error: invalid file location.", None

        # 4. Parse metadata and captions/lyrics from JSON output or prefetched caches
        title = cached_meta.get("title") or ""
        artist = cached_meta.get("channel") or "Unknown Artist"
        duration = float(cached_meta.get("duration") or 0.0)
        extracted_lyrics: List[Dict[str, Any]] = []
        yt_info: Optional[Dict[str, Any]] = None

        # Check if lyrics were already prefetched in memory or disk cache for this video_id
        if video_id:
            extracted_lyrics = cls.get_cached_lyrics(video_id)

        for line in result.stdout.splitlines():
            line_str = line.strip()
            if line_str.startswith("{") and line_str.endswith("}"):
                try:
                    info = json.loads(line_str)
                    yt_info = info
                    title = info.get("title") or title
                    artist = info.get("uploader") or info.get("channel") or info.get("artist") or artist
                    duration = float(info.get("duration") or duration or 0.0)
                    if not extracted_lyrics:
                        # 4a. Try manual native/untranslated subtitles first
                        extracted_lyrics = cls.extract_captions_from_info(info, only_manual=True)
                    break
                except Exception:
                    continue

        # Extract tags from downloaded file
        mutagen_meta = AudioService.extract_metadata(downloaded_file, covers_dir)
        if not title:
            title = mutagen_meta["title"]
        if artist == "Unknown Artist" and mutagen_meta["artist"] != "Unknown Artist":
            artist = mutagen_meta["artist"]
        if duration == 0.0:
            duration = mutagen_meta["duration"]

        # 4b. Try curated time-synced lyrics (LRCLIB) before falling back to YouTube auto-ASR captions
        if not extracted_lyrics and title:
            extracted_lyrics = cls.fetch_fallback_synced_lyrics(
                title, artist, duration, synced_only=True, info=yt_info
            )

        # 4c. Try untranslated native YouTube automatic captions
        if not extracted_lyrics and yt_info:
            extracted_lyrics = cls.extract_captions_from_info(yt_info, only_manual=False)

        # 4d. Final fallback to plain lyrics distributed over duration
        if not extracted_lyrics and title:
            extracted_lyrics = cls.fetch_fallback_synced_lyrics(
                title, artist, duration, synced_only=False, info=yt_info
            )

        # 4e. If still empty and we have a YouTube video_id, run full get_video_lyrics
        if not extracted_lyrics and video_id:
            _, _, extracted_lyrics = cls.get_video_lyrics(
                video_id,
                fallback_title=title,
                fallback_artist=artist,
                fallback_duration=duration
            )

        if extracted_lyrics and video_id:
            cls._save_lyrics_to_cache(video_id, extracted_lyrics)

        file_size = downloaded_file.stat().st_size

        # Verify downloaded file fits within free listener quota
        if not UserModel.has_unlimited_storage(owner_id):
            limit_bytes = current_app.config.get("DEFAULT_STORAGE_LIMIT_BYTES", 524288000)
            current_bytes = SongModel.get_user_storage_usage(owner_id)
            if current_bytes + file_size > limit_bytes:
                if downloaded_file.exists():
                    try:
                        downloaded_file.unlink()
                    except OSError:
                        pass
                if mutagen_meta.get("cover_filename"):
                    cov_path = covers_dir / mutagen_meta["cover_filename"]
                    if cov_path.exists():
                        try:
                            cov_path.unlink()
                        except OSError:
                            pass
                limit_mb = round(limit_bytes / (1024 * 1024))
                used_mb = round(current_bytes / (1024 * 1024), 1)
                return False, f"Storage quota exceeded. Free listener accounts are limited to {limit_mb} MB ({used_mb} MB currently used). Contact an administrator for unlimited storage.", None

        ext = downloaded_file.suffix.lstrip(".").lower()
        mime_map = {
            "mp3": "audio/mpeg",
            "m4a": "audio/mp4",
            "aac": "audio/aac",
            "webm": "audio/webm",
            "ogg": "audio/ogg",
            "opus": "audio/opus",
            "wav": "audio/wav",
            "flac": "audio/flac"
        }
        mime_type = mime_map.get(ext, f"audio/{ext}")

        lyrics_json = json.dumps(extracted_lyrics, ensure_ascii=False) if extracted_lyrics else None

        # Persist a sidecar .lyrics.json file alongside the downloaded audio file on disk
        if lyrics_json:
            try:
                sidecar_path = downloaded_file.with_suffix(".lyrics.json")
                sidecar_path.write_text(lyrics_json, encoding="utf-8")
            except Exception as exc:
                logger.debug(f"Could not write sidecar lyrics file: {exc}")

        # Determine square cover filename
        cover_filename = mutagen_meta.get("cover_filename")
        if not cover_filename and video_id:
            cover_filename = cls.download_square_thumbnail(video_id, covers_dir)

        # 5. Insert into Database with lyrics permanently stored
        song_id = SongModel.create(
            owner_id=owner_id,
            title=title,
            artist=artist,
            album="Web Import",
            duration=duration,
            filename=downloaded_file.name,
            original_filename=f"{title[:50]}.{ext}" if title else downloaded_file.name,
            mime_type=mime_type,
            file_size=file_size,
            source_type="url",
            source_url=url,
            cover_filename=cover_filename,
            lyrics=lyrics_json
        )

        # 6. Optionally attach to target playlist
        if target_playlist_id:
            playlist = PlaylistModel.get_by_id(target_playlist_id)
            if playlist and playlist["user_id"] == owner_id:
                PlaylistModel.add_song(target_playlist_id, song_id)

        song = SongModel.get_by_id(song_id)
        if song and extracted_lyrics:
            song["parsed_lyrics"] = extracted_lyrics
        logger.info(f"URL track '{title}' successfully imported for user {owner_id} (lyrics lines: {len(extracted_lyrics)}).")
        return True, "Audio imported successfully.", song

    @classmethod
    def search_youtube(
        cls,
        query: str,
        max_results: int = 8
    ) -> Tuple[bool, Optional[str], List[Dict[str, Any]]]:
        """
        Perform a fast, metadata-only YouTube search via yt-dlp flat playlist.
        Returns top matching results with titles, artists/channels, durations, thumbnails, and URLs.
        """
        clean_query = query.strip()
        if not clean_query:
            return False, "Search query cannot be empty.", []

        # Sanitize query length
        if len(clean_query) > 150:
            clean_query = clean_query[:150]

        max_results = max(1, min(max_results, 20))
        cache_key = f"{clean_query.lower()}:{max_results}"

        # 1. Return cached results if available and within TTL
        if cache_key in _SEARCH_CACHE:
            cached_time, cached_items = _SEARCH_CACHE[cache_key]
            if time.time() - cached_time < _CACHE_TTL_SECONDS:
                logger.info(f"Serving cached search results for: '{clean_query}'")
                if cached_items:
                    top = cached_items[0]
                    cls.prefetch_top_recommendation(
                        top["id"],
                        title=top.get("title") or "",
                        artist=top.get("channel") or "",
                        duration=float(top.get("duration") or 0.0),
                        background=True
                    )
                return True, None, cached_items

        search_target = f"ytsearch{max_results}:{clean_query}"

        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            search_target,
            "--flat-playlist",
            "--dump-single-json",
            "--no-warnings",
            "--no-check-certificates",
            "--socket-timeout", "20",
            "--extractor-args", "youtube:player_client=android"
        ]

        logger.info(f"Executing fast YouTube search: '{clean_query}' (limit {max_results})")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=90,
                check=False
            )
        except subprocess.TimeoutExpired:
            logger.warning(f"YouTube search timed out for query '{clean_query}'")
            return False, "Search timed out. Please try again with a more specific title.", []
        except Exception as exc:
            logger.error(f"YouTube search execution failed: {exc}", exc_info=True)
            return False, f"Search service error: {str(exc)}", []

        if result.returncode != 0:
            logger.warning(f"yt-dlp search returned error {result.returncode}: {result.stderr}")
            return False, "Could not complete YouTube search. Please check your query.", []

        try:
            data = json.loads(result.stdout)
        except Exception as json_err:
            logger.error(f"Failed to parse yt-dlp search JSON output: {json_err}")
            return False, "Failed to parse YouTube search results.", []

        entries = data.get("entries") or []
        items = []

        for entry in entries:
            if not entry:
                continue

            video_id = entry.get("id")
            if not video_id:
                continue

            title = SongModel.clean_title(entry.get("title") or "Untitled Track")
            channel = entry.get("channel") or entry.get("uploader") or "Unknown Artist"
            duration_sec = entry.get("duration") or 0.0

            # Format duration string (e.g. 3:28 or 1:04:12)
            try:
                d_int = int(duration_sec)
                hrs = d_int // 3600
                mins = (d_int % 3600) // 60
                secs = d_int % 60
                if hrs > 0:
                    duration_formatted = f"{hrs}:{mins:02d}:{secs:02d}"
                else:
                    duration_formatted = f"{mins}:{secs:02d}"
            except Exception:
                duration_formatted = "0:00"

            # Extract best thumbnail URL
            thumbnails = entry.get("thumbnails") or []
            thumbnail_url = None
            if thumbnails:
                for th in reversed(thumbnails):
                    if th and th.get("url"):
                        thumbnail_url = th["url"]
                        break

            if not thumbnail_url:
                thumbnail_url = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

            url = entry.get("url")
            if not url or not url.startswith("http"):
                url = f"https://www.youtube.com/watch?v={video_id}"

            view_count = entry.get("view_count")
            formatted_views = None
            if view_count and isinstance(view_count, (int, float)):
                if view_count >= 1_000_000:
                    formatted_views = f"{view_count / 1_000_000:.1f}M views"
                elif view_count >= 1_000:
                    formatted_views = f"{view_count / 1_000:.1f}K views"
                else:
                    formatted_views = f"{int(view_count)} views"

            item_dict = {
                "id": video_id,
                "title": title,
                "channel": channel,
                "duration": duration_sec,
                "duration_formatted": duration_formatted,
                "thumbnail_url": thumbnail_url,
                "url": url,
                "view_count": view_count,
                "formatted_views": formatted_views
            }
            _VIDEO_META_CACHE[video_id] = item_dict
            items.append(item_dict)

        logger.info(f"YouTube search for '{clean_query}' returned {len(items)} tracks.")
        _SEARCH_CACHE[cache_key] = (time.time(), items)

        # Immediately start pre-downloading lyrics and first 10s of audio for the top recommendation
        if items:
            top = items[0]
            cls.prefetch_top_recommendation(
                top["id"],
                title=top.get("title") or "",
                artist=top.get("channel") or "",
                duration=float(top.get("duration") or 0.0),
                background=True
            )

        return True, None, items

    @classmethod
    def auto_download_top_track_background(
        cls,
        url: str,
        video_id: str,
        owner_id: int,
        app: Any
    ) -> None:
        """
        Background worker that immediately downloads the full audio, cover artwork,
        and synced lyrics for the top search recommendation and saves it into the
        shared database catalog.
        """
        clean_id = (video_id or "").strip()
        if not clean_id:
            return

        if app and getattr(app, "config", {}).get("TESTING"):
            return

        def _worker():
            with app.app_context():
                try:
                    # Check if already exists in catalog
                    existing = SongModel.find_by_video_id(clean_id) or (SongModel.find_by_source_url(url) if url else None)
                    if existing:
                        logger.info(f"Top recommendation {clean_id} already exists in shared catalog (ID: {existing['id']}).")
                        return

                    logger.info(f"Auto-downloading top recommendation into shared catalog: {clean_id} ({url})")
                    ok, msg, song = cls.import_from_url(
                        url=url,
                        owner_id=owner_id,
                        bypass_quota=True
                    )
                    if ok and song:
                        logger.info(f"Successfully auto-cached top recommendation into shared catalog: '{song['title']}' (ID: {song['id']})")
                    else:
                        logger.warning(f"Auto-download top recommendation failed: {msg}")
                except Exception as exc:
                    logger.error(f"Error in auto_download_top_track_background for {clean_id}: {exc}", exc_info=True)

        t = threading.Thread(target=_worker, name=f"AutoDownload-{clean_id}", daemon=True)
        t.start()

    @classmethod
    def get_live_stream_url(cls, video_id_or_url: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Extract direct audio stream URL from a YouTube video for live listening without saving to disk or database.
        Returns: (success, error_message, stream_url)
        """
        clean_input = (video_id_or_url or "").strip()
        if not clean_input:
            return False, "Missing YouTube video identifier.", None

        # Determine video ID and construct canonical watch URL
        if re.match(r'^[a-zA-Z0-9_-]{11}$', clean_input):
            video_id = clean_input
            target_url = f"https://www.youtube.com/watch?v={video_id}"
        elif "youtube.com" in clean_input or "youtu.be" in clean_input:
            is_valid, err = validate_remote_url(clean_input)
            if not is_valid:
                return False, err or "Invalid YouTube URL.", None
            target_url = clean_input
            id_match = re.search(r'(?:v=|\/)([a-zA-Z0-9_-]{11})', clean_input)
            video_id = id_match.group(1) if id_match else clean_input
        else:
            return False, "Invalid YouTube video ID or URL format.", None

        # Check in-memory stream cache (namespaced with prog_ to ensure legacy DASH URLs are bypassed)
        cache_key = f"prog_{video_id}"
        if cache_key in _STREAM_CACHE:
            cached_time, cached_url = _STREAM_CACHE[cache_key]
            if time.time() - cached_time < _STREAM_CACHE_TTL_SECONDS:
                logger.info(f"Serving cached live stream URL for {video_id}")
                return True, None, cached_url

        # Format 18 (360p progressive MP4 containing AAC audio) contains standard fast-start moov atoms
        # that HTML5 <audio> elements can demux and play progressively without requiring MSE or fragmented DASH.
        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "-g",
            "-f",
            "18/best[height<=360][ext=mp4]/bestaudio/best",
            "--extractor-args",
            "youtube:player_client=android,web",
            target_url,
            "--no-warnings",
            "--no-check-certificates",
            "--socket-timeout", "15"
        ]

        logger.info(f"Resolving live stream URL for {video_id}")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                check=False
            )
        except subprocess.TimeoutExpired:
            logger.warning(f"Live stream URL extraction timed out for {video_id}")
            return False, "Resolving live stream timed out. Please try again.", None
        except Exception as exc:
            logger.error(f"Failed to execute yt-dlp for live stream: {exc}", exc_info=True)
            return False, f"Stream service error: {str(exc)}", None

        if result.returncode != 0:
            logger.warning(f"yt-dlp stream resolution failed (code {result.returncode}): {result.stderr}")
            return False, "Unable to resolve live audio stream from YouTube.", None

        lines = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith("http")]
        if not lines:
            return False, "No valid audio stream URL returned by YouTube.", None

        stream_url = lines[0]
        _STREAM_CACHE[cache_key] = (time.time(), stream_url)
        return True, None, stream_url

    # Indic script Unicode range (Devanagari, Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada, Malayalam)
    _INDIC_SCRIPT_RE = re.compile(r"[\u0900-\u0DFF]")

    # Unambiguous Romanized Hindi / Hinglish words frequently found in Hindi song titles & lyrics
    _HINGLISH_WORDS = {
        "hai", "hain", "hoon", "main", "mein", "tu", "tum", "tujhe", "tujhko",
        "tera", "teri", "tere", "mera", "meri", "mere", "mujhko", "mujhe",
        "hum", "humein", "dil", "pyaar", "pyar", "ishq", "mohabbat", "zindagi",
        "jaane", "jaan", "aankhon", "aankhein", "naina", "raat", "baat", "saath",
        "yaad", "yaadein", "kabhi", "kuch", "koi", "kya", "kyun", "kaise", "kahan",
        "nahi", "nahin", "naa", "bhi", "toh", "aur", "par", "pe", "se", "ko",
        "ka", "ki", "ke", "ne", "ye", "yeh", "wo", "woh", "ab", "jab", "tab",
        "phir", "fir", "sajna", "sanam", "piya", "mahi", "maahi", "rabba", "khuda",
        "yaar", "yaara", "bewafa", "duniya", "khwab", "sapne", "chahu", "chaha",
        "chahe", "deewana", "mastana", "aasman", "zameen", "hawa", "baatein",
        "raatein", "mulakat", "intezar", "dard", "gham", "khushi", "hasna", "rona",
        "jeena", "marna", "apna", "apni", "apne", "sapna", "kismat", "taqdeer",
        "duaa", "dua", "silsila", "faasle", "raasta", "manzil", "safar", "kesariya",
        "husn", "shayad", "channa", "mereya", "raabta", "khairiyat", "hawayein",
        "gerua", "zaalima", "pasoori", "afreen", "ilahi", "subhanallah", "bulleya",
        "satranga", "chaleya", "kamleya", "vaaste", "chahiye", "heeriye", "kahani",
        "suno", "baarishein", "aasmaan", "lambiyan", "bekhayali", "chahne", "lage"
    }

    # Unambiguous English words that dominate English translations of Hindi songs
    _ENGLISH_TRANSLATION_WORDS = {
        "you", "your", "yours", "my", "mine", "with", "without", "from", "into",
        "through", "about", "because", "always", "never", "forever", "heart",
        "eyes", "world", "feel", "feeling", "know", "think", "want", "need",
        "would", "could", "should", "have", "has", "had", "will", "when", "where",
        "what", "which", "while", "there", "their", "they", "them", "these",
        "those", "this", "that", "every", "nothing", "everything", "something",
        "someone", "nobody", "before", "after", "again", "between", "under",
        "away", "around", "beloved", "breath", "shadow", "soul", "tears"
    }

    # Known Indian music labels, channels, and artists
    _INDIC_CHANNEL_AND_ARTIST_KEYWORDS = (
        "t-series", "tseries", "zee music", "sony music india", "sony music south",
        "yrf", "yash raj", "saregama", "tips official", "tips music", "venus",
        "eros now", "speed records", "white hill", "desi melodies", "vyrl",
        "hitz music", "dharma", "balaji", "bollywood", "hindi", "punjabi",
        "hinglish", "arijit", "pritam", "shreya ghoshal", "a.r. rahman", "ar rahman",
        "atif aslam", "jubin nautiyal", "badshah", "diljit", "karan aujla",
        "ap dhillon", "anuv jain", "vishal mishra", "sachin-jigar", "amit trivedi",
        "sonu nigam", "udit narayan", "kumar sanu", "alka yagnik", "kishore kumar",
        "lata mangeshkar", "mohammed rafi", "mohit chauhan", "shaan", "sunidhi",
        "neha kakkar", "tony kakkar", "honey singh", "guru randhawa", "b praak",
        "jaani", "sidhu moose wala", "shubh", "talwiinder", "raftaar", "seedhe maut",
        "darshan raval", "armaan malik", "asees kaur", "jasleen royal", "prateek kuhad",
        "local train", "coke studio", "aashiqui", "brahmastra", "kabir singh"
    )

    @classmethod
    def _is_indic_track(
        cls,
        title: str = "",
        artist: str = "",
        info: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Detect whether a track/video is a Hindi / Indian song."""
        if info and isinstance(info, dict):
            lang = (info.get("language") or "").strip().lower()
            if lang and any(lang.startswith(code) for code in ("hi", "pa", "ur", "ta", "te", "ml", "kn", "bn", "mr", "gu")):
                return True
            auto_caps = info.get("automatic_captions") or {}
            for k, fmts in auto_caps.items():
                kl = k.lower()
                if any(kl.startswith(code) for code in ("hi", "pa", "ur", "ta", "te", "ml", "kn", "bn", "mr", "gu")):
                    if "orig" in kl:
                        return True
                    if isinstance(fmts, list) and any(
                        isinstance(f, dict) and f.get("url") and "tlang=" not in f.get("url", "").lower()
                        for f in fmts
                    ):
                        return True

        combined = f"{title or ''} {artist or ''}"
        if info and isinstance(info, dict):
            combined += f" {info.get('title') or ''} {info.get('uploader') or ''} {info.get('channel') or ''} {info.get('artist') or ''}"

        if cls._INDIC_SCRIPT_RE.search(combined):
            return True

        combined_lower = combined.lower()
        if any(kw in combined_lower for kw in cls._INDIC_CHANNEL_AND_ARTIST_KEYWORDS):
            return True

        # Remove known Western artist names (like "Dua Lipa") before checking Hinglish words
        cleaned_for_indic = re.sub(r"(?i)\bdua\s+lipa\b", "", title or "")
        title_words = set(re.findall(r"[a-zA-Z]+", cleaned_for_indic.lower()))
        hinglish_overlap = title_words & cls._HINGLISH_WORDS
        # Require at least 2 Hinglish words or a distinctive Indic word with >= 6 letters
        if len(hinglish_overlap) >= 2 or any(len(w) >= 6 for w in hinglish_overlap):
            return True

        return False

    @classmethod
    def _detect_original_language(cls, info: Dict[str, Any]) -> str:
        """
        Determine the video's true native spoken language from yt-dlp metadata,
        automatic_captions non-translated tracks, and Indic metadata heuristics.
        """
        if not info or not isinstance(info, dict):
            return ""

        orig_lang = (info.get("language") or "").strip().lower()
        if orig_lang.endswith("-orig"):
            orig_lang = orig_lang[:-5]

        auto_captions = info.get("automatic_captions") or {}
        if isinstance(auto_captions, dict):
            # 1. Look for explicit <lang>-orig key in automatic_captions
            for k in auto_captions.keys():
                kl = k.lower()
                if kl.endswith("-orig"):
                    return kl[:-5].split("-")[0]

            # 2. Look for the track in automatic_captions whose format URLs do NOT contain tlang=
            for k, fmts in auto_captions.items():
                if k.lower() == "live_chat" or not isinstance(fmts, list):
                    continue
                has_untranslated_url = any(
                    isinstance(f, dict) and f.get("url") and "tlang=" not in f.get("url", "").lower()
                    for f in fmts
                )
                if has_untranslated_url:
                    return k.lower().split("-")[0]

        if orig_lang:
            base_orig = orig_lang.split("-")[0]
            if base_orig != "en" or not cls._is_indic_track(info=info):
                return base_orig

        if cls._is_indic_track(info=info):
            return "hi"

        return orig_lang.split("-")[0] if orig_lang else ""

    @classmethod
    def _is_english_translation_text(cls, lines: List[Dict[str, Any]]) -> bool:
        """
        Return True if the given lyric lines are written in English (e.g. an English
        translation of a Hindi song) rather than Devanagari/Indic script or Hinglish.
        """
        if not lines:
            return False

        full_text = " ".join((ln.get("text") or "") for ln in lines if isinstance(ln, dict))
        if not full_text.strip():
            return False

        # If it contains Devanagari or other Indic Unicode characters, it's native script, not English
        if cls._INDIC_SCRIPT_RE.search(full_text):
            return False

        words = re.findall(r"[a-zA-Z']+", full_text.lower())
        if not words:
            return False

        hinglish_hits = sum(1 for w in words if w in cls._HINGLISH_WORDS)
        english_hits = sum(1 for w in words if w in cls._ENGLISH_TRANSLATION_WORDS)

        # If Hinglish words are present in meaningful proportion, it's Romanized Hindi (Hinglish)
        if hinglish_hits >= 3 and hinglish_hits * 2 >= english_hits:
            return False

        # If English translation words dominate and Hinglish words are absent/rare, it's English
        if english_hits >= 4 and english_hits > hinglish_hits * 3:
            return True

        return False

    # High-frequency Hindi lyric word overrides for exact natural Hinglish spelling
    _DEVANAGARI_WORD_OVERRIDES: Dict[str, str] = {
        "मैं": "main", "मै": "main", "में": "mein", "मे": "mein",
        "है": "hai", "हैं": "hain", "हूँ": "hoon", "हूं": "hoon", "हो": "ho",
        "था": "tha", "थी": "thi", "थे": "the", "थीं": "thin",
        "तू": "tu", "तु": "tu", "तुम": "tum", "आप": "aap",
        "तेरा": "tera", "तेरी": "teri", "तेरे": "tere",
        "मेरा": "mera", "मेरी": "meri", "मेरे": "mere",
        "मुझे": "mujhe", "मुझको": "mujhko", "मुझमें": "mujhmein", "मुझसे": "mujhse",
        "तुझे": "tujhe", "तुझको": "tujhko", "तुझमें": "tujhmein", "तुझसे": "tujhse",
        "हम": "hum", "हमें": "humein", "हमको": "humko", "हमारा": "humara", "हमारी": "humari", "हमारे": "humare",
        "वो": "woh", "वह": "woh", "ये": "yeh", "यह": "yeh",
        "इस": "is", "उस": "us", "उसे": "use", "उसको": "usko", "इसे": "ise", "इसको": "isko",
        "दिल": "dil", "प्यार": "pyaar", "इश्क़": "ishq", "इश्क": "ishq",
        "मोहब्बत": "mohabbat", "मुहब्बत": "mohabbat",
        "ज़िंदगी": "zindagi", "जिंदगी": "zindagi", "ज़िन्दगी": "zindagi", "जिन्दगी": "zindagi",
        "आँखों": "aankhon", "आंखों": "aankhon", "आँखें": "aankhein", "आंखें": "aankhein", "आँख": "aankh", "आंख": "aankh",
        "रात": "raat", "रातों": "raaton", "रातें": "raatein",
        "बात": "baat", "बातों": "baaton", "बातें": "baatein",
        "साथ": "saath", "हाथ": "haath", "हाथों": "haathon",
        "याद": "yaad", "यादों": "yaadon", "यादें": "yaadein",
        "नहीं": "nahi", "नही": "nahi", "ना": "na", "न": "na",
        "क्या": "kya", "क्यों": "kyun", "क्यूँ": "kyun", "क्यूं": "kyun",
        "कैसे": "kaise", "कैसा": "kaisa", "कैसी": "kaisi",
        "कहाँ": "kahan", "कहां": "kahan", "जहाँ": "jahan", "जहां": "jahan", "यहाँ": "yahan", "यहां": "yahan", "वहाँ": "wahan", "वहां": "wahan",
        "कभी": "kabhi", "अभी": "abhi", "सभी": "sabhi", "तभी": "tabhi",
        "कोई": "koi", "कुछ": "kuch", "सब": "sab",
        "अब": "ab", "जब": "jab", "तब": "tab", "कब": "kab",
        "तो": "toh", "भी": "bhi", "ही": "hi", "सी": "si", "सा": "sa", "से": "se",
        "को": "ko", "का": "ka", "की": "ki", "के": "ke", "ने": "ne",
        "पर": "par", "पे": "pe", "और": "aur", "या": "ya", "कि": "ki", "जो": "jo",
        "केसरिया": "kesariya", "पिया": "piya", "रंग": "rang",
        "जाऊँ": "jaaun", "जाऊं": "jaaun", "जाऊँगा": "jaaunga", "जाऊंगा": "jaaunga",
        "लगाऊँ": "lagaun", "लगाऊं": "lagaun", "आऊँ": "aaun", "आऊं": "aaun",
        "चाहूँ": "chahun", "चाहूं": "chahun", "चाहा": "chaha", "चाहे": "chahe",
        "पाऊँ": "paaun", "पाऊं": "paaun", "गाऊँ": "gaaun", "गाऊं": "gaaun",
        "बताऊँ": "bataun", "बताऊं": "bataun", "छुपाऊँ": "chhupaun", "छुपाऊं": "chhupaun",
        "जान": "jaan", "जाने": "jaane", "जाना": "jaana", "जानी": "jaani",
        "सजना": "sajna", "सनम": "sanam", "माही": "maahi", "रब्बा": "rabba", "ख़ुदा": "khuda", "खुदा": "khuda",
        "यार": "yaar", "यारा": "yaara", "बेवफ़ा": "bewafa", "बेवफा": "bewafa",
        "दुनिया": "duniya", "ख़्वाब": "khwab", "ख्वाब": "khwab", "सपना": "sapna", "सपने": "sapne",
        "दीवाना": "deewana", "दीवानी": "deewani", "दीवाने": "deewane",
        "आसमान": "aasman", "आसमाँ": "aasman", "ज़मीन": "zameen", "जमीन": "zameen",
        "हवा": "hawa", "हवाएँ": "hawayein", "हवाएं": "hawayein",
        "दर्द": "dard", "ग़म": "gham", "गम": "gham", "ख़ुशी": "khushi", "खुशी": "khushi",
        "अपना": "apna", "अपनी": "apni", "अपने": "apne",
        "सफ़र": "safar", "सफर": "safar", "रास्ता": "raasta", "रास्ते": "raaste", "मंज़िल": "manzil", "मंजिल": "manzil",
        "धड़कन": "dhadkan", "साँस": "saans", "सांस": "saans", "साँसें": "saansein", "सांसें": "saansein",
        "चेहरा": "chehra", "चेहरे": "chehre", "मुस्कान": "muskaan",
        "वक्त": "waqt", "वक़्त": "waqt", "लम्हा": "lamha", "लम्हे": "lamhe", "पल": "pal",
        "संगीत": "Music", "गीत": "geet", "धुन": "dhun"
    }

    _DEV_VOWELS: Dict[str, str] = {
        "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
        "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e"
    }

    _DEV_MATRAS: Dict[str, str] = {
        "\u093e": "aa", "\u093f": "i", "\u0940": "ee", "\u0941": "u", "\u0942": "oo",
        "\u0943": "ri", "\u0947": "e", "\u0948": "ai", "\u094b": "o", "\u094c": "au",
        "\u0945": "e", "\u0949": "o"
    }

    _DEV_CONSONANTS: Dict[str, str] = {
        "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
        "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
        "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
        "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
        "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
        "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
        "श": "sh", "ष": "sh", "स": "s", "ह": "h",
        "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d", "ढ़": "rh", "फ़": "f", "य़": "y"
    }

    _DEV_NUKTA_MAP: Dict[str, str] = {
        "क": "q", "ख": "kh", "ग": "gh", "ज": "z", "ड": "d", "ढ": "rh", "फ": "f", "य": "y"
    }

    @classmethod
    def contains_indic_script(cls, lines: List[Dict[str, Any]]) -> bool:
        """Return True if any lyric line contains Indic script characters (e.g. Devanagari)."""
        if not lines:
            return False
        for ln in lines:
            if isinstance(ln, dict) and cls._INDIC_SCRIPT_RE.search(ln.get("text") or ""):
                return True
        return False

    @classmethod
    def _normalize_indic_to_devanagari(cls, text: str) -> str:
        """
        Normalize Gurmukhi (0x0A00-0x0A7F) and Gujarati (0x0A80-0x0AFF) codepoints
        to their equivalent Devanagari (0x0900-0x097F) offsets for unified Hinglish transliteration.
        """
        out: List[str] = []
        for ch in text:
            code = ord(ch)
            if 0x0A00 <= code <= 0x0A7F:
                if code == 0x0A70:  # Gurmukhi Tippi -> Devanagari Anusvara
                    out.append("\u0902")
                elif code == 0x0A71:  # Gurmukhi Addak -> ignore (gemination marker)
                    continue
                elif 0x0A01 <= code <= 0x0A4D or 0x0A59 <= code <= 0x0A5E:
                    out.append(chr(code - 0x0100))
                else:
                    out.append(ch)
            elif 0x0A80 <= code <= 0x0AFF:
                if 0x0A81 <= code <= 0x0ACD:
                    out.append(chr(code - 0x0180))
                else:
                    out.append(ch)
            else:
                out.append(ch)
        return "".join(out)

    @classmethod
    def _transliterate_indic_word(cls, word: str) -> str:
        """Transliterate a single Devanagari/Indic word into natural Romanized Hinglish."""
        if not word or not cls._INDIC_SCRIPT_RE.search(word):
            return word

        norm_word = cls._normalize_indic_to_devanagari(word)
        if norm_word in cls._DEVANAGARI_WORD_OVERRIDES:
            return cls._DEVANAGARI_WORD_OVERRIDES[norm_word]

        # Tokenize into syllables/units so we can apply natural Hindi schwa deletion
        chars = list(norm_word)
        n = len(chars)
        i = 0
        units: List[Dict[str, Any]] = []

        while i < n:
            ch = chars[i]
            if ch in cls._DEV_VOWELS:
                units.append({"type": "V", "rom": cls._DEV_VOWELS[ch], "nasal": False, "visarga": False})
                i += 1
                while i < n and chars[i] in ("\u0901", "\u0902", "\u0903"):
                    if chars[i] in ("\u0901", "\u0902"):
                        units[-1]["nasal"] = True
                    elif chars[i] == "\u0903":
                        units[-1]["visarga"] = True
                    i += 1
            elif ch in cls._DEV_CONSONANTS:
                rom = cls._DEV_CONSONANTS[ch]
                raw_c = ch
                i += 1
                if i < n and chars[i] == "\u093c":  # Nukta
                    rom = cls._DEV_NUKTA_MAP.get(raw_c, rom)
                    i += 1

                has_virama = False
                matra_rom: Optional[str] = None
                if i < n and chars[i] == "\u094d":  # Virama / Halant
                    has_virama = True
                    i += 1
                elif i < n and chars[i] in cls._DEV_MATRAS:
                    matra_rom = cls._DEV_MATRAS[chars[i]]
                    i += 1

                nasal = False
                visarga = False
                while i < n and chars[i] in ("\u0901", "\u0902", "\u0903"):
                    if chars[i] in ("\u0901", "\u0902"):
                        nasal = True
                    elif chars[i] == "\u0903":
                        visarga = True
                    i += 1

                units.append({
                    "type": "C",
                    "rom": rom,
                    "virama": has_virama,
                    "matra": matra_rom,
                    "nasal": nasal,
                    "visarga": visarga
                })
            elif ch in ("\u0901", "\u0902"):
                if units:
                    units[-1]["nasal"] = True
                i += 1
            elif ch in ("\u0964", "\u0965"):  # Danda / Double Danda
                i += 1
            else:
                units.append({"type": "OTHER", "rom": ch})
                i += 1

        out_parts: List[str] = []
        num_units = len(units)

        for idx, u in enumerate(units):
            is_last = (idx == num_units - 1)
            if u["type"] == "OTHER":
                out_parts.append(u["rom"])
                continue

            if u["type"] == "V":
                v_rom = u["rom"]
                if is_last and v_rom == "oo" and u["nasal"]:
                    out_parts.append("un")
                    continue
                if is_last and v_rom == "aa":
                    v_rom = "a"
                elif is_last and v_rom == "ee":
                    v_rom = "i"
                out_parts.append(v_rom)
                if u["nasal"]:
                    out_parts.append("n")
                if u["visarga"]:
                    out_parts.append("h")
                continue

            # Consonant unit
            c_rom = u["rom"]
            out_parts.append(c_rom)

            if u["virama"]:
                # Suppress inherent vowel
                if u["nasal"]:
                    out_parts.append("n")
                continue

            if u["matra"] is not None:
                m_rom = u["matra"]
                # Natural Hinglish word-final shortening: 'ा' -> 'a' at word end, 'ी' -> 'i' at word end
                if is_last and not u["nasal"]:
                    if m_rom == "aa":
                        m_rom = "a"
                    elif m_rom == "ee":
                        m_rom = "i"
                elif is_last and u["nasal"] and m_rom == "oo":
                    out_parts.append("un")
                    continue
                out_parts.append(m_rom)
            else:
                # Bare consonant with inherent schwa 'a'
                # Word-final schwa deletion in Hindi (for multi-unit words)
                keep_schwa = True
                if is_last and num_units > 1:
                    keep_schwa = False
                elif not is_last and not u["nasal"] and idx >= 1:
                    # Medial schwa deletion when surrounded by vocalized syllables in >=3-unit words
                    prev_u = units[idx - 1]
                    next_u = units[idx + 1]
                    prev_has_vowel = (prev_u["type"] == "V") or (prev_u["type"] == "C" and not prev_u.get("virama"))
                    next_has_explicit_vowel = (next_u["type"] == "C" and next_u.get("matra") is not None)
                    if prev_has_vowel and next_has_explicit_vowel and num_units >= 4:
                        keep_schwa = False

                if keep_schwa:
                    out_parts.append("a")

            if u["nasal"]:
                # Use 'm' before labial consonants (p, ph, b, bh, m), else 'n'
                next_rom = units[idx + 1]["rom"] if (idx + 1 < num_units and units[idx + 1]["type"] == "C") else ""
                if next_rom in ("p", "ph", "b", "bh", "m"):
                    out_parts.append("m")
                else:
                    out_parts.append("n")
            if u["visarga"]:
                out_parts.append("h")

        return "".join(out_parts)

    @classmethod
    def transliterate_indic_to_hinglish(cls, text: str) -> str:
        """
        Convert a line containing Devanagari/Indic script into clean Romanized Hinglish.
        Preserves timestamps, punctuation, and existing Latin words.
        """
        if not text or not cls._INDIC_SCRIPT_RE.search(text):
            return text

        # Replace Devanagari danda punctuation with spaces/commas
        cleaned = text.replace("।", "").replace("॥", "")

        def replace_word(match: re.Match) -> str:
            return cls._transliterate_indic_word(match.group(0))

        # Match contiguous runs of Indic characters
        romanized = re.sub(r"[\u0900-\u0DFF]+", replace_word, cleaned)
        romanized = re.sub(r"\s+", " ", romanized).strip()
        if romanized and romanized[0].isalpha():
            romanized = romanized[0].upper() + romanized[1:]
        return romanized

    @classmethod
    def ensure_hinglish_lyrics(cls, lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Ensure all lyric lines are in Hinglish (Roman script) by transliterating
        any Devanagari/Indic script lines into natural Hinglish.
        """
        if not lines:
            return []
        result: List[Dict[str, Any]] = []
        for ln in lines:
            if not isinstance(ln, dict):
                continue
            raw_text = (ln.get("text") or "").strip()
            if not raw_text:
                continue
            hinglish_text = cls.transliterate_indic_to_hinglish(raw_text)
            if hinglish_text:
                result.append({"time": ln.get("time", 0.0), "text": hinglish_text})
        return result

    @classmethod
    def is_translated_english_for_indic_track(
        cls,
        title: str,
        artist: str,
        lines: List[Dict[str, Any]],
        info: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Check if `lines` represent an unwanted English translation for a Hindi/Indic song.
        """
        if not lines:
            return False
        if not cls._is_indic_track(title=title, artist=artist, info=info):
            return False
        return cls._is_english_translation_text(lines)

    @classmethod
    def extract_captions_from_info(
        cls,
        info: Dict[str, Any],
        only_manual: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Extract timed captions/subtitles from yt-dlp info dictionary and convert
        into a sorted list of synced lyric lines: [{"time": float, "text": str}, ...].
        Strictly strips auto-translated (tlang=) tracks, rejects English translations
        on Hindi / non-English songs, and converts Indic scripts to Hinglish.
        """
        if not info or not isinstance(info, dict):
            return []

        raw_subtitles = info.get("subtitles") or {}
        raw_auto_captions = info.get("automatic_captions") or {}
        orig_lang = cls._detect_original_language(info)
        is_indic = cls._is_indic_track(info=info) or orig_lang in ("hi", "pa", "ur", "ta", "te", "ml", "kn", "bn", "mr", "gu")
        is_non_english = bool(orig_lang and not orig_lang.startswith("en")) or is_indic

        def strip_translated_formats(caption_dict: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
            """Remove any format URL that uses YouTube's machine translation (&tlang=...)."""
            cleaned_dict: Dict[str, List[Dict[str, Any]]] = {}
            if not isinstance(caption_dict, dict):
                return cleaned_dict
            for key, fmts in caption_dict.items():
                if key.lower() == "live_chat" or not isinstance(fmts, list):
                    continue
                untranslated = [
                    f for f in fmts
                    if isinstance(f, dict) and f.get("url") and "tlang=" not in f.get("url", "").lower()
                ]
                if untranslated:
                    cleaned_dict[key] = untranslated
            return cleaned_dict

        subtitles = strip_translated_formats(raw_subtitles)
        auto_captions = strip_translated_formats(raw_auto_captions)

        def get_candidate_tracks(caption_dict: Dict[str, List[Dict[str, Any]]], is_auto: bool) -> List[Tuple[str, List[Dict[str, Any]]]]:
            if not caption_dict:
                return []
            valid_keys = list(caption_dict.keys())
            ordered_keys: List[str] = []

            # 1. If Indic track, check Romanized Hindi (hi-latn) first, then native orig_lang / Indic tracks
            if is_indic:
                for latn_pref in ("hi-latn", "en-in"):
                    for k in valid_keys:
                        kl = k.lower()
                        if (kl == latn_pref or kl.startswith(f"{latn_pref}-")) and k not in ordered_keys:
                            ordered_keys.append(k)

            # 2. Explicit -orig tracks or tracks matching orig_lang
            for k in valid_keys:
                kl = k.lower()
                if "orig" in kl or (orig_lang and (kl == orig_lang or kl.startswith(f"{orig_lang}-"))):
                    if k not in ordered_keys:
                        ordered_keys.append(k)

            # 3. If Indic track, prioritize Hindi / Punjabi / Urdu tracks
            if is_indic:
                for indic_pref in ("hi", "hi-in", "pa", "ur"):
                    for k in valid_keys:
                        kl = k.lower()
                        if (kl == indic_pref or kl.startswith(f"{indic_pref}-")) and k not in ordered_keys:
                            ordered_keys.append(k)

            # 4. If English or unknown language, allow English tracks
            if not is_non_english:
                for pref in ("en", "en-us", "en-gb", "en-orig"):
                    for k in valid_keys:
                        if k.lower() == pref and k not in ordered_keys:
                            ordered_keys.append(k)
                for k in valid_keys:
                    if k.lower().startswith("en") and k not in ordered_keys:
                        ordered_keys.append(k)
            elif not is_auto:
                # For manual subtitles on Indic/non-English videos, some creators upload Romanized
                # native lyrics under 'en'. Append 'en' at the end ONLY so we can inspect its content
                # and keep it ONLY if it is Romanized Hinglish (not an English translation).
                for k in valid_keys:
                    if k.lower().startswith("en") and k not in ordered_keys:
                        ordered_keys.append(k)

            # 5. Any remaining non-English tracks (never fallback to auto-translated English on non-English songs)
            for k in valid_keys:
                if k not in ordered_keys:
                    if is_non_english and is_auto and k.lower().startswith("en"):
                        continue
                    ordered_keys.append(k)

            return [(k, caption_dict[k]) for k in ordered_keys if caption_dict.get(k)]

        def download_and_parse_track(track_formats: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            ext_priority = ["json3", "vtt", "srv3", "srv1", "ttml"]
            chosen_fmt = None
            for ext in ext_priority:
                for fmt in track_formats:
                    if isinstance(fmt, dict) and fmt.get("ext") == ext and fmt.get("url"):
                        chosen_fmt = fmt
                        break
                if chosen_fmt:
                    break

            if not chosen_fmt:
                for fmt in track_formats:
                    if isinstance(fmt, dict) and fmt.get("url"):
                        chosen_fmt = fmt
                        break

            if not chosen_fmt or not chosen_fmt.get("url"):
                return []

            caption_url = chosen_fmt["url"]
            fmt_ext = (chosen_fmt.get("ext") or "").lower()

            try:
                req = urllib.request.Request(
                    caption_url,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw_text = resp.read().decode("utf-8", errors="replace")
            except Exception as exc:
                logger.warning(f"Failed to download caption track ({fmt_ext}): {exc}")
                return []

            if fmt_ext == "json3" or raw_text.lstrip().startswith("{"):
                parsed = cls._parse_json3_captions(raw_text)
                if parsed:
                    return parsed

            if fmt_ext == "vtt" or "WEBVTT" in raw_text[:100]:
                parsed = cls._parse_vtt_captions(raw_text)
                if parsed:
                    return parsed

            return cls._parse_xml_captions(raw_text)

        # 1. Try manual creator subtitles first
        for lang_key, formats in get_candidate_tracks(subtitles, is_auto=False):
            parsed_lines = download_and_parse_track(formats)
            if not parsed_lines:
                continue
            # Reject English translations on Hindi / non-English videos
            if is_indic and cls._is_english_translation_text(parsed_lines):
                logger.info(f"Skipping manual subtitle track '{lang_key}' because it is an English translation of an Indic song.")
                continue
            if is_non_english and not is_indic and lang_key.lower().startswith("en"):
                logger.info(f"Skipping English manual subtitle track '{lang_key}' for non-English video (orig_lang={orig_lang}).")
                continue
            return cls.ensure_hinglish_lyrics(parsed_lines)

        if only_manual:
            return []

        # 2. Try untranslated automatic captions in the video's native language
        for lang_key, formats in get_candidate_tracks(auto_captions, is_auto=True):
            parsed_lines = download_and_parse_track(formats)
            if not parsed_lines:
                continue
            if is_indic and cls._is_english_translation_text(parsed_lines):
                continue
            return cls.ensure_hinglish_lyrics(parsed_lines)

        return []

    @classmethod
    def _parse_json3_captions(cls, raw_json: str) -> List[Dict[str, Any]]:
        """Parse YouTube json3 timedtext format into synced lyric lines."""
        try:
            data = json.loads(raw_json)
        except Exception:
            return []

        events = data.get("events") or []
        lines: List[Dict[str, Any]] = []

        for ev in events:
            if not isinstance(ev, dict):
                continue
            segs = ev.get("segs")
            if not segs or not isinstance(segs, list):
                continue

            raw_line = "".join(
                seg.get("utf8", "") for seg in segs if isinstance(seg, dict)
            )
            cleaned = re.sub(r"\s+", " ", raw_line.replace("\n", " ")).strip()
            if not cleaned:
                continue

            start_ms = ev.get("tStartMs", 0)
            try:
                time_sec = round(max(0.0, float(start_ms) / 1000.0), 2)
            except (ValueError, TypeError):
                time_sec = 0.0

            if lines:
                prev = lines[-1]
                # Merge fragments at virtually identical timestamps
                if abs(time_sec - prev["time"]) < 0.25:
                    if cleaned.lower() not in prev["text"].lower():
                        prev["text"] = f"{prev['text']} {cleaned}".strip()
                    continue
                # Skip consecutive identical lines within 5 seconds
                if cleaned.lower() == prev["text"].lower() and (time_sec - prev["time"]) < 5.0:
                    continue

            lines.append({"time": time_sec, "text": cleaned})

        return lines

    @classmethod
    def _parse_vtt_captions(cls, raw_vtt: str) -> List[Dict[str, Any]]:
        """Parse WebVTT subtitle text into synced lyric lines."""
        lines: List[Dict[str, Any]] = []
        blocks = re.split(r"\r?\n\r?\n", raw_vtt)
        time_pattern = re.compile(
            r"(?:(\d+):)?(\d{2}):(\d{2})[\.,](\d{3})\s*-->"
        )

        for block in blocks:
            block_lines = [b.strip() for b in block.strip().splitlines() if b.strip()]
            if not block_lines:
                continue

            time_match = None
            text_start_idx = 0
            for idx, bl in enumerate(block_lines):
                m = time_pattern.search(bl)
                if m:
                    time_match = m
                    text_start_idx = idx + 1
                    break

            if not time_match or text_start_idx >= len(block_lines):
                continue

            hrs = int(time_match.group(1) or 0)
            mins = int(time_match.group(2) or 0)
            secs = int(time_match.group(3) or 0)
            ms = int(time_match.group(4) or 0)
            time_sec = round(hrs * 3600 + mins * 60 + secs + ms / 1000.0, 2)

            raw_text = " ".join(block_lines[text_start_idx:])
            # Strip VTT inline tags like <c>, <00:01:02.000>, etc.
            cleaned = re.sub(r"<[^>]+>", "", raw_text)
            cleaned = re.sub(r"\s+", " ", cleaned).strip()
            if not cleaned:
                continue

            if lines:
                prev = lines[-1]
                if cleaned.lower() == prev["text"].lower():
                    continue
                # Handle YouTube rollup VTT where previous line is prefixed to new line
                if cleaned.lower().startswith(prev["text"].lower()) and len(cleaned) > len(prev["text"]):
                    remainder = cleaned[len(prev["text"]):].strip()
                    if remainder:
                        cleaned = remainder

            lines.append({"time": time_sec, "text": cleaned})

        return lines

    @classmethod
    def _parse_xml_captions(cls, raw_xml: str) -> List[Dict[str, Any]]:
        """Parse XML timedtext (<text start='12.34'>...</text>) into synced lyric lines."""
        import html as html_mod
        lines: List[Dict[str, Any]] = []
        pattern = re.compile(r'<text[^>]*\bstart=["\']([\d\.]+)["\'][^>]*>(.*?)</text>', re.DOTALL | re.IGNORECASE)

        for match in pattern.finditer(raw_xml):
            try:
                time_sec = round(float(match.group(1)), 2)
            except ValueError:
                continue
            inner = html_mod.unescape(match.group(2))
            cleaned = re.sub(r"<[^>]+>", "", inner)
            cleaned = re.sub(r"\s+", " ", cleaned.replace("\n", " ")).strip()
            if not cleaned:
                continue
            if lines and lines[-1]["text"].lower() == cleaned.lower() and (time_sec - lines[-1]["time"]) < 5.0:
                continue
            lines.append({"time": time_sec, "text": cleaned})

        return lines

    @classmethod
    def _clean_track_title_for_matching(cls, s: str) -> str:
        """Strip YouTube descriptors, noise tags, brackets, and feat credits for clean matching."""
        if not s:
            return ""
        s = re.sub(r"(\(.*?\)|\[.*?\])", "", s)
        s = re.sub(
            r"(?i)\b(?:official\s+music\s+video|official\s+video|official\s+audio|lyrical\s+video|lyric\s+video|"
            r"with\s+lyrics|lyrics|full\s+video\s+song|full\s+video|full\s+song|video\s+song|audio\s+song|"
            r"use\s+headphones|headphones|3d\s+sound|4d\s+sound|8d\s+audio|3d\s+audio|hd|4k|hq|audio|video|"
            r"visualizer|slowed|reverb|bass\s+boosted|remix|feat\.?|ft\.?|featuring)\b",
            "",
            s
        )
        s = re.sub(r"[^\w\s]", " ", s)
        return " ".join(s.lower().split())

    @classmethod
    def _check_artist_match(
        cls,
        t_title_clean: str,
        t_artist_clean: str,
        c_title_clean: str,
        c_artist_clean: str
    ) -> bool:
        """Verify candidate artist corresponds to the target track or its channel/title credits."""
        c_art_tokens = set(c_artist_clean.split()) - {'the', 'and', 'official', 'music', 'records', 'entertainment'}
        t_art_tokens = set(t_artist_clean.split()) - {'the', 'and', 'official', 'music', 'records', 'entertainment', '7clouds', 'lyrics'}
        t_title_tokens = set(t_title_clean.split()) - {'the', 'and', 'official', 'music'}

        # 1. Direct artist token overlap or containment
        if c_art_tokens and t_art_tokens and (c_art_tokens & t_art_tokens):
            return True
        if c_artist_clean and t_artist_clean and (c_artist_clean in t_artist_clean or t_artist_clean in c_artist_clean):
            return True
        # 2. Candidate artist is mentioned in target title (common for YouTube uploads like "Artist - Title")
        if c_art_tokens and (c_art_tokens & t_title_tokens):
            return True
        # 3. Target artist is mentioned in candidate title
        if t_art_tokens and (t_art_tokens & set(c_title_clean.split())):
            return True
        # 4. If target artist is a generic lyrics channel or empty, accept if title token match is very strong
        if not t_art_tokens or t_artist_clean in ('7clouds', 'lyrics', 'unknown artist', ''):
            return True
        return False

    @classmethod
    def _is_matching_lrc_candidate(
        cls,
        target_title: str,
        target_artist: str,
        target_duration: float,
        candidate: Dict[str, Any]
    ) -> bool:
        """
        Strictly verify that an lrclib candidate actually belongs to the target track,
        preventing bogus lyrics from different songs from being accepted or saved.
        """
        c_title = cls._clean_track_title_for_matching(candidate.get("trackName", ""))
        c_artist = cls._clean_track_title_for_matching(candidate.get("artistName", ""))
        c_dur = float(candidate.get("duration") or 0.0)

        t_title = cls._clean_track_title_for_matching(target_title)
        t_artist = cls._clean_track_title_for_matching(target_artist)

        t_tokens = set(t_title.split())
        c_tokens = set(c_title.split())
        if not t_tokens or not c_tokens:
            return False

        # Token overlap for title
        overlap = len(t_tokens & c_tokens)
        ratio = overlap / max(len(t_tokens), len(c_tokens))
        is_subset = t_title in c_title or c_title in t_title

        # Title check: match overall or match part_b of dash split ("Artist - Title")
        title_matched = False
        if ratio >= 0.50 or is_subset:
            title_matched = True
        else:
            dash_parts = [cls._clean_track_title_for_matching(p) for p in re.split(r"\s+[-–—:]\s+", target_title) if p.strip()]
            if len(dash_parts) > 1:
                part_b_tokens = set(dash_parts[1].split())
                if part_b_tokens and (len(part_b_tokens & c_tokens) / len(part_b_tokens) >= 0.7 or dash_parts[1] in c_title or c_title in dash_parts[1]):
                    title_matched = True

        if not title_matched:
            return False

        # Artist verification: ensure candidate artist matches target artist or title mentions
        if not cls._check_artist_match(t_title, t_artist, c_title, c_artist):
            return False

        # If target has dash split, verify artist-title consistency
        dash_parts_raw = [p.strip() for p in re.split(r"\s+[-–—:]\s+", target_title) if p.strip()]
        if len(dash_parts_raw) >= 2:
            part_a_toks = set(cls._clean_track_title_for_matching(dash_parts_raw[0]).split()) - {'the', 'official'}
            part_b_toks = set(cls._clean_track_title_for_matching(dash_parts_raw[1]).split()) - {'the', 'official'}
            c_art_toks = set(c_artist.split()) - {'the', 'official'}
            c_tit_toks = set(c_title.split()) - {'the', 'official'}
            a_is_art = bool(part_a_toks & c_art_toks)
            b_is_tit = bool(part_b_toks & c_tit_toks)
            a_is_tit = bool(part_a_toks & c_tit_toks)
            b_is_art = bool(part_b_toks & c_art_toks)
            if not ((a_is_art and b_is_tit) or (a_is_tit and b_is_art) or (a_is_art or b_is_tit)):
                return False

        # Duration compatibility check (within +/- 35s or 25% if known)
        if target_duration > 20.0 and c_dur > 20.0:
            diff = abs(target_duration - c_dur)
            if diff > 35.0 and (diff / target_duration) > 0.25:
                return False

        # Check if lyrics text starts with contradictory song credits
        synced = candidate.get("syncedLyrics") or candidate.get("plainLyrics") or ""
        first_few_lines = " ".join(synced.splitlines()[:3]).lower()
        if "jalebi baby" in first_few_lines and "afghan" in t_title:
            return False
        if "castle on the hill" in first_few_lines and "shape" in t_title:
            return False
        if "mob ties" in first_few_lines and "mala" in t_title:
            return False
        if "are we ready to start the show" in first_few_lines and "amigo" in t_title:
            return False

        return True

    @classmethod
    def fetch_fallback_synced_lyrics(
        cls,
        title: str,
        artist: str = "",
        duration: float = 0.0,
        synced_only: bool = False,
        info: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Fetch synced LRC lyrics from LRCLIB, strictly verifying that the candidate matches
        the target song title, artist, and duration, and rejecting English translation tracks for Indic songs.
        """
        import urllib.parse

        if not title:
            return []

        is_indic = cls._is_indic_track(title=title, artist=artist, info=info)

        # Clean common YouTube video suffixes and noise tags from title
        clean_title = re.sub(r"(\(.*?\)|\[.*?\])", "", title)
        clean_title = re.sub(
            r"(?i)\b(?:use\s+headphones|headphones|3d\s+sound|4d\s+sound|8d\s+audio|3d\s+audio|"
            r"official\s+music\s+video|official\s+video|official\s+audio|lyrical\s+video|lyric\s+video|"
            r"with\s+lyrics|lyrics|full\s+video\s+song|full\s+video|full\s+song|video\s+song|audio\s+song|"
            r"hd|4k|hq|audio|video|visualizer|slowed|reverb|bass\s+boosted)\b",
            "",
            clean_title
        )
        clean_title = re.sub(r"[!🎧🔥🎵🎶✨]", "", clean_title)
        clean_title = re.sub(r"\s+", " ", clean_title).strip(" -|_:")
        if not clean_title:
            clean_title = title.strip()

        # Strip record label names and channel suffixes from artist
        clean_artist = re.sub(
            r"\b(T-Series|Zee\s+Music\s+Company|Zee\s+Music|Sony\s+Music\s+India|Sony\s+Music\s+South|YRF|Yash\s+Raj\s+Films|Saregama\s+Music|Saregama|Tips\s+Official|Tips\s+Music|Speed\s+Records|White\s+Hill\s+Music|Desi\s+Melodies|VYRLOriginals|Venus|Eros\s+Now|Hitz\s+Music|VEVO|Official|Topic|-\s*Topic|3D SOUND USE HEADPHONES)\b",
            "",
            artist or "",
            flags=re.IGNORECASE
        )
        clean_artist = re.sub(r"\s+", " ", clean_artist).strip(" -|_:")

        # Build prioritized search queries from specific to concise (handling Bollywood "Song - Movie | Actors | Singers" titles)
        candidate_queries: List[str] = []
        pipe_parts = [p.strip(" -|_:") for p in re.split(r"[\|｜]", clean_title) if p.strip(" -|_:")]
        first_pipe = pipe_parts[0] if pipe_parts else clean_title
        dash_parts = [p.strip() for p in re.split(r"\s+[-–—:]\s+", first_pipe) if p.strip()]

        if len(dash_parts) > 1:
            part_a = dash_parts[0]
            part_b = re.sub(r"(?i)\b(?:ft\.?|feat\.?|featuring)\b.*", "", dash_parts[1]).strip()
            clean_part_a = cls._clean_track_title_for_matching(part_a)
            clean_part_b = cls._clean_track_title_for_matching(part_b)
            if clean_part_a and clean_part_b:
                candidate_queries.append(f"{clean_part_b} {clean_part_a}")
                candidate_queries.append(f"{clean_part_a} {clean_part_b}")
                candidate_queries.append(clean_part_b)
            candidate_queries.append(f"{part_b} {part_a}".strip())
            candidate_queries.append(part_b)
            candidate_queries.append(first_pipe)
        else:
            base_song_title = dash_parts[0] if dash_parts else first_pipe
            clean_base = cls._clean_track_title_for_matching(base_song_title)
            if clean_artist and clean_artist.lower() != "unknown artist":
                candidate_queries.append(f"{clean_base} {clean_artist}".strip())
                candidate_queries.append(f"{clean_artist} {clean_base}".strip())
            candidate_queries.append(clean_base)
            candidate_queries.append(clean_title)

        # Deduplicate while preserving order
        seen_q = set()
        unique_queries = []
        for q in candidate_queries:
            ql = q.lower().strip()
            if ql and ql not in seen_q:
                seen_q.add(ql)
                unique_queries.append(q)

        def is_translation_entry(item: Dict[str, Any]) -> bool:
            meta_str = f"{item.get('trackName') or ''} {item.get('albumName') or ''} {item.get('artistName') or ''}".lower()
            if any(bad in meta_str for bad in ("english translation", "translated", "translation", "english version", "english meaning")):
                return True
            return False

        all_results: List[Dict[str, Any]] = []
        for query_str in unique_queries[:4]:
            search_url = f"https://lrclib.net/api/search?q={urllib.parse.quote(query_str)}"
            try:
                req = urllib.request.Request(
                    search_url,
                    headers={"User-Agent": "HybridMusicPlayer/1.0 (https://github.com/hybrid)"}
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    results = json.loads(resp.read().decode("utf-8", errors="replace"))
            except Exception as exc:
                logger.debug(f"Fallback LRC search skipped/failed for '{query_str}': {exc}")
                continue

            if not isinstance(results, list) or not results:
                continue

            # Only accept candidates that strictly match the song title, artist, and duration
            for r in results:
                if isinstance(r, dict) and not is_translation_entry(r):
                    if cls._is_matching_lrc_candidate(title, artist, duration, r):
                        all_results.append(r)

            # Check if we already found a valid synced match
            synced_candidates = [r for r in all_results if r.get("syncedLyrics")]
            if synced_candidates:
                if duration > 0:
                    synced_candidates.sort(key=lambda r: abs(float(r.get("duration") or 0) - duration))
                fallback_devanagari_lrc: Optional[List[Dict[str, Any]]] = None
                for cand in synced_candidates:
                    parsed_lrc = cls._parse_lrc_text(cand["syncedLyrics"])
                    if not parsed_lrc:
                        continue
                    if is_indic and cls._is_english_translation_text(parsed_lrc):
                        continue
                    # Prefer candidates already written in Romanized Hinglish if available
                    if is_indic and cls.contains_indic_script(parsed_lrc):
                        if fallback_devanagari_lrc is None:
                            fallback_devanagari_lrc = parsed_lrc
                        continue
                    return cls.ensure_hinglish_lyrics(parsed_lrc)
                if fallback_devanagari_lrc:
                    return cls.ensure_hinglish_lyrics(fallback_devanagari_lrc)

        # Do NOT invent timestamps for unverified random plain lyrics
        return []

    @classmethod
    def _parse_lrc_text(cls, lrc_text: str) -> List[Dict[str, Any]]:
        """Parse standard [mm:ss.xx] LRC format into [{"time": float, "text": str}]."""
        lines: List[Dict[str, Any]] = []
        lrc_pattern = re.compile(r"\[(\d{1,3}):(\d{2})(?:[\.:](\d{1,3}))?\](.*)")

        for raw_line in lrc_text.splitlines():
            m = lrc_pattern.match(raw_line.strip())
            if not m:
                continue
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac_str = m.group(3) or "0"
            frac = int(frac_str) / (1000.0 if len(frac_str) == 3 else 100.0)
            time_sec = round(mins * 60 + secs + frac, 2)
            text = m.group(4).strip()
            if not text:
                continue
            lines.append({"time": time_sec, "text": text})

        lines.sort(key=lambda x: x["time"])
        return lines

    @classmethod
    def get_cached_lyrics(cls, video_id: str) -> List[Dict[str, Any]]:
        """Retrieve cached lyrics from memory or local live_cache disk if available."""
        if not video_id:
            return []
        cache_key = f"v3_{video_id}"
        if cache_key in _LYRICS_CACHE:
            cached_time, cached_lyrics = _LYRICS_CACHE[cache_key]
            if time.time() - cached_time < _LYRICS_CACHE_TTL_SECONDS and cached_lyrics:
                return cached_lyrics

        disk_path = _LIVE_CACHE_DIR / f"{video_id}.lyrics.json"
        if disk_path.exists():
            try:
                parsed = json.loads(disk_path.read_text(encoding="utf-8"))
                if isinstance(parsed, list) and parsed:
                    _LYRICS_CACHE[cache_key] = (time.time(), parsed)
                    return parsed
            except Exception:
                pass
        return []

    @classmethod
    def _save_lyrics_to_cache(cls, video_id: str, lyrics_list: List[Dict[str, Any]]) -> None:
        """Persist extracted lyrics into both in-memory cache and local disk cache."""
        if not video_id or not lyrics_list:
            return
        cache_key = f"v3_{video_id}"
        _LYRICS_CACHE[cache_key] = (time.time(), lyrics_list)
        try:
            disk_path = _LIVE_CACHE_DIR / f"{video_id}.lyrics.json"
            disk_path.write_text(json.dumps(lyrics_list, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            logger.debug(f"Could not write disk lyrics cache for {video_id}: {exc}")

    @classmethod
    def get_video_lyrics(
        cls,
        video_id_or_url: str,
        fallback_title: str = "",
        fallback_artist: str = "",
        fallback_duration: float = 0.0
    ) -> Tuple[bool, Optional[str], List[Dict[str, Any]]]:
        """
        Extract synced captions/lyrics on-demand for a YouTube video ID or URL.
        Caches results in memory and disk for instant subsequent lookups.
        """
        clean_input = (video_id_or_url or "").strip()
        if not clean_input:
            return False, "Missing YouTube video identifier.", []

        if re.match(r"^[a-zA-Z0-9_-]{11}$", clean_input):
            video_id = clean_input
            target_url = f"https://www.youtube.com/watch?v={video_id}"
        elif "youtube.com" in clean_input or "youtu.be" in clean_input:
            is_valid, err = validate_remote_url(clean_input)
            if not is_valid:
                return False, err or "Invalid YouTube URL.", []
            target_url = clean_input
            id_match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", clean_input)
            video_id = id_match.group(1) if id_match else clean_input
        else:
            return False, "Invalid YouTube video ID or URL.", []

        cached_lyrics = cls.get_cached_lyrics(video_id)
        if cached_lyrics:
            first_few = " ".join([l.get('text', '') for l in cached_lyrics[:6]]).lower()
            t_clean = cls._clean_track_title_for_matching(fallback_title)
            is_corrupt = False
            if "mob ties" in first_few and "mala" in t_clean:
                is_corrupt = True
            elif "are we ready to start the show" in first_few and "amigo" in t_clean:
                is_corrupt = True
            elif "jalebi baby" in first_few and "afghan" in t_clean:
                is_corrupt = True
            elif "castle on the hill" in first_few and "shape" in t_clean:
                is_corrupt = True
            if not is_corrupt:
                return True, None, cached_lyrics

        cached_meta = _VIDEO_META_CACHE.get(video_id) or {}
        title = fallback_title or cached_meta.get("title") or ""
        artist = fallback_artist or cached_meta.get("channel") or ""
        duration = float(fallback_duration or cached_meta.get("duration") or 0.0)
        lyrics_list: List[Dict[str, Any]] = []
        yt_info: Optional[Dict[str, Any]] = None

        # Fast-path: If title is already known, try curated time-synced LRC first (~300ms vs ~6s yt-dlp)
        if title:
            lyrics_list = cls.fetch_fallback_synced_lyrics(
                title, artist, duration, synced_only=True
            )
            if lyrics_list:
                cls._save_lyrics_to_cache(video_id, lyrics_list)
                return True, None, lyrics_list

        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--skip-download",
            "--dump-single-json",
            "--no-playlist",
            "--no-warnings",
            "--no-check-certificates",
            "--socket-timeout", "12",
            target_url
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=25,
                check=False
            )
            if result.returncode == 0 and result.stdout:
                for line in result.stdout.splitlines():
                    line_str = line.strip()
                    if line_str.startswith("{") and line_str.endswith("}"):
                        info = json.loads(line_str)
                        yt_info = info
                        title = info.get("title") or title
                        artist = info.get("uploader") or info.get("channel") or artist
                        duration = float(info.get("duration") or duration or 0.0)
                        # 1. Try manual native/untranslated subtitles first
                        lyrics_list = cls.extract_captions_from_info(info, only_manual=True)
                        break
        except Exception as exc:
            logger.warning(f"yt-dlp caption extraction error for {video_id}: {exc}")

        # 2. Try curated time-synced lyrics (LRCLIB) with full yt_info
        if not lyrics_list and title:
            lyrics_list = cls.fetch_fallback_synced_lyrics(
                title, artist, duration, synced_only=True, info=yt_info
            )

        # 3. Try untranslated native YouTube automatic captions
        if not lyrics_list and yt_info:
            lyrics_list = cls.extract_captions_from_info(yt_info, only_manual=False)

        # 4. Final fallback to plain lyrics distributed over duration
        if not lyrics_list and title:
            lyrics_list = cls.fetch_fallback_synced_lyrics(
                title, artist, duration, synced_only=False, info=yt_info
            )

        if lyrics_list:
            cls._save_lyrics_to_cache(video_id, lyrics_list)

        return True, None, lyrics_list

    @classmethod
    def get_buffer_state(cls, video_id: str) -> Dict[str, Any]:
        """Return current pre-buffer / full-download state for a video_id."""
        with _BUFFER_LOCK:
            state = _AUDIO_BUFFER_STATE.get(video_id)
            if state:
                return dict(state)
        final_file = _LIVE_CACHE_DIR / f"{video_id}.mp4"
        if final_file.exists() and final_file.stat().st_size > 0:
            size = final_file.stat().st_size
            state = {
                "status": "ready_full",
                "initial_bytes": b"",
                "downloaded_bytes": size,
                "total_length": size,
                "content_type": "video/mp4",
                "full_file_path": str(final_file),
                "stream_url": None,
                "updated_at": time.time()
            }
            with _BUFFER_LOCK:
                _AUDIO_BUFFER_STATE[video_id] = state
            return dict(state)
        return {
            "status": "idle",
            "initial_bytes": b"",
            "downloaded_bytes": 0,
            "total_length": 0,
            "content_type": "video/mp4",
            "full_file_path": None,
            "stream_url": None,
            "updated_at": 0.0
        }

    @classmethod
    def _prebuffer_first_10s_worker(cls, video_id: str) -> None:
        """
        Resolve stream URL and download the first ~10-15 seconds of audio (~360 KB)
        so playback starts instantaneously when the user clicks play.
        """
        try:
            final_file = _LIVE_CACHE_DIR / f"{video_id}.mp4"
            if final_file.exists() and final_file.stat().st_size > 0:
                size = final_file.stat().st_size
                with _BUFFER_LOCK:
                    _AUDIO_BUFFER_STATE[video_id] = {
                        "status": "ready_full",
                        "initial_bytes": b"",
                        "downloaded_bytes": size,
                        "total_length": size,
                        "content_type": "video/mp4",
                        "full_file_path": str(final_file),
                        "stream_url": None,
                        "updated_at": time.time()
                    }
                return

            ok, _, stream_url = cls.get_live_stream_url(video_id)
            if not ok or not stream_url:
                with _BUFFER_LOCK:
                    if video_id in _AUDIO_BUFFER_STATE:
                        _AUDIO_BUFFER_STATE[video_id]["status"] = "error"
                return

            req = urllib.request.Request(
                stream_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                    "Range": f"bytes=0-{_FIRST_10S_BYTE_LIMIT - 1}"
                }
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                chunk_bytes = resp.read(_FIRST_10S_BYTE_LIMIT)
                content_type = resp.headers.get("Content-Type") or "video/mp4"
                content_range = resp.headers.get("Content-Range") or ""
                total_len = 0
                if "/" in content_range:
                    try:
                        total_len = int(content_range.split("/")[-1].strip())
                    except ValueError:
                        total_len = 0
                if not total_len:
                    try:
                        total_len = int(resp.headers.get("Content-Length") or 0)
                    except ValueError:
                        total_len = 0

            if chunk_bytes:
                with _BUFFER_LOCK:
                    cur = _AUDIO_BUFFER_STATE.get(video_id) or {}
                    # Don't downgrade status if full download already started/completed
                    new_status = cur.get("status") if cur.get("status") in ("downloading_full", "ready_full") else "ready_10s"
                    _AUDIO_BUFFER_STATE[video_id] = {
                        "status": new_status,
                        "initial_bytes": chunk_bytes,
                        "downloaded_bytes": max(len(chunk_bytes), cur.get("downloaded_bytes") or 0),
                        "total_length": total_len or cur.get("total_length") or 0,
                        "content_type": content_type,
                        "full_file_path": cur.get("full_file_path"),
                        "stream_url": stream_url,
                        "updated_at": time.time()
                    }
                logger.info(f"Pre-buffered first 10s ({len(chunk_bytes)} bytes) for top recommendation {video_id}")
        except Exception as exc:
            logger.debug(f"First 10s prebuffer failed for {video_id}: {exc}")
            with _BUFFER_LOCK:
                if video_id in _AUDIO_BUFFER_STATE and _AUDIO_BUFFER_STATE[video_id].get("status") == "prebuffering_10s":
                    _AUDIO_BUFFER_STATE[video_id]["status"] = "idle"

    @classmethod
    def prefetch_top_recommendation(
        cls,
        video_id: str,
        title: str = "",
        artist: str = "",
        duration: float = 0.0,
        background: bool = True
    ) -> Dict[str, Any]:
        """
        Immediately start downloading the lyrics and first 10 seconds of audio for the
        top search recommendation.
        """
        clean_id = (video_id or "").strip()
        if not clean_id or not re.match(r"^[a-zA-Z0-9_-]{11}$", clean_id):
            return {"status": "invalid", "lyrics_ready": False}

        if title:
            _VIDEO_META_CACHE.setdefault(clean_id, {
                "id": clean_id,
                "title": title,
                "channel": artist,
                "duration": duration
            })

        # 1. Start lyrics prefetch if not already cached
        cached_lyrics = cls.get_cached_lyrics(clean_id)
        if not cached_lyrics:
            def _lyrics_job():
                try:
                    cls.get_video_lyrics(
                        clean_id,
                        fallback_title=title,
                        fallback_artist=artist,
                        fallback_duration=duration
                    )
                except Exception as exc:
                    logger.debug(f"Prefetch lyrics background error for {clean_id}: {exc}")

            if background:
                threading.Thread(target=_lyrics_job, daemon=True).start()
            else:
                _lyrics_job()
                cached_lyrics = cls.get_cached_lyrics(clean_id)

        # 2. Start first-10s audio pre-buffer if not already buffered
        should_start_audio = False
        with _BUFFER_LOCK:
            cur = _AUDIO_BUFFER_STATE.get(clean_id)
            if not cur or cur.get("status") in ("idle", "error"):
                _AUDIO_BUFFER_STATE[clean_id] = {
                    "status": "prebuffering_10s",
                    "initial_bytes": b"",
                    "downloaded_bytes": 0,
                    "total_length": 0,
                    "content_type": "video/mp4",
                    "full_file_path": None,
                    "stream_url": None,
                    "updated_at": time.time()
                }
                should_start_audio = True

        if should_start_audio:
            if background:
                threading.Thread(target=cls._prebuffer_first_10s_worker, args=(clean_id,), daemon=True).start()
            else:
                cls._prebuffer_first_10s_worker(clean_id)

        state = cls.get_buffer_state(clean_id)
        return {
            "video_id": clean_id,
            "status": state.get("status", "idle"),
            "prebuffered_bytes": len(state.get("initial_bytes") or b"") or state.get("downloaded_bytes", 0),
            "total_length": state.get("total_length", 0),
            "stream_url": state.get("stream_url"),
            "lyrics_ready": len(cached_lyrics) > 0,
            "lyrics": cached_lyrics
        }

    @classmethod
    def _download_full_song_worker(cls, video_id: str) -> None:
        """
        Continue downloading the entire song from where the 10-second pre-buffer left off
        (or from byte 0 if not pre-buffered yet) into uploads/live_cache/<video_id>.mp4.
        """
        try:
            final_file = _LIVE_CACHE_DIR / f"{video_id}.mp4"
            if final_file.exists() and final_file.stat().st_size > 0:
                size = final_file.stat().st_size
                with _BUFFER_LOCK:
                    _AUDIO_BUFFER_STATE[video_id] = {
                        "status": "ready_full",
                        "initial_bytes": b"",
                        "downloaded_bytes": size,
                        "total_length": size,
                        "content_type": "video/mp4",
                        "full_file_path": str(final_file),
                        "stream_url": (_AUDIO_BUFFER_STATE.get(video_id) or {}).get("stream_url"),
                        "updated_at": time.time()
                    }
                return

            state = cls.get_buffer_state(video_id)
            stream_url = state.get("stream_url")
            if not stream_url:
                ok, _, stream_url = cls.get_live_stream_url(video_id)
                if not ok or not stream_url:
                    with _BUFFER_LOCK:
                        if video_id in _AUDIO_BUFFER_STATE:
                            _AUDIO_BUFFER_STATE[video_id]["status"] = "error"
                    return

            initial_bytes = state.get("initial_bytes") or b""
            part_file = _LIVE_CACHE_DIR / f"{video_id}.part"
            start_offset = len(initial_bytes)

            with open(part_file, "wb") as f:
                if initial_bytes:
                    f.write(initial_bytes)

                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                }
                if start_offset > 0:
                    headers["Range"] = f"bytes={start_offset}-"

                req = urllib.request.Request(stream_url, headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    content_type = resp.headers.get("Content-Type") or "video/mp4"
                    # If server ignored Range and returned 200 OK from byte 0, overwrite from start
                    if start_offset > 0 and getattr(resp, "status", 200) == 200:
                        f.seek(0)
                        f.truncate()
                        downloaded = 0
                    else:
                        downloaded = start_offset

                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        with _BUFFER_LOCK:
                            if video_id in _AUDIO_BUFFER_STATE:
                                _AUDIO_BUFFER_STATE[video_id]["downloaded_bytes"] = downloaded
                                _AUDIO_BUFFER_STATE[video_id]["updated_at"] = time.time()

            if part_file.exists() and part_file.stat().st_size > 0:
                shutil.move(str(part_file), str(final_file))
                final_size = final_file.stat().st_size
                with _BUFFER_LOCK:
                    _AUDIO_BUFFER_STATE[video_id] = {
                        "status": "ready_full",
                        "initial_bytes": initial_bytes,
                        "downloaded_bytes": final_size,
                        "total_length": final_size,
                        "content_type": content_type,
                        "full_file_path": str(final_file),
                        "stream_url": stream_url,
                        "updated_at": time.time()
                    }
                logger.info(f"Completed full progressive song download for {video_id} ({final_size} bytes)")
        except Exception as exc:
            logger.debug(f"Full song background download failed for {video_id}: {exc}")
            with _BUFFER_LOCK:
                cur = _AUDIO_BUFFER_STATE.get(video_id)
                if cur and cur.get("status") == "downloading_full":
                    cur["status"] = "ready_10s" if cur.get("initial_bytes") else "idle"

    @classmethod
    def start_full_song_download(cls, video_id: str, background: bool = True) -> Dict[str, Any]:
        """
        Trigger full song download as playback progresses (continuing from the first 10s buffer).
        """
        clean_id = (video_id or "").strip()
        if not clean_id or not re.match(r"^[a-zA-Z0-9_-]{11}$", clean_id):
            return {"status": "invalid"}

        should_start = False
        with _BUFFER_LOCK:
            cur = _AUDIO_BUFFER_STATE.get(clean_id)
            if not cur or cur.get("status") not in ("downloading_full", "ready_full"):
                _AUDIO_BUFFER_STATE[clean_id] = {
                    "status": "downloading_full",
                    "initial_bytes": (cur or {}).get("initial_bytes") or b"",
                    "downloaded_bytes": (cur or {}).get("downloaded_bytes") or 0,
                    "total_length": (cur or {}).get("total_length") or 0,
                    "content_type": (cur or {}).get("content_type") or "video/mp4",
                    "full_file_path": (cur or {}).get("full_file_path"),
                    "stream_url": (cur or {}).get("stream_url"),
                    "updated_at": time.time()
                }
                should_start = True

        if should_start:
            if background:
                threading.Thread(target=cls._download_full_song_worker, args=(clean_id,), daemon=True).start()
            else:
                cls._download_full_song_worker(clean_id)

        state = cls.get_buffer_state(clean_id)
        return {
            "video_id": clean_id,
            "status": state.get("status", "idle"),
            "downloaded_bytes": state.get("downloaded_bytes", 0),
            "total_length": state.get("total_length", 0),
            "full_ready": state.get("status") == "ready_full"
        }

    @classmethod
    def redownload_lyrics_for_song(cls, song_id: int) -> Tuple[bool, str, Optional[List[Dict[str, Any]]]]:
        """
        Re-download and refresh only the synced lyrics for a specific catalog song.
        Updates both the database and the audio file's sidecar .lyrics.json file.
        """
        song = SongModel.get_by_id(song_id)
        if not song:
            return False, f"Song with ID {song_id} does not exist.", None

        source_url = song.get("source_url") or ""
        title = song.get("title") or "Unknown"
        artist = song.get("artist") or ""
        duration = float(song.get("duration") or 0.0)

        # Clear existing disk cache for this video ID to force a fresh fetch
        id_match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", source_url)
        video_id = id_match.group(1) if id_match else ""
        if video_id and video_id in _LYRICS_CACHE:
            try:
                del _LYRICS_CACHE[video_id]
            except KeyError:
                pass

        target_lookup = video_id or source_url or ""
        lyrics = []
        if target_lookup:
            _, _, lyrics = cls.get_video_lyrics(
                video_id_or_url=target_lookup if ("http" in target_lookup or len(target_lookup) == 11) else (f"https://www.youtube.com/watch?v={video_id}" if video_id else ""),
                fallback_title=title,
                fallback_artist=artist,
                fallback_duration=duration
            )

        # Fallback to LRCLIB directly by title & artist if YouTube captions empty
        if not lyrics and title:
            lyrics = cls.fetch_fallback_synced_lyrics(title, artist, duration, synced_only=False)

        if not lyrics:
            return False, f"No lyrics found online for '{title}'.", None

        # Persist to database
        lyrics_json = json.dumps(lyrics, ensure_ascii=False)
        SongModel.update_lyrics(song_id, lyrics_json)

        # Update disk sidecar .lyrics.json file
        filename = song.get("filename")
        if filename:
            try:
                upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
                audio_file = upload_dir / filename
                sidecar_path = audio_file.with_suffix(".lyrics.json")
                sidecar_path.write_text(lyrics_json, encoding="utf-8")
            except Exception as e:
                logger.debug(f"Could not write sidecar file: {e}")

        return True, f"Successfully refreshed lyrics for '{title}' ({len(lyrics)} lines).", lyrics

    @classmethod
    def redownload_lyrics_all(cls) -> Tuple[int, int, List[str]]:
        """
        Batch re-download lyrics for all songs with stored source links.
        Returns (successful_count, total_count, log_messages).
        """
        db_songs = SongModel.list_all()
        eligible = [s for s in db_songs if s.get("source_url") or s.get("title")]
        total = len(eligible)
        updated = 0
        logs = []

        for s in eligible:
            ok, msg, _ = cls.redownload_lyrics_for_song(s["id"])
            if ok:
                updated += 1
            logs.append(f"[{'OK' if ok else 'SKIP'}] #{s['id']} {s.get('title')}: {msg}")

        return updated, total, logs




