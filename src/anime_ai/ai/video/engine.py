from pydantic import BaseModel, Field

from anime_ai.ai.motion.engine import generate_motion_clip
from anime_ai.ai.storyboard.engine import StoryboardPlan


class VideoClipResult(BaseModel):
    shot_id: str
    prompt: str
    duration_seconds: int
    filename: str
    mime_type: str
    provider: str
    model: str


class VideoBatchResult(BaseModel):
    story_title: str
    clips: list[VideoClipResult] = Field(default_factory=list)


def generate_video_clips(
    storyboard: StoryboardPlan,
    image_references: dict[str, tuple[bytes, str]] | None = None,
) -> tuple[VideoBatchResult, dict[str, bytes]]:
    clips: list[VideoClipResult] = []
    data: dict[str, bytes] = {}
    for shot in storyboard.shots:
        media, prompt = generate_motion_clip(
            shot, reference_image=(image_references or {}).get(shot.shot_id)
        )
        filename = f"{shot.shot_id}.mp4"
        data[filename] = media.data
        clips.append(VideoClipResult(
            shot_id=shot.shot_id,
            prompt=prompt,
            duration_seconds=max(3, min(15, round(shot.duration_seconds or 5))),
            filename=filename,
            mime_type=media.mime_type,
            provider=media.provider,
            model=media.model,
        ))
    return VideoBatchResult(story_title=storyboard.story_title, clips=clips), data
