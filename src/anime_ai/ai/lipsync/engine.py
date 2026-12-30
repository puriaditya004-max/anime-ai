import re
import math

from pydantic import BaseModel, Field

from anime_ai.ai.storyboard.engine import StoryboardShot, dialogue_speaker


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
    start_seconds: float = 0.0
    end_seconds: float = 0.0
    duration_source: str = "estimated"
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


def build_lip_sync_plan(
    story_title: str,
    shots: list[StoryboardShot],
    *,
    audio_durations: dict[tuple[str, int], float] | None = None,
) -> LipSyncPlan:
    tracks = []
    measured = audio_durations or {}
    shot_cursor = 0.0
    for shot in shots:
        line_budget = (shot.duration_seconds or 0.0) / max(1, len(shot.dialogue))
        line_cursor = 0.0
        for index, line in enumerate(shot.dialogue):
            text = line.strip()
            if not text:
                continue
            actual_duration = measured.get((shot.shot_id, index))
            if actual_duration is not None:
                if not math.isfinite(actual_duration) or actual_duration <= 0:
                    raise ValueError("Measured dialogue durations must be positive and finite.")
                target = float(actual_duration)
                duration_source = "measured_audio"
            else:
                tokens = re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)
                weights = [max(0.045, 0.07 * len(token)) if token.isalnum() else 0.12 for token in tokens]
                total = sum(weights) or 1.0
                target = max(0.5, min(line_budget or total, total))
                duration_source = "estimated_text"
            tokens = re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)
            weights = [max(0.045, 0.07 * len(token)) if token.isalnum() else 0.12 for token in tokens]
            total = sum(weights) or 1.0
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
                    step = weight * scale
                    cues.append(VisemeCue(
                        text=token, viseme="closed",
                        start_seconds=cursor, end_seconds=cursor + step,
                    ))
                    cursor += step
            tracks.append(LipSyncTrack(
                shot_id=shot.shot_id,
                character=dialogue_speaker(shot, index) or "speaker",
                dialogue=text,
                estimated_duration_seconds=target,
                start_seconds=shot_cursor + line_cursor,
                end_seconds=shot_cursor + line_cursor + target,
                duration_source=duration_source,
                cues=cues,
            ))
            line_cursor += target
        shot_cursor += max(0.0, float(shot.duration_seconds or 0.0))
    return LipSyncPlan(story_title=story_title, tracks=tracks)
