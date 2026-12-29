from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError


PairType = Literal[
    "story_script", "script_scene", "scene_storyboard", "storyboard_shot",
    "character_reference", "shot_motion", "dialogue_expression", "emotion_voice", "scene_music",
]


class TrainingPair(BaseModel):
    pair_type: PairType
    input: str
    output: str
    project_id: str = ""
    source_asset_id: str = ""
    rights_status: Literal["owned", "licensed", "public_domain", "unknown"] = "unknown"
    metadata: dict = Field(default_factory=dict)


class DatasetReport(BaseModel):
    input_rows: int
    accepted_rows: int
    rejected_rows: int
    duplicate_rows: int
    pair_types: dict[str, int]
    errors: list[str] = Field(default_factory=list)


def clean_text(value: str) -> str:
    value = value.replace("\x00", " ")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def prepare_jsonl(source: str | Path, destination: str | Path) -> DatasetReport:
    source_path, destination_path = Path(source), Path(destination)
    accepted: list[TrainingPair] = []
    errors: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    duplicates = 0
    rows = 0
    for line_number, line in enumerate(source_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        rows += 1
        try:
            pair = TrainingPair.model_validate_json(line)
            pair.input = clean_text(pair.input)
            pair.output = clean_text(pair.output)
            if not pair.input or not pair.output:
                raise ValueError("input and output must be non-empty")
            if pair.rights_status == "unknown":
                raise ValueError("rights_status must document owned, licensed, or public_domain data")
            key = (pair.pair_type, pair.input.casefold(), pair.output.casefold())
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            accepted.append(pair)
        except (ValidationError, ValueError) as exc:
            errors.append(f"line {line_number}: {str(exc)[:240]}")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    destination_path.write_text(
        "".join(pair.model_dump_json() + "\n" for pair in accepted), encoding="utf-8"
    )
    return DatasetReport(
        input_rows=rows, accepted_rows=len(accepted), rejected_rows=rows-len(accepted)-duplicates,
        duplicate_rows=duplicates, pair_types=dict(Counter(pair.pair_type for pair in accepted)),
        errors=errors[:100],
    )
