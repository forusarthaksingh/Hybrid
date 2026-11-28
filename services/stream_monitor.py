"""
In-memory real-time listener telemetry and live stream monitoring registry.
Tracks active playing tracks, position, latency, and queue length.
"""

import time
from typing import Dict, Any, List

# Dictionary keyed by user_id
_ACTIVE_STREAMS: Dict[int, Dict[str, Any]] = {}


class StreamMonitor:
    @classmethod
    def record_heartbeat(
        cls,
        user_id: int,
        uid: str,
        username: str,
        song_id: Any,
        title: str,
        artist: str,
        current_time: float,
        duration: float,
        latency_ms: int = 0,
        queue_length: int = 0,
        ip_address: str = ""
    ) -> None:
        """Record or update a user's active listening session telemetry."""
        _ACTIVE_STREAMS[user_id] = {
            "user_id": user_id,
            "uid": uid,
            "username": username,
            "song_id": song_id,
            "title": title or "Unknown Track",
            "artist": artist or "Unknown Artist",
            "current_time": float(current_time or 0.0),
            "duration": float(duration or 0.0),
            "progress_percent": round((float(current_time or 0) / float(duration or 1)) * 100, 1) if duration else 0,
            "latency_ms": int(latency_ms or 0),
            "queue_length": int(queue_length or 0),
            "ip_address": ip_address,
            "last_seen": time.time(),
            "status": "playing"
        }

    @classmethod
    def get_user_stream(cls, user_id_or_uid: Any) -> Dict[str, Any]:
        """Get live stream status for a specific user ID or 10-digit UID."""
        cls.cleanup_stale()
        target_str = str(user_id_or_uid).strip()
        for uid_key, data in _ACTIVE_STREAMS.items():
            if str(uid_key) == target_str or str(data.get("uid")) == target_str:
                return data
        return {
            "status": "idle",
            "title": "No active playback",
            "artist": "N/A",
            "current_time": 0,
            "duration": 0,
            "queue_length": 0,
            "latency_ms": 0
        }

    @classmethod
    def get_all_active_streams(cls) -> List[Dict[str, Any]]:
        """Return all active listener streams (heartbeat received within past 45 seconds)."""
        cls.cleanup_stale()
        now = time.time()
        result = []
        for s in _ACTIVE_STREAMS.values():
            time_since = round(now - s["last_seen"])
            item = dict(s)
            item["idle_seconds"] = time_since
            item["status"] = "playing" if time_since <= 18 else "paused"
            result.append(item)
        result.sort(key=lambda x: x["last_seen"], reverse=True)
        return result

    @classmethod
    def cleanup_stale(cls, timeout_seconds: int = 90) -> None:
        """Prune streams with no heartbeat for longer than timeout_seconds."""
        now = time.time()
        to_remove = [k for k, v in _ACTIVE_STREAMS.items() if now - v["last_seen"] > timeout_seconds]
        for k in to_remove:
            _ACTIVE_STREAMS.pop(k, None)
