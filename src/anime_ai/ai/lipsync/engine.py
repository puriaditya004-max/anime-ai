import re

from pydantic import BaseModel, Field

from anime_ai.ai.storyboard.engine import StoryboardShot


class VisemeCue(BaseModel):
    text: str
    viseme: str
    start_seconds: float
    end_seconds: float


class LipSyncTrack(BaseModel):
    shot_id: str
    character: str
    dialogue: str
    estimated_duration_seconds: float
    cues: list[VisemeCue] = Field(default_factory=list)


class LipSyncPlan(BaseModel):
    story_title: str
    tracks: list[LipSyncTrack] = Field(default_factory=list)


def _viseme(char: str) -> str:
    char = char.casefold()
    if char in "bmp":
        return "closed"
    if char in "fv":
        return "teeth"
    if char in "ou":
        return "rounded"
    if char in "aiy":
        return "wide"
    if char in "e":
        return "mid"
    return "open"


def build_lip_sync_plan(story_title: str, shots: list[StoryboardShot]) -> LipSyncPlan:
    tracks = []
    for shot in shots:
        if not shot.dialogue:
            continue
        text = " ".join(shot.dialogue).strip()
        tokens = re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)
        weights = [max(0.045, 0.07 * len(token)) if token.isalnum() else 0.12 for token in tokens]
        total = sum(weights) or 1.0
        target = max(0.5, min(shot.duration_seconds or total, total))
        scale = target / total
        cursor = 0.0
        cues = []
        for token, weight in zip(tokens, weights):
            if token.isalnum():
                for char in token:
                    step = weight * scale / max(1, len(token))
                    cues.append(VisemeCue(
                        text=char,
                        viseme=_viseme(char),
                        start_seconds=cursor,
                        end_seconds=cursor + step,
                    ))
                    cursor += step
            else:
                cursor += weight * scale
        tracks.append(LipSyncTrack(
            shot_id=shot.shot_id,
            character=shot.characters[0] if shot.characters else "speaker",
            dialogue=text,
            estimated_duration_seconds=target,
            cues=cues,
        ))
    return LipSyncPlan(story_title=story_title, tracks=tracks)
