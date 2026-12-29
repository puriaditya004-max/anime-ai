import json
from datetime import datetime, timezone
from pathlib import Path

from anime_ai.core.config import settings


def record_event(event_type: str, fields: dict | None = None) -> None:
    root = Path(settings.storage_dir).resolve() / "assets"
    root.mkdir(parents=True, exist_ok=True)
    item = {"timestamp": datetime.now(timezone.utc).isoformat(), "event_type": event_type, **(fields or {})}
    with (root / "application_events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item, ensure_ascii=False) + "\n")
