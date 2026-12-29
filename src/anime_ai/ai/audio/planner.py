from pydantic import BaseModel

from anime_ai.ai.storyboard.engine import StoryboardPlan


class AudioCue(BaseModel):
    shot_id: str
    category: str
    description: str
    emotion: str
    dialogue: list[str]


class AudioPlan(BaseModel):
    story_title: str
    cues: list[AudioCue]


def build_audio_plan(storyboard: StoryboardPlan) -> AudioPlan:
    cues = []
    for shot in storyboard.shots:
        if shot.emotion:
            cues.append(
                AudioCue(
                    shot_id=shot.shot_id,
                    category="music_mood",
                    description=f"Scene mood: {shot.emotion}",
                    emotion=shot.emotion,
                    dialogue=shot.dialogue,
                )
            )
        if shot.dialogue:
            cues.append(
                AudioCue(
                    shot_id=shot.shot_id,
                    category="voice",
                    description="Use supplied dialogue; voice profile is not assigned yet.",
                    emotion=shot.emotion,
                    dialogue=shot.dialogue,
                )
            )
        for sound in shot.sound:
            cues.append(
                AudioCue(
                    shot_id=shot.shot_id,
                    category="sfx",
                    description=sound,
                    emotion=shot.emotion,
                    dialogue=[],
                )
            )
    return AudioPlan(story_title=storyboard.story_title, cues=cues)