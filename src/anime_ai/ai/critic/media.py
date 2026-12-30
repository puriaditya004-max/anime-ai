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
) -> CriticScore:
    required = {
        "shot_identity": bool(shot.shot_id.strip()),
        "action": bool(shot.action.strip()),
    }
    if shot.characters:
        required["character_reference"] = True
    if shot.location.strip():
        required["location"] = True
    missing = [name for name, ok in required.items() if not ok]
    checks = {name: 1.0 if ok else 0.0 for name, ok in required.items()}
    issues = [f"Missing required shot field: {name}" for name in missing]
    visual_review_ok = image_bytes is None

    if image_bytes:
        prompt = (
            "Review this image against the shot plan. Return JSON only, with numeric 0-1 fields "
            "character_identity, clothing, pose_action, background, lighting, camera, continuity, "
            "and an issues string array. Mark a low score when the image does not match the supplied facts. "
            "Reference images are provided before the target image; compare identity and clothing against them. "
            "Shot plan: " + json.dumps(shot.model_dump(), ensure_ascii=False)
            + (" World and prior-episode continuity context: " + world_context if world_context else "")
        )
        try:
            response = get_media_provider().understand_image(
                image_bytes, mime_type, prompt, references=references,
            )
            parsed = _parse_json(response)
            if parsed is None:
                raise ValueError("Vision output was not valid JSON.")
            score_fields = {
                "pose_action": "pose_action",
                "background": "background",
                "lighting": "lighting",
                "camera": "camera",
                "continuity": "continuity",
            }
            if shot.characters:
                score_fields.update({
                    "character_identity": "character_identity",
                    "clothing": "clothing",
                })
            for output_key, input_key in score_fields.items():
                value = parsed.get(input_key)
                checks[output_key] = max(0.0, min(1.0, float(value))) if isinstance(value, (int, float)) else 0.0
            items = parsed.get("issues", [])
            issues.extend(str(item)[:300] for item in items[:10] if isinstance(item, str))
            visual_review_ok = True
        except (MediaGenerationError, ValueError, TypeError, AttributeError):
            checks["visual_review"] = 0.0
            issues.append("Vision review could not be completed.")
    score = sum(checks.values()) / max(1, len(checks))
    passed = score >= 0.75 and not missing and visual_review_ok
    return CriticScore(
        shot_id=shot.shot_id,
        passed=passed,
        score=round(score, 3),
        checks=checks,
        issues=issues,
        regeneration_prompt=(
            f"Regenerate shot {shot.shot_id}. Preserve {', '.join(shot.characters)} at "
            f"{shot.location}; correct: {', '.join(issues) or 'low visual consistency score'}."
        ),
    )
