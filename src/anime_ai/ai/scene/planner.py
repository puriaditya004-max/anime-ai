from pydantic import BaseModel, Field

from anime_ai.ai.episode.planner import EpisodePlan


class ScenePlan(BaseModel):
    scene_id: str
    episode_number: int
    scene_number: int
    event_orders: list[int] = Field(default_factory=list)
    title: str
    summary: str
    characters: list[str] = Field(default_factory=list)
    location: str = ""
    emotion: str = ""
    estimated_duration_seconds: float = 45.0


class ScenePlanner(BaseModel):
    story_title: str
    scenes: list[ScenePlan] = Field(default_factory=list)


def plan_scenes(episodes: EpisodePlan, default_duration: float = 45.0) -> ScenePlanner:
    scenes = []
    for episode in episodes.episodes:
        for item in episode.scenes:
            scenes.append(ScenePlan(
                scene_id=f"E{episode.episode_number:02d}-SC{item.scene_number:02d}",
                episode_number=episode.episode_number,
                scene_number=item.scene_number,
                event_orders=[item.event_order],
                title=item.chapter or f"Scene {item.scene_number}",
                summary=item.summary,
                characters=item.characters,
                location=item.location,
                emotion=item.emotion,
                estimated_duration_seconds=default_duration,
            ))
    return ScenePlanner(story_title=episodes.story_title, scenes=scenes)
