import json

from pydantic import BaseModel, Field

from anime_ai.ai.episode.planner import EpisodePlan
from anime_ai.ai.router import LLMAdapter, LLMError, get_llm


class StoryboardShot(BaseModel):
    shot_id: str
    episode_number: int
    scene_number: int
    characters: list[str]
    location: str
    action: str
    emotion: str
    camera: str | None = None
    lighting: str | None = None
    duration_seconds: float | None = None
    dialogue: list[str] = Field(default_factory=list)
    sound: list[str] = Field(default_factory=list)


class StoryboardPlan(BaseModel):
    story_title: str
    shots: list[StoryboardShot]


def build_storyboard(episode_plan: EpisodePlan) -> StoryboardPlan:
    shots = []
    for episode in episode_plan.episodes:
        for scene in episode.scenes:
            shots.append(
                StoryboardShot(
                    shot_id=(
                        f"E{episode.episode_number:02d}-"
                        f"S{scene.scene_number:02d}-SH01"
                    ),
                    episode_number=episode.episode_number,
                    scene_number=scene.scene_number,
                    characters=scene.characters,
                    location=scene.location,
                    action=scene.summary,
                    emotion=scene.emotion,
                )
            )
    return StoryboardPlan(story_title=episode_plan.story_title, shots=shots)


def build_storyboard_with_ai(
    episode_plan: EpisodePlan, *, llm: LLMAdapter | None = None
) -> StoryboardPlan:
    prompt = (
        "Create a storyboard shot list for the supplied episode and scene plan. "
        "Every scene must have at least one shot. Use only the characters, locations, "
        "events and emotions in the supplied plan. Do not invent dialogue or sound. "
        "Use null for camera, lighting, or duration when the plan does not establish them. "
        "Give every shot a unique shot_id.\n\n"
        + json.dumps(episode_plan.model_dump(), ensure_ascii=False)
    )
    result = (llm or get_llm()).generate_structured(
        prompt,
        StoryboardPlan,
        system="You are an anime storyboard planner. Keep every shot traceable to a supplied scene.",
        temperature=0.2,
    )
    expected = {
        (episode.episode_number, scene.scene_number)
        for episode in episode_plan.episodes
        for scene in episode.scenes
    }
    actual = {(shot.episode_number, shot.scene_number) for shot in result.shots}
    shot_ids = [shot.shot_id for shot in result.shots]
    if not expected.issubset(actual):
        raise LLMError("Storyboard me ek ya zyada scenes ke shots missing hain.")
    if actual - expected:
        raise LLMError("Storyboard me unknown episode ya scene reference hai.")
    if len(shot_ids) != len(set(shot_ids)):
        raise LLMError("Storyboard me duplicate shot_id mila.")
    return result