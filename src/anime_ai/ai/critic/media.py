from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field

from anime_ai.ai.router.media import MediaGenerationError, get_media_provider
from anime_ai.ai.storyboard.engine import StoryboardShot


class CriticScore(BaseModel):
    shot_id: str
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    checks: dict[str, float]
    issues: list[str] = Field(default_factory=list)
    regeneration_prompt: str = ""
    frame_count: int = Field(default=1, ge=0)


def _parse_json(value: str) -> dict | None:
    candidate = value.strip()
    candidate = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", candidate, flags=re.IGNORECASE)
    try:
        data = json.loads(candidate)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(candidate[start : end + 1])
                return data if isinstance(data, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def critique_shot(
    shot: StoryboardShot,
    image_bytes: bytes | None = None,
    mime_type: str = "image/png",
    *,
    references: list[tuple[bytes, str]] | None = None,
    world_context: str = "",
    style: str = "anime film, hand-painted 2D",
) -> CriticScore:
    required = {
        "shot_identity": bool(shot.shot_id.strip()),
        "action": bool(shot.action.strip()),
        "background": True,
        "lighting": True,
        "camera": True,
        "continuity": True,
        "style": bool(style.strip()),
    }
    if shot.characters:
        required.update({
            "character_identity": True,
            "face": True,
            "clothing": True,
            "pose": bool(shot.action.strip()),
        })
    if shot.objects:
        required["objects"] = True

    missing = [name for name, ok in required.items() if not ok]
    checks = {name: 1.0 if ok else 0.0 for name, ok in required.items()}
    issues = [f"Missing required shot field: {name}" for name in missing]
    visual_review_ok = image_bytes is None

    if image_bytes:
        prompt = (
            "Review the target image against the shot plan and supplied reference images. Return JSON only. "
            "Give a numeric 0-1 score for each applicable field: character_identity, face, clothing, pose, "
            "action, background, objects, lighting, camera, continuity, and style; also return an issues string array. "
            "When pose is scored, judge the character's pose and composition against the planned action. "
            "Compare face and identity with character references. Do not fail an item absent from the supplied plan. "
            "Shot plan: " + json.dumps(shot.model_dump(), ensure_ascii=False)
            + f"\nRequired visual style: {style}."
            + (" World and prior-episode continuity context: " + world_context if world_context else "")
        )
        try:
            response = get_media_provider().understand_image(
                image_bytes, mime_type, prompt, references=references,
            )
            parsed = _parse_json(response)
            if parsed is None:
                raise ValueError("Vision output was not valid JSON.")
            for name in required:
                if name in {"shot_identity"}:
                    continue
                aliases = {
                    "pose": ("pose", "pose_action"),
                    "action": ("action", "pose_action"),
                }
                candidates = aliases.get(name, (name,))
                value = next((parsed[key] for key in candidates if key in parsed), None)
                checks[name] = max(0.0, min(1.0, float(value))) if isinstance(value, (int, float)) else 0.0
            items = parsed.get("issues", [])
            if isinstance(items, list):
                issues.extend(str(item)[:300] for item in items[:10] if isinstance(item, str))
            visual_review_ok = True
        except (MediaGenerationError, ValueError, TypeError, AttributeError):
            checks["visual_review"] = 0.0
            issues.append("Vision review could not be completed.")

    score = sum(checks.values()) / max(1, len(checks))
    passed = score >= 0.75 and all(value >= 0.65 for value in checks.values()) and not missing and visual_review_ok
    return CriticScore(
        shot_id=shot.shot_id,
        passed=passed,
        score=round(score, 3),
        checks=checks,
        issues=issues,
        regeneration_prompt=(
            f"Regenerate shot {shot.shot_id}. Preserve {', '.join(shot.characters)} at "
            f"{shot.location}; correct: {', '.join(issues) or 'low visual consistency score'}. "
            f"Required visual style: {style}."
        ),
    )
