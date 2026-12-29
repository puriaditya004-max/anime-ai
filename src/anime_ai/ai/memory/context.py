from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from anime_ai.ai.memory import store


def save_scene_context(project_id: str, bible_id: str, scene_id: str, context: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    context_id = uuid4().hex
    with store._connect() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS short_term_context (
                context_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, bible_id TEXT NOT NULL,
                scene_id TEXT NOT NULL, context_json TEXT NOT NULL, updated_at TEXT NOT NULL
            )"""
        )
        db.execute(
            """INSERT INTO short_term_context(context_id, project_id, bible_id, scene_id, context_json, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(context_id) DO UPDATE SET context_json=excluded.context_json, updated_at=excluded.updated_at""",
            (context_id, project_id, bible_id, scene_id, json.dumps(context, ensure_ascii=False), now),
        )
    return {"context_id": context_id, "project_id": project_id, "bible_id": bible_id, "scene_id": scene_id, "updated_at": now}


def get_scene_context(project_id: str, scene_id: str) -> dict | None:
    with store._connect() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS short_term_context (
                context_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, bible_id TEXT NOT NULL,
                scene_id TEXT NOT NULL, context_json TEXT NOT NULL, updated_at TEXT NOT NULL
            )"""
        )
        row = db.execute(
            "SELECT context_id, bible_id, context_json, updated_at FROM short_term_context WHERE project_id=? AND scene_id=? ORDER BY updated_at DESC LIMIT 1",
            (project_id, scene_id),
        ).fetchone()
    if not row:
        return None
    return {
        "context_id": row["context_id"], "bible_id": row["bible_id"],
        "scene_id": scene_id, "context": json.loads(row["context_json"]),
        "updated_at": row["updated_at"],
    }
