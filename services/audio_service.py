"""
Audio service handling audio file validation, Mutagen metadata extraction,
artwork extraction, atomic deletion, and HTTP Range streaming.
"""

import os
import io
import re
import logging
from pathlib import Path
from typing import Tuple, Optional, Dict, Any, Generator
from flask import current_app, Response, request
import mutagen
from mutagen.id3 import ID3, APIC
from mutagen.flac import FLAC
from mutagen.mp4 import MP4

from models.song import SongModel
from models.user import UserModel
from utils.security import generate_safe_filename, is_safe_path
from utils.validators import validate_audio_file

logger = logging.getLogger("hybrid.audio")


class AudioService:
    """Operations for audio file storage, parsing, streaming, and cleanup."""

    @staticmethod
    def extract_metadata(file_path: Path, covers_folder: Path) -> Dict[str, Any]:
        """
        Extract title, artist, album, duration, and embedded artwork
        using Mutagen. Falls back gracefully to filename if metadata is absent.
        """
        metadata = {
            "title": "",
            "artist": "Unknown Artist",
            "album": "Unknown Album",
            "duration": 0.0,
            "cover_filename": None
        }

        try:
            audio = mutagen.File(str(file_path))
            if audio is not None:
                # Duration
                if hasattr(audio, "info") and hasattr(audio.info, "length"):
                    metadata["duration"] = round(float(audio.info.length), 2)

                # Try easy tags or generic dictionary access
                if hasattr(audio, "tags") and audio.tags:
                    tags = audio.tags
                    # Title
                    for key in ("title", "TIT2", "\xa9nam"):
                        if key in tags and tags[key]:
                            val = tags[key]
                            metadata["title"] = str(val[0] if isinstance(val, (list, tuple)) else val).strip()
                            break

                    # Artist
                    for key in ("artist", "TPE1", "\xa9ART"):
                        if key in tags and tags[key]:
                            val = tags[key]
                            metadata["artist"] = str(val[0] if isinstance(val, (list, tuple)) else val).strip()
                            break

                    # Album
                    for key in ("album", "TALB", "\xa9alb"):
                        if key in tags and tags[key]:
                            val = tags[key]
                            metadata["album"] = str(val[0] if isinstance(val, (list, tuple)) else val).strip()
                            break

            # Attempt cover art extraction for ID3
            if str(file_path).lower().endswith(".mp3"):
                try:
                    id3 = ID3(str(file_path))
                    for tag in id3.values():
                        if isinstance(tag, APIC):
                            cover_ext = "jpg" if "jpeg" in tag.mime.lower() else "png"
                            cover_name = f"cover_{file_path.stem[:16]}.{cover_ext}"
                            cover_path = covers_folder / cover_name
                            with open(cover_path, "wb") as f:
                                f.write(tag.data)
                            metadata["cover_filename"] = cover_name
                            break
                except Exception:
                    pass

            # FLAC picture extraction
            elif str(file_path).lower().endswith(".flac"):
                try:
                    flac_audio = FLAC(str(file_path))
                    if flac_audio.pictures:
                        pic = flac_audio.pictures[0]
                        cover_ext = "jpg" if "jpeg" in pic.mime.lower() else "png"
                        cover_name = f"cover_{file_path.stem[:16]}.{cover_ext}"
                        cover_path = covers_folder / cover_name
                        with open(cover_path, "wb") as f:
                            f.write(pic.data)
                        metadata["cover_filename"] = cover_name
                except Exception:
                    pass

            # MP4 / M4A cover extraction
            elif str(file_path).lower().endswith((".m4a", ".mp4")):
                try:
                    mp4_audio = MP4(str(file_path))
                    if mp4_audio.tags and "covr" in mp4_audio.tags:
                        covers = mp4_audio.tags["covr"]
                        if covers:
                            cover_data = bytes(covers[0])
                            cover_ext = "jpg" if covers[0].imageformat == MP4.COVER_FORMAT_JPEG else "png"
                            cover_name = f"cover_{file_path.stem[:16]}.{cover_ext}"
                            cover_path = covers_folder / cover_name
                            with open(cover_path, "wb") as f:
                                f.write(cover_data)
                            metadata["cover_filename"] = cover_name
                except Exception:
                    pass

        except Exception as exc:
            logger.warning(f"Could not extract full metadata from {file_path.name}: {exc}")

        # Fallback title if tags were empty
        if not metadata["title"]:
            raw_stem = file_path.stem
            # Strip random UUID prefix if present
            clean_title = re.sub(r"^[0-9a-f]{8}_[0-9a-f]{4}_", "", raw_stem)
            clean_title = clean_title.replace("_", " ").replace("-", " ").strip().title()
            metadata["title"] = clean_title or "Untitled Track"

        return metadata

    @classmethod
    def save_uploaded_file(
        cls,
        file_storage,
        owner_id: int
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """
        Validate, safely store an uploaded audio file, extract metadata,
        and insert a database record.
        """
        if not file_storage or not file_storage.filename:
            return False, "No file selected for upload.", None

        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        covers_dir = Path(current_app.config["COVERS_FOLDER"])
        allowed_exts = current_app.config["ALLOWED_AUDIO_EXTENSIONS"]

        is_valid, mime_or_err, ext = validate_audio_file(
            file_storage.filename,
            file_storage.stream,
            allowed_exts
        )
        if not is_valid:
            return False, mime_or_err, None

        safe_filename = generate_safe_filename(file_storage.filename)
        dest_path = upload_dir / safe_filename

        try:
            file_storage.seek(0)
            file_storage.save(str(dest_path))
            file_size = os.path.getsize(dest_path)

            # Enforce account storage quota for free listeners
            if not UserModel.has_unlimited_storage(owner_id):
                limit_bytes = current_app.config.get("DEFAULT_STORAGE_LIMIT_BYTES", 524288000)
                current_bytes = SongModel.get_user_storage_usage(owner_id)
                if current_bytes + file_size > limit_bytes:
                    if dest_path.exists():
                        dest_path.unlink()
                    limit_mb = round(limit_bytes / (1024 * 1024))
                    used_mb = round(current_bytes / (1024 * 1024), 1)
                    return False, f"Storage quota exceeded. Free listener accounts are limited to {limit_mb} MB ({used_mb} MB currently used). Contact an administrator for unlimited storage.", None

            meta = cls.extract_metadata(dest_path, covers_dir)

            song_id = SongModel.create(
                owner_id=owner_id,
                title=meta["title"],
                artist=meta["artist"],
                album=meta["album"],
                duration=meta["duration"],
                filename=safe_filename,
                original_filename=file_storage.filename,
                mime_type=mime_or_err,
                file_size=file_size,
                source_type="upload",
                cover_filename=meta.get("cover_filename")
            )

            song = SongModel.get_by_id(song_id)
            logger.info(f"Audio file '{safe_filename}' uploaded successfully for user {owner_id}.")
            return True, "Audio uploaded successfully.", song

        except Exception as exc:
            # Clean up partial file on failure
            if dest_path.exists():
                try:
                    dest_path.unlink()
                except OSError:
                    pass
            logger.error(f"Failed to process uploaded file: {exc}", exc_info=True)
            return False, "An error occurred while processing the audio file.", None

    @staticmethod
    def stream_audio(song: Dict[str, Any], range_header: Optional[str]) -> Response:
        """
        Stream audio file supporting HTTP 206 Partial Content Range requests
        enabling full browser seek bar functionality.
        """
        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        file_path = upload_dir / song["filename"]

        if not is_safe_path(upload_dir, file_path) or not file_path.is_file():
            logger.error(f"Audio file not found or unsafe: {file_path}")
            return Response("Audio file not found.", status=404)

        file_size = os.path.getsize(file_path)
        mime_type = song.get("mime_type") or "audio/mpeg"

        # If no Range header requested, serve standard full stream
        if not range_header:
            def generate_full() -> Generator[bytes, None, None]:
                with open(file_path, "rb") as f:
                    while chunk := f.read(65536):
                        yield chunk

            resp = Response(generate_full(), status=200, mimetype=mime_type)
            resp.headers["Accept-Ranges"] = "bytes"
            resp.headers["Content-Length"] = str(file_size)
            resp.headers["Cache-Control"] = "public, max-age=86400"
            return resp

        # Parse HTTP Range Header (e.g. "bytes=0-1048575" or "bytes=524288-")
        range_match = re.match(r"^bytes=(\d*)-(\d*)$", range_header.strip())
        if not range_match:
            return Response("Invalid Range Header", status=416)

        start_str, end_str = range_match.groups()
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1

        if start >= file_size or start > end:
            resp = Response(status=416)
            resp.headers["Content-Range"] = f"bytes */{file_size}"
            return resp

        end = min(end, file_size - 1)
        content_length = end - start + 1

        def generate_partial() -> Generator[bytes, None, None]:
            with open(file_path, "rb") as f:
                f.seek(start)
                remaining = content_length
                while remaining > 0:
                    read_size = min(65536, remaining)
                    data = f.read(read_size)
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        resp = Response(generate_partial(), status=206, mimetype=mime_type)
        resp.headers["Accept-Ranges"] = "bytes"
        resp.headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
        resp.headers["Content-Length"] = str(content_length)
        resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp

    @staticmethod
    def delete_song_and_files(song_id: int) -> bool:
        """
        Delete song record and its physical audio & cover files.
        Never crashes if a physical file was already missing.
        """
        song = SongModel.get_by_id(song_id)
        if not song:
            return False

        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        covers_dir = Path(current_app.config["COVERS_FOLDER"])

        # Delete from database first
        SongModel.delete(song_id)

        # Delete physical audio file
        try:
            audio_path = upload_dir / song["filename"]
            if is_safe_path(upload_dir, audio_path) and audio_path.exists():
                audio_path.unlink()
        except OSError as err:
            logger.warning(f"Could not remove audio file {song.get('filename')}: {err}")

        # Delete cover art if present
        if song.get("cover_filename"):
            try:
                cover_path = covers_dir / song["cover_filename"]
                if is_safe_path(covers_dir, cover_path) and cover_path.exists():
                    cover_path.unlink()
            except OSError as err:
                logger.warning(f"Could not remove cover file {song.get('cover_filename')}: {err}")

        logger.info(f"Song ID {song_id} ('{song.get('title')}') and assets removed.")
        return True
