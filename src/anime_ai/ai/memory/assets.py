from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from anime_ai.ai.memory import store
from anime_ai.core.config import settings


EXTENSIONS = {
    "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp",
    "video/mp4": "mp4", "audio/wav": "wav", "audio/mpeg": "mp3",
    "audio/mp4": "m4a", "application/json": "json",
}


def save_media_asset(
    bible_id: str,
    asset_type: str,
    data: bytes,
    mime_type: str,
    metadata: dict | None = None,
) -> dict:
    if not data:
        raise ValueError("Media output is empty.")
    extension = EXTENSIONS.get(mime_type)
    if extension is None:
        raise ValueError(f"Unsupported media type: {mime_type}")
    file_id = uuid4().hex
    relative = Path("assets") / "generated" / f"{file_id}.{extension}"
    root = Path(settings.storage_dir).resolve()
    destination = (root / relative).resolve()
    if root not in destination.parents:
        raise ValueError("Invalid generated asset path.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    content = {
        "file_path": relative.as_posix(),
        "mime_type": mime_type,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "copyright": {
            "source_material": "user_project",
            "generated_by": (metadata or {}).get("provider", "unknown"),
            "model": (metadata or {}).get("model", "unknown"),
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        **(metadata or {}),
    }
    try:
        return store.save_generated_asset(bible_id, asset_type, content)
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def read_media_asset(asset_id: str) -> tuple[dict, bytes]:
    asset = store.get_generated_asset(asset_id)
    if asset is None:
        raise KeyError(asset_id)
    file_path = asset["content"].get("file_path")
    if not file_path:
        raise ValueError("Asset does not contain a media file.")
    root = Path(settings.storage_dir).resolve()
    path = (root / file_path).resolve()
    if root not in path.parents or not path.is_file():
        raise FileNotFoundError("Stored media file is missing.")
    return asset, path.read_bytes()


def record_generation(asset_id: str, metadata: dict) -> None:
    root = Path(settings.storage_dir).resolve() / "assets"
    root.mkdir(parents=True, exist_ok=True)
    record = {
        "asset_id": asset_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provider": metadata.get("provider"),
        "model": metadata.get("model"),
        "prompt_sha256": hashlib.sha256(str(metadata.get("prompt", "")).encode("utf-8")).hexdigest(),
        "source_material": "user_project",
        "rights_note": "Generated output; source ownership remains the user's responsibility.",
    }
    with (root / "generation_log.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
