"""
Full system backup service for archiving backend code, database records,
and all uploaded audio files and artwork into a single self-contained ZIP archive.
Ensures only the latest backup archive is retained, automatically deleting older archives.
"""

import os
import time
import zipfile
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger("hybrid.backup")

# Directories and patterns to exclude from backup to keep archive clean
EXCLUDE_DIRS = {
    ".git", "__pycache__", ".pytest_cache", "backups", "node_modules",
    ".idea", ".vscode", ".venv", "venv", "env", ".system_generated"
}
EXCLUDE_EXTENSIONS = {
    ".pyc", ".pyo", ".pyd", ".part", ".ytdl", ".tmp", ".log"
}


class BackupService:
    @classmethod
    def get_backup_dir(cls, base_dir: Path) -> Path:
        """Locate or create the designated backups directory."""
        b_dir = Path(base_dir) / "backups"
        b_dir.mkdir(parents=True, exist_ok=True)
        return b_dir

    @classmethod
    def get_latest_backup(cls, base_dir: Path) -> Optional[Path]:
        """Find the single latest backup ZIP file, if present."""
        b_dir = cls.get_backup_dir(base_dir)
        zips = list(b_dir.glob("hybrid_backup_*.zip"))
        if not zips:
            return None
        # Sort by modification time descending
        zips.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return zips[0]

    @classmethod
    def create_full_backup(cls, base_dir: Path) -> Dict[str, Any]:
        """
        Create a new backup archive containing backend code, database, and all audio tracks.
        Deletes any previous backup file first to preserve disk quota.
        """
        base_path = Path(base_dir).resolve()
        backup_dir = cls.get_backup_dir(base_path)

        # 1. Delete all existing old backup files first
        try:
            for old_zip in backup_dir.glob("*.zip"):
                try:
                    old_zip.unlink()
                    logger.info(f"Purged previous backup archive: {old_zip.name}")
                except Exception as del_err:
                    logger.warning(f"Could not delete old backup {old_zip.name}: {del_err}")
        except Exception as e:
            logger.warning(f"Error cleaning old backups: {e}")

        # 2. Generate timestamped name for new backup archive
        ms_part = int(time.time() * 1000) % 1000
        timestamp_str = f"{time.strftime('%Y%m%d_%H%M%S')}_{ms_part:03d}"
        backup_filename = f"hybrid_backup_{timestamp_str}.zip"
        backup_path = backup_dir / backup_filename

        logger.info(f"Initiating full system & song archive creation: {backup_filename}")

        items_archived = 0
        total_uncompressed_bytes = 0

        with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for root, dirs, files in os.walk(base_path):
                root_path = Path(root)

                # Skip excluded directories
                dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS and not d.startswith(".")]

                # Skip if current root is inside backup_dir
                try:
                    if root_path.resolve().is_relative_to(backup_dir.resolve()):
                        continue
                except Exception:
                    if str(backup_dir.resolve()) in str(root_path.resolve()):
                        continue

                for file_name in files:
                    file_path = root_path / file_name

                    # Skip temporary and compiled files
                    if file_path.suffix.lower() in EXCLUDE_EXTENSIONS:
                        continue
                    if file_name.startswith(".") and file_name not in (".env.example", ".gitignore"):
                        continue
                    # Never include live logs or active secret .env
                    if file_name in (".env", "hybrid.log"):
                        continue

                    # Calculate relative archive path
                    try:
                        rel_path = file_path.relative_to(base_path)
                    except ValueError:
                        continue

                    try:
                        file_size = file_path.stat().st_size
                        zipf.write(file_path, arcname=str(rel_path))
                        items_archived += 1
                        total_uncompressed_bytes += file_size
                    except Exception as add_err:
                        logger.debug(f"Could not archive file {file_path}: {add_err}")

        final_size_bytes = backup_path.stat().st_size if backup_path.exists() else 0
        final_size_mb = round(final_size_bytes / (1024 * 1024), 2)
        uncompressed_mb = round(total_uncompressed_bytes / (1024 * 1024), 2)

        logger.info(
            f"Backup creation completed: {backup_filename} "
            f"({final_size_mb} MB compressed, {items_archived} files)"
        )

        return {
            "success": True,
            "filename": backup_filename,
            "file_path": str(backup_path),
            "size_mb": final_size_mb,
            "uncompressed_mb": uncompressed_mb,
            "items_count": items_archived,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }
