import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from anime_ai.core.config import settings


def _connect():
    path = Path(settings.storage_dir) / "assets" / "story_memory.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS projects (
            project_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS story_bibles (
            bible_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            source_json TEXT NOT NULL,
            bible_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_story_bibles_project_created
            ON story_bibles(project_id, created_at);
        CREATE TABLE IF NOT EXISTS story_entities (
            entity_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            bible_id TEXT NOT NULL REFERENCES story_bibles(bible_id) ON DELETE CASCADE,
            entity_type TEXT NOT NULL,
            name TEXT NOT NULL,
            content_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_story_entities_project_type_name
            ON story_entities(project_id, entity_type, name);
        CREATE TABLE IF NOT EXISTS memory_vectors (
            entity_id TEXT PRIMARY KEY REFERENCES story_entities(entity_id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            vector_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS generated_assets (
            asset_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            bible_id TEXT NOT NULL REFERENCES story_bibles(bible_id) ON DELETE CASCADE,
            asset_type TEXT NOT NULL,
            content_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_generated_assets_bible_type
            ON generated_assets(bible_id, asset_type, created_at);
        """
    )
    db.execute(
        "INSERT OR IGNORE INTO projects(project_id, name, created_at) VALUES (?, ?, ?)",
        ("default", "Default Project", datetime.now(timezone.utc).isoformat()),
    )
    db.commit()
    return db


def create_project(name: str) -> dict:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Project name khaali nahi ho sakta.")
    project_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        db.execute(
            "INSERT INTO projects(project_id, name, created_at) VALUES (?, ?, ?)",
            (project_id, clean_name, created_at),
        )
    return {"project_id": project_id, "name": clean_name, "created_at": created_at}


def list_projects() -> list[dict]:
    with _connect() as db:
        rows = db.execute(
            "SELECT project_id, name, created_at FROM projects ORDER BY created_at"
        ).fetchall()
    return [dict(row) for row in rows]


def save_story_bible(bible, *, project_id: str | None = None, source: dict | None = None) -> dict:
    project_id = project_id or "default"
    bible_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    data = bible.model_dump() if hasattr(bible, "model_dump") else bible
    title = str(data.get("title") or "")
    entries = []
    for item in data.get("characters", []):
        entries.append(("character", item.get("name", ""), item))
    for item in data.get("locations", []):
        entries.append(("location", item.get("name", ""), item))
    for item in data.get("objects", []):
        entries.append(("object", item.get("name", ""), item))
    for item in data.get("relationships", []):
        label = f"{item.get('source', '')} -> {item.get('type', '')} -> {item.get('target', '')}"
        entries.append(("relationship", label, item))
    for item in data.get("events", []):
        entries.append((f"event", f"Event {item.get('order', '')}", item))

    with _connect() as db:
        exists = db.execute(
            "SELECT 1 FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
        if not exists:
            raise KeyError(project_id)
        db.execute(
            """INSERT INTO story_bibles
               (bible_id, project_id, title, source_json, bible_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                bible_id,
                project_id,
                title,
                json.dumps(source or {}, ensure_ascii=False),
                json.dumps(data, ensure_ascii=False),
                created_at,
            ),
        )
        db.executemany(
            """INSERT INTO story_entities
               (entity_id, project_id, bible_id, entity_type, name, content_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    uuid4().hex,
                    project_id,
                    bible_id,
                    entity_type,
                    name or "(unnamed)",
                    json.dumps(content, ensure_ascii=False),
                    created_at,
                )
                for entity_type, name, content in entries
            ],
        )
    return {
        "bible_id": bible_id,
        "project_id": project_id,
        "title": title,
        "created_at": created_at,
    }


def list_story_bibles(project_id: str) -> list[dict]:
    with _connect() as db:
        rows = db.execute(
            """SELECT bible_id, project_id, title, source_json, created_at
               FROM story_bibles WHERE project_id = ? ORDER BY created_at DESC""",
            (project_id,),
        ).fetchall()
    return [
        {
            "bible_id": row["bible_id"],
            "project_id": row["project_id"],
            "title": row["title"],
            "source": json.loads(row["source_json"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_story_bible(bible_id: str) -> dict | None:
    with _connect() as db:
        row = db.execute(
            """SELECT bible_id, project_id, title, source_json, bible_json, created_at
               FROM story_bibles WHERE bible_id = ?""",
            (bible_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "bible_id": row["bible_id"],
        "project_id": row["project_id"],
        "title": row["title"],
        "source": json.loads(row["source_json"]),
        "story_bible": json.loads(row["bible_json"]),
        "created_at": row["created_at"],
    }


def list_project_memory(project_id: str, entity_type: str | None = None) -> list[dict]:
    query = """SELECT entity_id, bible_id, entity_type, name, content_json, created_at
               FROM story_entities WHERE project_id = ?"""
    params: list[str] = [project_id]
    if entity_type:
        query += " AND entity_type = ?"
        params.append(entity_type)
    query += " ORDER BY entity_type, name"
    with _connect() as db:
        rows = db.execute(query, params).fetchall()
    return [
        {
            "entity_id": row["entity_id"],
            "bible_id": row["bible_id"],
            "entity_type": row["entity_type"],
            "name": row["name"],
            "content": json.loads(row["content_json"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_memory_vector(entity_id: str, model: str) -> list[float] | None:
    with _connect() as db:
        row = db.execute(
            "SELECT vector_json FROM memory_vectors WHERE entity_id = ? AND model = ?",
            (entity_id, model),
        ).fetchone()
    return json.loads(row["vector_json"]) if row else None


def save_memory_vector(entity_id: str, model: str, vector: list[float]) -> None:
    if not vector or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector):
        raise ValueError("Memory vectors must contain numeric values.")
    with _connect() as db:
        db.execute(
            """INSERT INTO memory_vectors(entity_id, model, vector_json, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(entity_id) DO UPDATE SET
                   model = excluded.model,
                   vector_json = excluded.vector_json,
                   updated_at = excluded.updated_at""",
            (entity_id, model, json.dumps(vector), datetime.now(timezone.utc).isoformat()),
        )


def save_generated_asset(bible_id: str, asset_type: str, content: dict) -> dict:
    asset_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        row = db.execute(
            "SELECT project_id FROM story_bibles WHERE bible_id = ?", (bible_id,)
        ).fetchone()
        if row is None:
            raise KeyError(bible_id)
        project_id = row["project_id"]
        db.execute(
            """INSERT INTO generated_assets
               (asset_id, project_id, bible_id, asset_type, content_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                asset_id,
                project_id,
                bible_id,
                asset_type,
                json.dumps(content, ensure_ascii=False),
                created_at,
            ),
        )
    return {
        "asset_id": asset_id,
        "project_id": project_id,
        "bible_id": bible_id,
        "asset_type": asset_type,
        "created_at": created_at,
    }


def get_generated_asset(asset_id: str) -> dict | None:
    with _connect() as db:
        row = db.execute(
            """SELECT asset_id, project_id, bible_id, asset_type, content_json, created_at
               FROM generated_assets WHERE asset_id = ?""",
            (asset_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "asset_id": row["asset_id"],
        "project_id": row["project_id"],
        "bible_id": row["bible_id"],
        "asset_type": row["asset_type"],
        "content": json.loads(row["content_json"]),
        "created_at": row["created_at"],
    }


def update_generated_asset_content(asset_id: str, content: dict) -> dict | None:
    with _connect() as db:
        result = db.execute(
            "UPDATE generated_assets SET content_json = ? WHERE asset_id = ?",
            (json.dumps(content, ensure_ascii=False), asset_id),
        )
        if result.rowcount == 0:
            return None
    return get_generated_asset(asset_id)


def list_generated_assets(
    project_id: str, *, bible_id: str | None = None, asset_type: str | None = None
) -> list[dict]:
    query = """SELECT asset_id, bible_id, asset_type, created_at
               FROM generated_assets WHERE project_id = ?"""
    params: list[str] = [project_id]
    if bible_id:
        query += " AND bible_id = ?"
        params.append(bible_id)
    if asset_type:
        query += " AND asset_type = ?"
        params.append(asset_type)
    query += " ORDER BY created_at DESC"
    with _connect() as db:
        rows = db.execute(query, params).fetchall()
    return [dict(row) for row in rows]
