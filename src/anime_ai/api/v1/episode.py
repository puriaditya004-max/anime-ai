from fastapi import APIRouter, HTTPException, Query

from anime_ai.ai.episode.planner import plan_episodes, plan_episodes_with_ai
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router import LLMError
from anime_ai.ai.story import StoryBible

router = APIRouter(prefix="/episodes", tags=["episodes"])


def _load_bible(bible_id: str):
    saved = memory_store.get_story_bible(bible_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Story Bible nahi mili.")
    return saved, StoryBible.model_validate(saved["story_bible"])


@router.get("/plan/{bible_id}")
def get_episode_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)):
    saved, bible = _load_bible(bible_id)
    plan = plan_episodes(bible, events_per_episode=events_per_episode)
    return {"bible_id": bible_id, "project_id": saved["project_id"], "plan": plan.model_dump()}


@router.post("/plan/{bible_id}")
def save_episode_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)):
    _saved, bible = _load_bible(bible_id)
    plan = plan_episodes(bible, events_per_episode=events_per_episode)
    asset = memory_store.save_generated_asset(bible_id, "episode_plan", plan.model_dump())
    return {**asset, "plan": plan.model_dump()}


@router.post("/plan-ai/{bible_id}")
def create_ai_episode_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)):
    _saved, bible = _load_bible(bible_id)
    try:
        plan = plan_episodes_with_ai(bible, events_per_episode=events_per_episode)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    asset = memory_store.save_generated_asset(bible_id, "episode_plan", plan.model_dump())
    return {**asset, "plan": plan.model_dump()}


@router.get("/assets/{asset_id}")
def get_episode_asset(asset_id: str):
    asset = memory_store.get_generated_asset(asset_id)
    if asset is None or asset["asset_type"] != "episode_plan":
        raise HTTPException(status_code=404, detail="Episode plan nahi mila.")
    return asset