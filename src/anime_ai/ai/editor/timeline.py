from pydantic import BaseModel

from anime_ai.ai.audio.planner import AudioPlan
from anime_ai.ai.storyboard.engine import StoryboardPlan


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


def build_timeline(
    storyboard: StoryboardPlan, audio_plan: AudioPlan | None = None, default_duration: float = 5.0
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