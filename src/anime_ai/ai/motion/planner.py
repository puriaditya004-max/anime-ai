from pydantic import BaseModel

from anime_ai.ai.storyboard.engine import StoryboardPlan


class MotionShot(BaseModel):
    shot_id: str
    action: str
    character_names: list[str]
    duration_seconds: float | None
    camera_motion: str | None = None
    environment_motion: list[str]


class MotionPlan(BaseModel):
    story_title: str
    shots: list[MotionShot]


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
                environment_motion=[],
            )
            for shot in storyboard.shots
        ],
    )