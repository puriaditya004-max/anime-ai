from pydantic import BaseModel

from anime_ai.ai.audio.planner import AudioCue, AudioPlan
from anime_ai.ai.storyboard.engine import StoryboardPlan


class ImagePrompt(BaseModel):
    shot_id: str
    prompt: str
    character_names: list[str]
    location: str


class ImageGenerationPlan(BaseModel):
    story_title: str
    prompts: list[ImagePrompt]


class MotionShot(BaseModel):
    shot_id: str
    action: str
    character_names: list[str]
    duration_seconds: float | None
    camera_motion: str | None


class MotionPlan(BaseModel):
    story_title: str
    shots: list[MotionShot]


class TimelineClip(BaseModel):
    shot_id: str
    start_seconds: float
    duration_seconds: float
    media_path: str | None = None


class EditTimeline(BaseModel):
    story_title: str
    fps: int
    video_clips: list[TimelineClip]
    audio_plan: AudioPlan | None
    total_duration_seconds: float


def build_image_plan(storyboard: StoryboardPlan) -> ImageGenerationPlan:
    prompts = []
    for shot in storyboard.shots:
        details = [
            f"Action: {shot.action}" if shot.action else "",
            f"Emotion: {shot.emotion}" if shot.emotion else "",
            f"Location: {shot.location}" if shot.location else "",
            f"Camera: {shot.camera}" if shot.camera else "",
            f"Lighting: {shot.lighting}" if shot.lighting else "",
        ]
        prompts.append(
            ImagePrompt(
                shot_id=shot.shot_id,
                prompt=(
                    "Create one anime storyboard frame. Preserve supplied character identities "
                    "and use only these details; leave unspecified details open. "
                    + " ".join(part for part in details if part)
                ),
                character_names=shot.characters,
                location=shot.location,
            )
        )
    return ImageGenerationPlan(story_title=storyboard.story_title, prompts=prompts)


def build_motion_plan(storyboard: StoryboardPlan) -> MotionPlan:
    return MotionPlan(
        story_title=storyboard.story_title,
        shots=[
            MotionShot(
                shot_id=shot.shot_id,
                action=shot.action,
                character_names=shot.characters,
                duration_seconds=shot.duration_seconds,
                camera_motion=shot.camera,
            )
            for shot in storyboard.shots
        ],
    )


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


def build_timeline(
    storyboard: StoryboardPlan,
    audio_plan: AudioPlan | None = None,
    default_duration: float = 5.0,
) -> EditTimeline:
    clips = []
    cursor = 0.0
    for shot in storyboard.shots:
        duration = shot.duration_seconds or default_duration
        clips.append(
            TimelineClip(
                shot_id=shot.shot_id,
                start_seconds=cursor,
                duration_seconds=duration,
            )
        )
        cursor += duration
    return EditTimeline(
        story_title=storyboard.story_title,
        fps=24,
        video_clips=clips,
        audio_plan=audio_plan,
        total_duration_seconds=cursor,
    )