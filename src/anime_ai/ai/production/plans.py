from pydantic import BaseModel, Field

from anime_ai.ai.audio.planner import AudioPlan
from anime_ai.ai.storyboard.engine import StoryboardPlan, dialogue_speaker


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
    transition: str = "cut"
    fade_in_seconds: float = 0.0
    fade_out_seconds: float = 0.0


class AudioClip(BaseModel):
    shot_id: str
    start_seconds: float
    duration_seconds: float
    media_path: str
    category: str
    gain: float = 1.0
    line_index: int | None = None


class SubtitleCue(BaseModel):
    start_seconds: float
    end_seconds: float
    text: str
    speaker: str = ""
    shot_id: str = ""
    line_index: int | None = None


class EditTimeline(BaseModel):
    story_title: str
    fps: int = 24
    width: int = 1280
    height: int = 720
    video_clips: list[TimelineClip]
    audio_clips: list[AudioClip] = Field(default_factory=list)
    subtitle_cues: list[SubtitleCue] = Field(default_factory=list)
    audio_plan: AudioPlan | None = None
    color_grade: str = "neutral"
    opening_path: str | None = None
    ending_path: str | None = None
    opening_duration_seconds: float = 3.0
    ending_duration_seconds: float = 3.0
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
        prompts.append(ImagePrompt(
            shot_id=shot.shot_id,
            prompt=(
                "Create one original anime production frame. Preserve supplied character "
                "identities, and do not add unstated plot details. " + " ".join(part for part in details if part)
            ),
            character_names=shot.characters,
            location=shot.location,
        ))
    return ImageGenerationPlan(story_title=storyboard.story_title, prompts=prompts)


def build_motion_plan(storyboard: StoryboardPlan) -> MotionPlan:
    return MotionPlan(
        story_title=storyboard.story_title,
        shots=[
            MotionShot(
                shot_id=shot.shot_id, action=shot.action, character_names=shot.characters,
                duration_seconds=shot.duration_seconds, camera_motion=shot.camera,
            )
            for shot in storyboard.shots
        ],
    )


def build_audio_plan(storyboard: StoryboardPlan, **kwargs) -> AudioPlan:
    from anime_ai.ai.audio.planner import build_audio_plan as build
    return build(storyboard, **kwargs)


def build_timeline(
    storyboard: StoryboardPlan,
    audio_plan: AudioPlan | None = None,
    default_duration: float = 5.0,
) -> EditTimeline:
    clips, subtitles, audio_clips = [], [], []
    voice_cues = {
        (cue.shot_id, cue.line_index): cue
        for cue in (audio_plan.cues if audio_plan else [])
        if cue.category == "voice" and cue.line_index is not None
    }
    cursor = 0.0
    for shot in storyboard.shots:
        duration = max(0.1, float(shot.duration_seconds or default_duration))
        matching_voice_cues = [
            cue for cue in voice_cues.values() if cue.shot_id == shot.shot_id
        ]
        if matching_voice_cues:
            duration = max(
                duration,
                max(cue.start_seconds + cue.duration_seconds for cue in matching_voice_cues) - cursor,
            )
        clips.append(TimelineClip(shot_id=shot.shot_id, start_seconds=cursor, duration_seconds=duration))
        if shot.dialogue:
            per_line = duration / len(shot.dialogue)
            for index, line in enumerate(shot.dialogue):
                cue = voice_cues.get((shot.shot_id, index))
                start = cue.start_seconds if cue else cursor + index * per_line
                end = start + cue.duration_seconds if cue else min(cursor + duration, start + per_line)
                subtitles.append(SubtitleCue(
                    start_seconds=start, end_seconds=max(start + 0.05, end),
                    text=line, speaker=dialogue_speaker(shot, index),
                    shot_id=shot.shot_id, line_index=index,
                ))
        cursor += duration
    if audio_plan:
        audio_clips = [
            AudioClip(
                shot_id=cue.shot_id, start_seconds=cue.start_seconds,
                duration_seconds=max(0.1, cue.duration_seconds), media_path="",
                category=cue.category,
                gain={"voice": 1.0, "music": 0.22, "sfx": 0.7}.get(cue.category, 1.0),
                line_index=cue.line_index,
            )
            for cue in audio_plan.cues
        ]
    return EditTimeline(
        story_title=storyboard.story_title, fps=24, video_clips=clips,
        audio_clips=audio_clips, subtitle_cues=subtitles,
        audio_plan=audio_plan, total_duration_seconds=cursor,
    )
