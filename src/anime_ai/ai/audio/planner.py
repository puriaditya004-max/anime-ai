import math

from pydantic import BaseModel, Field

from anime_ai.ai.storyboard.engine import StoryboardPlan, dialogue_speaker


class AudioCue(BaseModel):
    shot_id: str
    category: str
    description: str
    emotion: str = ""
    dialogue: list[str] = Field(default_factory=list)
    character: str = ""
    voice: str = "Kore"
    line_index: int | None = None
    start_seconds: float = 0.0
    duration_seconds: float = 0.0


class AudioPlan(BaseModel):
    story_title: str
    cues: list[AudioCue] = Field(default_factory=list)


def build_audio_plan(
    storyboard: StoryboardPlan,
    *,
    dialogue_durations: dict[tuple[str, int], float] | None = None,
    voices: dict[str, str] | None = None,
) -> AudioPlan:
    cues = []
    cursor = 0.0
    measured = dialogue_durations or {}
    voice_profiles = {name.casefold(): voice for name, voice in (voices or {}).items()}
    for shot in storyboard.shots:
        duration = max(1.0, float(shot.duration_seconds or 5.0))
        if shot.emotion:
            cues.append(AudioCue(
                shot_id=shot.shot_id, category="music",
                description=f"Original instrumental underscore; mood: {shot.emotion}. Context: {shot.action}",
                emotion=shot.emotion, start_seconds=cursor, duration_seconds=duration,
            ))
        line_cursor = 0.0
        fallback_line_duration = duration / max(1, len(shot.dialogue))
        for index, line in enumerate(shot.dialogue):
            character = dialogue_speaker(shot, index) or "speaker"
            actual_duration = measured.get((shot.shot_id, index))
            if actual_duration is None:
                line_duration = fallback_line_duration
            else:
                if not math.isfinite(actual_duration) or actual_duration <= 0:
                    raise ValueError("Measured dialogue durations must be positive and finite.")
                line_duration = float(actual_duration)
            cues.append(AudioCue(
                shot_id=shot.shot_id, category="voice",
                description="Speak the supplied dialogue verbatim.",
                emotion=shot.emotion, dialogue=[line],
                character=character, voice=voice_profiles.get(character.casefold(), "Kore"),
                line_index=index, start_seconds=cursor + line_cursor,
                duration_seconds=line_duration,
            ))
            line_cursor += line_duration
        for sound in shot.sound:
            cues.append(AudioCue(
                shot_id=shot.shot_id, category="sfx", description=sound,
                emotion=shot.emotion, start_seconds=cursor, duration_seconds=min(duration, 4.0),
            ))
        cursor += duration
    return AudioPlan(story_title=storyboard.story_title, cues=cues)
