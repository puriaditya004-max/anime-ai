from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from anime_ai.ai.story import StoryBible, check_bible
from anime_ai.ai.storyboard.engine import StoryboardPlan


def evaluate_story_bible(bible: StoryBible) -> dict:
    warnings = check_bible(bible)
    event_orders = [event.order for event in bible.events]
    name_count = len({character.name.strip().casefold() for character in bible.characters})
    return {
        "kind": "story_bible",
        "passed": not warnings,
        "metrics": {
            "character_count": len(bible.characters),
            "unique_character_ratio": name_count / max(1, len(bible.characters)),
            "event_count": len(bible.events),
            "chronological_order": event_orders == sorted(event_orders),
            "relationship_count": len(bible.relationships),
        },
        "warnings": warnings,
    }


def evaluate_storyboard(plan: StoryboardPlan) -> dict:
    shot_ids = [shot.shot_id for shot in plan.shots]
    seen = Counter(shot_ids)
    warnings = [f"duplicate shot_id: {shot_id}" for shot_id, count in seen.items() if count > 1]
    missing_action = sum(not shot.action.strip() for shot in plan.shots)
    missing_location = sum(not shot.location.strip() for shot in plan.shots)
    if missing_action:
        warnings.append(f"{missing_action} shots have no action description.")
    if missing_location:
        warnings.append(f"{missing_location} shots have no location.")
    return {
        "kind": "storyboard",
        "passed": not warnings,
        "metrics": {
            "shot_count": len(plan.shots),
            "unique_shot_ratio": len(seen) / max(1, len(shot_ids)),
            "action_coverage": (len(plan.shots)-missing_action) / max(1, len(plan.shots)),
            "location_coverage": (len(plan.shots)-missing_location) / max(1, len(plan.shots)),
        },
        "warnings": warnings,
    }


def compare_expected_json(expected_path: str | Path, actual_path: str | Path) -> dict:
    expected = json.loads(Path(expected_path).read_text(encoding="utf-8"))
    actual = json.loads(Path(actual_path).read_text(encoding="utf-8"))
    expected_keys = set(expected) if isinstance(expected, dict) else set()
    actual_keys = set(actual) if isinstance(actual, dict) else set()
    overlap = len(expected_keys & actual_keys) / max(1, len(expected_keys | actual_keys))
    return {"passed": overlap >= 0.8, "key_overlap": round(overlap, 3), "missing": sorted(expected_keys-actual_keys)}
