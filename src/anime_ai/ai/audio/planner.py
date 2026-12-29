from pydantic import BaseModel, Field

from anime_ai.ai.storyboard.engine import StoryboardPlan


class AudioCue(BaseModel):
    shot_id: str
    category: str
    description: str
    emotion: str = ""
    dialogue: list[str] = Field(default_factory=list)
    character: str = ""
    voice: str = "Kore"
    start_seconds: float = 0.0
    duration_seconds: float = 0.0


class AudioPlan(BaseModel):
    story_title: str
    cues: list[AudioCue] = Field(default_factory=list)


def build_audio_plan(storyboard: StoryboardPlan) -> AudioPlan:
    cues = []
    cursor = 0.0
    for shot in storyboard.shots:
        duration = max(1.0, float(shot.duration_seconds or 5.0))
        if shot.emotion:
            cues.append(AudioCue(
                shot_id=shot.shot_id, category="music",
                description=f"Original instrumental underscore; mood: {shot.emotion}. Context: {shot.action}",
                emotion=shot.emotion, start_seconds=cursor, duration_seconds=duration,
            ))
        for index, line in enumerate(shot.dialogue):
            cues.append(AudioCue(
                shot_id=shot.shot_id, category="voice",
                description="Speak the supplied dialogue verbatim.",
                emotion=shot.emotion, dialogue=[line],
                character=shot.characters[min(index, len(shot.characters)-1)] if shot.characters else "speaker",
                start_seconds=cursor, duration_seconds=duration,
            ))
        for sound in shot.sound:
            cues.append(AudioCue(
                shot_id=shot.shot_id, category="sfx", description=sound,
                emotion=shot.emotion, start_seconds=cursor, duration_seconds=min(duration, 4.0),
            ))
        cursor += duration
    return AudioPlan(story_title=storyboard.story_title, cues=cues)
