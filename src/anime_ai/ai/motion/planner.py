from pydantic import BaseModel, Field

from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot


class MotionShot(BaseModel):
    shot_id: str
    action: str
    character_names: list[str]
    duration_seconds: float | None
    camera_motion: str | None = None
    environment_motion: list[str]
    character_motion: list[str] = Field(default_factory=list)


def _environment_motion(shot: StoryboardShot) -> list[str]:
    context = " ".join([shot.action, *shot.sound]).casefold()
    cues = {
        "rain": "rain moves naturally through the frame while falling",
        "wind": "hair, clothing, and nearby foliage respond to the wind",
        "water": "water ripples and flows consistently with the scene",
        "wave": "waves roll and break along the shoreline",
        "fire": "flames flicker and cast moving light",
        "smoke": "smoke drifts with the local airflow",
        "snow": "snowflakes fall at varied depths",
        "dust": "dust motes drift through the light",
        "crowd": "background people move subtly without drawing focus",
    }
    return [description for word, description in cues.items() if word in context]


def _character_motion(shot: StoryboardShot) -> list[str]:
    action = shot.action.strip()
    if not shot.characters:
        return []
    return [f"Animate {', '.join(shot.characters)} performing the planned action: {action}"] if action else []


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
                environment_motion=_environment_motion(shot),
                character_motion=_character_motion(shot),
            )
            for shot in storyboard.shots
        ],
    )
