import logging

from pydantic import BaseModel

from anime_ai.ai.audio.planner import AudioPlan, build_audio_plan
from anime_ai.ai.episode.planner import EpisodePlan, plan_episodes, plan_episodes_with_ai
from anime_ai.ai.image.planner import ImageGenerationPlan, build_image_plan
from anime_ai.ai.lipsync.engine import LipSyncPlan, build_lip_sync_plan
from anime_ai.ai.motion.planner import MotionPlan, build_motion_plan
from anime_ai.ai.production.plans import EditTimeline, build_timeline
from anime_ai.ai.scene.planner import ScenePlanner, plan_scenes
from anime_ai.ai.story.graph import StoryGraph, build_story_graph
from anime_ai.ai.story.schema import StoryBible
from anime_ai.ai.router import LLMAdapter, LLMError
from anime_ai.ai.storyboard.engine import StoryboardPlan, build_storyboard, build_storyboard_with_ai
from anime_ai.ai.world.engine import build_world_bible
from anime_ai.ai.world.schema import WorldBible
from anime_ai.core.config import settings


logger = logging.getLogger(__name__)


class DirectorPackage(BaseModel):
    story_title: str
    episode_plan: EpisodePlan
    scene_plan: ScenePlanner
    storyboard: StoryboardPlan
    story_graph: StoryGraph
    world_bible: WorldBible
    image_plan: ImageGenerationPlan
    motion_plan: MotionPlan
    audio_plan: AudioPlan
    lip_sync_plan: LipSyncPlan
    timeline: EditTimeline


def create_director_package(
    bible: StoryBible,
    events_per_episode: int = 5,
    *,
    llm: LLMAdapter | None = None,
) -> DirectorPackage:
    try:
        episodes = plan_episodes_with_ai(bible, events_per_episode=events_per_episode, llm=llm)
    except (LLMError, ValueError) as exc:
        logger.warning(
            "AI episode planner failed with %s; using rule-based fallback.",
            type(exc).__name__,
        )
        episodes = plan_episodes(bible, events_per_episode=events_per_episode)
    scenes = plan_scenes(episodes)
    try:
        storyboard = build_storyboard_with_ai(episodes, llm=llm)
    except (LLMError, ValueError) as exc:
        logger.warning(
            "AI storyboard planner failed with %s; using rule-based fallback.",
            type(exc).__name__,
        )
        storyboard = build_storyboard(episodes)
    audio = build_audio_plan(
        storyboard,
        voices={character.name: character.voice_profile or "Kore" for character in bible.characters},
    )
    return DirectorPackage(
        story_title=bible.title,
        episode_plan=episodes,
        scene_plan=scenes,
        storyboard=storyboard,
        story_graph=build_story_graph(bible),
        world_bible=build_world_bible(bible),
        image_plan=build_image_plan(storyboard, bible=bible, style=settings.visual_style),
        motion_plan=build_motion_plan(storyboard),
        audio_plan=audio,
        lip_sync_plan=build_lip_sync_plan(bible.title, storyboard.shots),
        timeline=build_timeline(storyboard, audio),
    )
