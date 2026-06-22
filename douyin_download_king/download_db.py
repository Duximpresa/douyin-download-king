from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from .paths import downloads_db_path


DownloadStatus = Literal["downloaded", "skipped", "failed"]


@dataclass(slots=True)
class DownloadRecord:
    aweme_id: str
    sec_uid: str = ""
    author_name: str = ""
    desc: str = ""
    create_time: int | None = None
    media_type: str = "unknown"
    source_type: str = "single"
    status: DownloadStatus = "failed"
    file_path: str = ""
    url: str = ""
    downloaded_at: str | None = None
    updated_at: str = ""
    error_message: str = ""


class DownloadDatabase:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or downloads_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self._initialize()

    def _initialize(self) -> None:
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=NORMAL")
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aweme_id TEXT NOT NULL UNIQUE,
                sec_uid TEXT,
                author_name TEXT,
                desc TEXT,
                create_time INTEGER,
                media_type TEXT NOT NULL DEFAULT 'unknown',
                source_type TEXT NOT NULL DEFAULT 'single',
                status TEXT NOT NULL CHECK(status IN ('downloaded', 'skipped', 'failed')),
                file_path TEXT,
                url TEXT,
                downloaded_at TEXT,
                updated_at TEXT NOT NULL,
                error_message TEXT
            )
            """
        )
        self.connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_downloads_aweme_id ON downloads(aweme_id)"
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_downloads_sec_uid ON downloads(sec_uid)"
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_downloads_status ON downloads(status)"
        )
        self.connection.commit()

    def get(self, aweme_id: str) -> DownloadRecord | None:
        row = self.connection.execute(
            "SELECT * FROM downloads WHERE aweme_id = ?", (aweme_id,)
        ).fetchone()
        if row is None:
            return None
        return DownloadRecord(
            aweme_id=row["aweme_id"],
            sec_uid=row["sec_uid"] or "",
            author_name=row["author_name"] or "",
            desc=row["desc"] or "",
            create_time=row["create_time"],
            media_type=row["media_type"] or "unknown",
            source_type=row["source_type"] or "single",
            status=row["status"],
            file_path=row["file_path"] or "",
            url=row["url"] or "",
            downloaded_at=row["downloaded_at"],
            updated_at=row["updated_at"] or "",
            error_message=row["error_message"] or "",
        )

    @staticmethod
    def files_exist(record: DownloadRecord) -> bool:
        if not record.file_path:
            return False
        return all(path.exists() for path in decode_paths(record.file_path))

    def should_download(self, aweme_id: str, *, retry_failed: bool = True) -> tuple[bool, str]:
        record = self.get(aweme_id)
        if record is None:
            return True, "new"
        if record.status == "downloaded":
            if self.files_exist(record):
                return False, "downloaded"
            return True, "missing_files"
        if record.status == "failed":
            return (retry_failed, "retry_failed" if retry_failed else "failed")
        return True, "reevaluate_skipped"

    def upsert(self, record: DownloadRecord) -> None:
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        downloaded_at = record.downloaded_at
        if record.status == "downloaded" and not downloaded_at:
            downloaded_at = now
        self.connection.execute(
            """
            INSERT INTO downloads (
                aweme_id, sec_uid, author_name, desc, create_time, media_type,
                source_type, status, file_path, url, downloaded_at, updated_at,
                error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(aweme_id) DO UPDATE SET
                sec_uid=excluded.sec_uid,
                author_name=excluded.author_name,
                desc=excluded.desc,
                create_time=excluded.create_time,
                media_type=excluded.media_type,
                source_type=excluded.source_type,
                status=excluded.status,
                file_path=excluded.file_path,
                url=excluded.url,
                downloaded_at=CASE
                    WHEN excluded.status='downloaded' THEN excluded.downloaded_at
                    ELSE downloads.downloaded_at
                END,
                updated_at=excluded.updated_at,
                error_message=excluded.error_message
            """,
            (
                record.aweme_id,
                record.sec_uid,
                record.author_name,
                record.desc,
                record.create_time,
                record.media_type,
                record.source_type,
                record.status,
                record.file_path,
                record.url,
                downloaded_at,
                now,
                record.error_message,
            ),
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "DownloadDatabase":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


def encode_paths(paths: list[Path]) -> str:
    return "\n".join(str(path.resolve()) for path in paths)


def decode_paths(value: str) -> list[Path]:
    return [Path(item) for item in value.splitlines() if item.strip()]
