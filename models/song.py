"""
Song model for SQLite data-access.
Manages music tracks, metadata, storage tracking, and queries.
"""

import re
import difflib
from typing import Optional, List, Dict, Any
from database.connection import get_db


class SongModel:
    """Data-access methods for Song entity."""

    @staticmethod
    def get_by_id(song_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a single song by ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            WHERE id = ?;
            """,
            (song_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def list_by_owner(owner_id: int, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """List songs belonging to a specific owner, sorted by latest added."""
        db = get_db()
        cursor = db.cursor()
        query = """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            WHERE owner_id = ?
            ORDER BY created_at DESC
        """
        if limit:
            query += f" LIMIT {int(limit)}"

        cursor.execute(query, (owner_id,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def clean_title(title: str) -> str:
        """Remove keywords 3D, 4D, Video and clean up punctuation/tags."""
        if not title:
            return ""
        t = str(title)
        # Remove bracketed video / audio tags
        t = re.sub(r'(?i)[(\[]\s*(?:official\s+)?(?:music\s+)?video\s*[)\]]', '', t)
        t = re.sub(r'(?i)[(\[]\s*(?:official\s+)?lyric\s+video\s*[)\]]', '', t)
        t = re.sub(r'(?i)[(\[]\s*(?:hd|4k|8k)\s+video\s*[)\]]', '', t)
        t = re.sub(r'(?i)[(\[]\s*(?:3d|4d)\s+(?:audio|sound)?\s*[)\]]', '', t)
        # Remove trailing pipe video tags like "| Official Music Video", "| Video"
        t = re.sub(r'(?i)\|\s*(?:official\s+)?(?:music\s+)?video\s*$', '', t)
        t = re.sub(r'(?i)\s+official\s+video\s*$', '', t)
        # Remove keywords 3D, 4D, Video (case-insensitive)
        t = re.sub(r'(?i)\b(3D|4D|Video)\b', '', t)
        # Clean up empty brackets or brackets containing only spaces/punctuation
        t = re.sub(r'\(\s*[-:|,]?\s*\)', '', t)
        t = re.sub(r'\[\s*[-:|,]?\s*\]', '', t)
        # Clean up prefixes like "Full Video:" or "Official:"
        t = re.sub(r'(?i)^\s*(?:full|official)?\s*:\s*', '', t)
        # Clean up double separators
        t = re.sub(r'\s*\|\s*\|\s*', ' | ', t)
        t = re.sub(r'\s*-\s*-\s*', ' - ', t)
        t = re.sub(r'\s*:\s*:\s*', ': ', t)
        # Remove leading/trailing pipes, hyphens, colons
        t = re.sub(r'^\s*[-|:]+\s*', '', t)
        t = re.sub(r'\s*[-|:]+\s*$', '', t)
        # Collapse whitespace
        t = re.sub(r'\s{2,}', ' ', t)
        return t.strip() or "Untitled Track"

    @staticmethod
    def create(
        owner_id: int,
        title: str,
        artist: str,
        album: str,
        duration: float,
        filename: str,
        original_filename: str,
        mime_type: str,
        file_size: int,
        source_type: str = "upload",
        source_url: Optional[str] = None,
        cover_filename: Optional[str] = None,
        lyrics: Optional[str] = None
    ) -> int:
        """Insert a new song record into the database, preventing duplicate inserts."""
        db = get_db()
        cursor = db.cursor()

        cleaned_title = SongModel.clean_title(title)

        # Deduplicate if source_url is already present
        if source_url and source_url.strip():
            clean_url = source_url.strip()
            existing = SongModel.find_by_source_url(clean_url)
            if not existing:
                vid_match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", clean_url)
                if vid_match:
                    existing = SongModel.find_by_video_id(vid_match.group(1))
            if existing:
                return existing["id"]

        cursor.execute(
            """
            INSERT INTO songs (
                owner_id, title, artist, album, duration, filename,
                original_filename, mime_type, file_size, source_type,
                source_url, cover_filename, lyrics
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                owner_id,
                cleaned_title,
                artist.strip() or "Unknown Artist",
                album.strip() or "Unknown Album",
                float(duration),
                filename,
                original_filename,
                mime_type,
                int(file_size),
                source_type,
                source_url,
                cover_filename,
                lyrics
            )
        )
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def update(song_id: int, title: str, artist: str, album: str) -> bool:
        """Update metadata for an existing song."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE songs
            SET title = ?, artist = ?, album = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (title.strip(), artist.strip(), album.strip(), song_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def update_lyrics(song_id: int, lyrics: Optional[str]) -> bool:
        """Update or store synced lyrics JSON for an existing song."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE songs
            SET lyrics = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (lyrics, song_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def update_cover(song_id: int, cover_filename: Optional[str]) -> bool:
        """Update cover filename for an existing song."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            UPDATE songs
            SET cover_filename = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (cover_filename, song_id)
        )
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def delete(song_id: int) -> bool:
        """Delete a song by primary key ID."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("DELETE FROM songs WHERE id = ?;", (song_id,))
        db.commit()
        return cursor.rowcount > 0

    @staticmethod
    def count_all() -> int:
        """Return total number of songs in the system."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM songs;")
        return cursor.fetchone()["count"]

    @staticmethod
    def count_by_owner(owner_id: int) -> int:
        """Return total songs owned by a user."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM songs WHERE owner_id = ?;", (owner_id,))
        return cursor.fetchone()["count"]

    @staticmethod
    def get_storage_usage() -> int:
        """Return total file size in bytes across all stored songs."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT COALESCE(SUM(file_size), 0) AS total_bytes FROM songs;")
        return cursor.fetchone()["total_bytes"]

    @staticmethod
    def get_user_storage_usage(owner_id: int) -> int:
        """Return total file size in bytes for a specific user's songs."""
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "SELECT COALESCE(SUM(file_size), 0) AS total_bytes FROM songs WHERE owner_id = ?;",
            (owner_id,)
        )
        return cursor.fetchone()["total_bytes"]

    @staticmethod
    def list_all(limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """List all songs in the shared music catalog, sorted by latest added."""
        db = get_db()
        cursor = db.cursor()
        query = """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            ORDER BY created_at DESC
        """
        if limit:
            query += f" LIMIT {int(limit)}"

        cursor.execute(query)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    _STOP_WORDS = {"the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from", "ft", "feat"}

    @classmethod
    def _clean_for_typo(cls, text: str) -> str:
        """Strip non-essential YouTube suffixes and non-alphanumeric chars for accurate typo comparison."""
        if not text:
            return ""
        t = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", text)
        t = re.sub(r"\b(official|music|video|audio|lyrics|lyric|full|hd|4k|feat|ft|remix|prod|video song|song)\b", " ", t, flags=re.I)
        t = re.sub(r"[^a-zA-Z0-9\s]", " ", t)
        return " ".join(t.lower().split())

    @staticmethod
    def _levenshtein_dist(s1: str, s2: str) -> int:
        """Compute standard Levenshtein distance."""
        if s1 == s2:
            return 0
        if not s1:
            return len(s2)
        if not s2:
            return len(s1)
        v0 = list(range(len(s2) + 1))
        v1 = [0] * (len(s2) + 1)
        for i in range(len(s1)):
            v1[0] = i + 1
            for j in range(len(s2)):
                cost = 0 if s1[i] == s2[j] else 1
                v1[j + 1] = min(v1[j] + 1, v0[j + 1] + 1, v0[j] + cost)
            v0, v1 = v1, [0] * (len(s2) + 1)
        return v0[len(s2)]

    @classmethod
    def _is_word_typo(cls, q_word: str, target_word: str) -> bool:
        """Verify if q_word is a genuine small spelling error of target_word."""
        if q_word == target_word:
            return True
        len_q = len(q_word)
        len_t = len(target_word)
        if len_q <= 3 or len_t <= 3:
            return False
        if abs(len_q - len_t) > 1:
            return False
        # First character must match for words of length <= 6 (e.g. 'ahora' vs 'zora' is rejected)
        if len_q <= 6 and q_word[0] != target_word[0]:
            return False

        dist = cls._levenshtein_dist(q_word, target_word)
        if len_q <= 9:
            return dist <= 1
        return dist <= 2

    @classmethod
    def _is_close_phrase_typo(cls, clean_q: str, clean_target: str) -> bool:
        """
        Verify if clean_q is a close phrase typo of clean_target.
        Requires all significant query words to match target words so unrelated
        songs (e.g. 'Montagem Ahora' vs 'Montagem Zora') NEVER falsely match!
        """
        if not clean_q or not clean_target:
            return False
        if clean_q == clean_target:
            return True
        if clean_q.replace(" ", "") == clean_target.replace(" ", ""):
            return True

        q_words = clean_q.split()
        t_words = clean_target.split()
        if not q_words or not t_words:
            return False

        # If single-word query, check against each target word
        if len(q_words) == 1:
            qw = q_words[0]
            if len(qw) <= 3:
                return False
            return any(cls._is_word_typo(qw, tw) for tw in t_words)

        significant_q = [w for w in q_words if w not in cls._STOP_WORDS]
        if not significant_q:
            significant_q = q_words

        if len(t_words) < len(significant_q):
            return False

        matched_indices = set()
        for qw in significant_q:
            found = False
            for idx, tw in enumerate(t_words):
                if idx not in matched_indices and cls._is_word_typo(qw, tw):
                    matched_indices.add(idx)
                    found = True
                    break
            if not found:
                return False

        return len(matched_indices) == len(significant_q)

    @classmethod
    def search_catalog(cls, query_text: str, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Search across all catalog songs matching title, artist, album, or source URL.
        1. Fast Path: exact SQL LIKE matching.
        2. Strict Typo-Tolerant Fallback: matches genuine spelling mistakes
           (e.g. 'beliver' -> 'Believer', 'shepe of you' -> 'Shape of You',
           'imagin dragon' -> 'Imagine Dragons') while strictly rejecting
           unrelated songs so new tracks correctly trigger YouTube searches.
        Ensures duplicates are NEVER returned in search results.
        """
        clean = (query_text or "").strip()
        if not clean:
            return []

        def _dedup_songs(song_list):
            seen_keys = set()
            unique_list = []
            for s in song_list:
                s_url = (s.get("source_url") or "").strip()
                t_clean = cls._clean_for_typo(s.get("title") or "")
                a_clean = cls._clean_for_typo(s.get("artist") or "")
                key = s_url if s_url else f"{t_clean}::{a_clean}"
                if key not in seen_keys:
                    seen_keys.add(key)
                    unique_list.append(s)
            return unique_list

        pattern = f"%{clean}%"
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            WHERE (title LIKE ? OR artist LIKE ? OR album LIKE ? OR source_url LIKE ?)
            ORDER BY created_at DESC
            LIMIT ?;
            """,
            (pattern, pattern, pattern, pattern, limit * 2)
        )
        exact_rows = [dict(r) for r in cursor.fetchall()]
        if exact_rows:
            return _dedup_songs(exact_rows)[:limit]

        # 2. Strict Typo fallback
        cursor.execute(
            """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs;
            """
        )
        all_songs = [dict(r) for r in cursor.fetchall()]
        if not all_songs:
            return []

        clean_q = cls._clean_for_typo(clean)
        if not clean_q:
            return []

        matched_songs = []
        for song in all_songs:
            title_clean = cls._clean_for_typo(song.get("title") or "")
            artist_clean = cls._clean_for_typo(song.get("artist") or "")
            full_clean = f"{title_clean} {artist_clean}".strip()
            inv_clean = f"{artist_clean} {title_clean}".strip()

            if (
                cls._is_close_phrase_typo(clean_q, title_clean)
                or cls._is_close_phrase_typo(clean_q, full_clean)
                or cls._is_close_phrase_typo(clean_q, inv_clean)
                or cls._is_close_phrase_typo(clean_q, artist_clean)
            ):
                matched_songs.append(song)

        return _dedup_songs(matched_songs)[:limit]

    @staticmethod
    def find_by_source_url(url: str) -> Optional[Dict[str, Any]]:
        """Find a song by exact source URL to prevent duplicate downloads."""
        if not url:
            return None
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            WHERE source_url = ?
            LIMIT 1;
            """,
            (url.strip(),)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def find_by_video_id(video_id: str) -> Optional[Dict[str, Any]]:
        """Find a song in the catalog by YouTube video ID pattern."""
        clean_id = (video_id or "").strip()
        if not clean_id:
            return None
        pattern = f"%{clean_id}%"
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            WHERE source_url LIKE ?
            LIMIT 1;
            """,
            (pattern,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def search(owner_id: int, query_text: str) -> List[Dict[str, Any]]:
        """Search songs owned by a user matching title, artist, or album."""
        pattern = f"%{query_text.strip()}%"
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, owner_id, title, artist, album, duration, filename,
                   original_filename, mime_type, file_size, source_type,
                   source_url, cover_filename, lyrics, created_at, updated_at
            FROM songs
            WHERE owner_id = ? AND (title LIKE ? OR artist LIKE ? OR album LIKE ?)
            ORDER BY created_at DESC;
            """,
            (owner_id, pattern, pattern, pattern)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
