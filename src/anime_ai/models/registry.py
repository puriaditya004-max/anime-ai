from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, Field

from anime_ai.core.config import settings


class ModelRecord(BaseModel):
    model_id: str = Field(default_factory=lambda: uuid4().hex)
    name: str
    version: str
    kind: str
    provider: str
    location: str = ""
    status: str = "registered"
    metrics: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _path() -> Path:
    path = Path(settings.storage_dir).resolve() / "assets" / "model_registry.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def list_models() -> list[dict]:
    path = _path()
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def register_model(record: ModelRecord) -> ModelRecord:
    models = list_models()
    if any(item["name"] == record.name and item["version"] == record.version for item in models):
        raise ValueError("Model name/version is already registered.")
    models.append(record.model_dump())
    _path().write_text(json.dumps(models, ensure_ascii=False, indent=2), encoding="utf-8")
    return record
