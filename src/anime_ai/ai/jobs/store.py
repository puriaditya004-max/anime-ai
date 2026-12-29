import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from anime_ai.core.config import settings


def _connect():
    path = Path(settings.storage_dir) / "assets" / "story_memory.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 30000")
    db.execute(
        """CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            bible_id TEXT NOT NULL REFERENCES story_bibles(bible_id) ON DELETE CASCADE,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL,
            result_asset_id TEXT,
            error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    db.commit()
    return db


def create_job(bible_id: str, job_type: str) -> dict:
    job_id = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        row = db.execute(
            "SELECT project_id FROM story_bibles WHERE bible_id = ?", (bible_id,)
        ).fetchone()
        if row is None:
            raise KeyError(bible_id)
        db.execute(
            """INSERT INTO jobs
               (job_id, project_id, bible_id, job_type, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'queued', ?, ?)""",
            (job_id, row["project_id"], bible_id, job_type, now, now),
        )
    return get_job(job_id)


def update_job(job_id: str, status: str, *, result_asset_id=None, error=None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        db.execute(
            """UPDATE jobs SET status = ?, result_asset_id = ?, error = ?, updated_at = ?
               WHERE job_id = ?""",
            (status, result_asset_id, error[:1000] if error else None, now, job_id),
        )


def get_job(job_id: str) -> dict | None:
    with _connect() as db:
        row = db.execute(
            """SELECT job_id, project_id, bible_id, job_type, status,
                      result_asset_id, error, created_at, updated_at
               FROM jobs WHERE job_id = ?""",
            (job_id,),
        ).fetchone()
    return dict(row) if row else None