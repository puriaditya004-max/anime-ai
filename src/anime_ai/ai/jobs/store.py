import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from anime_ai.core.config import settings


class APICallBudgetExceeded(RuntimeError):
    """The configured maximum number of provider requests for a job was reached."""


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
            progress_json TEXT NOT NULL DEFAULT '{}',
            api_call_count INTEGER NOT NULL DEFAULT 0,
            api_call_limit INTEGER NOT NULL DEFAULT 200,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)").fetchall()}
    if "progress_json" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN progress_json TEXT NOT NULL DEFAULT '{}'" )
    if "api_call_count" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN api_call_count INTEGER NOT NULL DEFAULT 0")
    if "api_call_limit" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN api_call_limit INTEGER NOT NULL DEFAULT 200")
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
               (job_id, project_id, bible_id, job_type, status, api_call_limit, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'queued', ?, ?, ?)""",
            (job_id, row["project_id"], bible_id, job_type,
             max(0, settings.max_api_calls_per_run), now, now),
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


def update_progress(job_id: str, progress: dict) -> dict | None:
    current = get_job(job_id)
    if current is None:
        return None
    merged = dict(current["progress"])
    for key, value in progress.items():
        if key == "shot_status" and isinstance(value, dict):
            merged[key] = {**merged.get(key, {}), **value}
        else:
            merged[key] = value
    with _connect() as db:
        db.execute(
            "UPDATE jobs SET progress_json = ?, updated_at = ? WHERE job_id = ?",
            (json.dumps(merged, ensure_ascii=False), datetime.now(timezone.utc).isoformat(), job_id),
        )
    return get_job(job_id)


def reserve_api_call(job_id: str) -> int:
    with _connect() as db:
        result = db.execute(
            """UPDATE jobs SET api_call_count = api_call_count + 1,
                      updated_at = ?
               WHERE job_id = ? AND api_call_count < api_call_limit""",
            (datetime.now(timezone.utc).isoformat(), job_id),
        )
        if result.rowcount == 1:
            row = db.execute("SELECT api_call_count FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return int(row["api_call_count"])
        exists = db.execute("SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if not exists:
        raise KeyError(job_id)
    raise APICallBudgetExceeded("Configured API-call cap for this job has been reached.")


def get_job(job_id: str) -> dict | None:
    with _connect() as db:
        row = db.execute(
            """SELECT job_id, project_id, bible_id, job_type, status,
                      result_asset_id, error, progress_json, api_call_count, api_call_limit,
                      created_at, updated_at
               FROM jobs WHERE job_id = ?""",
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["progress"] = json.loads(result.pop("progress_json"))
    return result
