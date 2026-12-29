from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from anime_ai.ai.memory import store
from anime_ai.core.security import hash_password, verify_password


def _prepare() -> None:
    with store._connect() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL, created_at TEXT NOT NULL
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS project_owners (
                project_id TEXT PRIMARY KEY, user_id TEXT NOT NULL
            )"""
        )
        db.execute(
            "INSERT OR IGNORE INTO project_owners(project_id, user_id) VALUES ('default', 'local')"
        )


def register_user(username: str, password: str) -> dict:
    clean = username.strip()
    if not 3 <= len(clean) <= 64 or any(ch.isspace() for ch in clean):
        raise ValueError("Username must be 3-64 characters with no spaces.")
    password_hash = hash_password(password)
    user_id = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    _prepare()
    try:
        with store._connect() as db:
            db.execute(
                "INSERT INTO users(user_id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, clean, password_hash, now),
            )
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("Username is already registered.") from None
        raise
    return {"user_id": user_id, "username": clean, "created_at": now}


def authenticate_user(username: str, password: str) -> dict | None:
    _prepare()
    with store._connect() as db:
        row = db.execute(
            "SELECT user_id, username, password_hash FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        return None
    return {"user_id": row["user_id"], "username": row["username"]}


def assign_project_owner(project_id: str, user_id: str) -> None:
    _prepare()
    with store._connect() as db:
        db.execute(
            """INSERT INTO project_owners(project_id, user_id) VALUES (?, ?)
               ON CONFLICT(project_id) DO UPDATE SET user_id=excluded.user_id""",
            (project_id, user_id),
        )


def project_owner(project_id: str) -> str | None:
    _prepare()
    with store._connect() as db:
        row = db.execute(
            "SELECT user_id FROM project_owners WHERE project_id = ?", (project_id,)
        ).fetchone()
    return row["user_id"] if row else "local"


def assert_project_access(project_id: str, user_id: str) -> None:
    if not any(project["project_id"] == project_id for project in store.list_projects()):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Project not found.")
    owner = project_owner(project_id)
    if user_id != owner and user_id != "local":
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Project not found.")


def assert_bible_access(bible_id: str, user_id: str) -> dict:
    from fastapi import HTTPException
    saved = store.get_story_bible(bible_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Story Bible not found.")
    assert_project_access(saved["project_id"], user_id)
    return saved


def assert_asset_access(asset_id: str, user_id: str) -> dict:
    from fastapi import HTTPException
    asset = store.get_generated_asset(asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    assert_project_access(asset["project_id"], user_id)
    return asset
