from fastapi import APIRouter, Depends, HTTPException, Query

from anime_ai.ai.episode.planner import plan_episodes, plan_episodes_with_ai
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router import LLMError
from anime_ai.ai.story import StoryBible
from anime_ai.core.security import assert_asset_access, assert_bible_access, get_current_user_id

router = APIRouter(prefix="/episodes", tags=["episodes"])


@router.get("/plan/{bible_id}")
def get_episode_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20), user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    plan = plan_episodes(StoryBible.model_validate(saved["story_bible"]), events_per_episode)
    return {"bible_id": bible_id, "project_id": saved["project_id"], "plan": plan.model_dump()}


@router.post("/plan/{bible_id}")
def save_episode_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20), user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    plan = plan_episodes(StoryBible.model_validate(saved["story_bible"]), events_per_episode)
    asset = memory_store.save_generated_asset(bible_id, "episode_plan", plan.model_dump())
    return {**asset, "plan": plan.model_dump()}


@router.post("/plan-ai/{bible_id}")
def create_ai_episode_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20), user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    try:
        plan = plan_episodes_with_ai(StoryBible.model_validate(saved["story_bible"]), events_per_episode)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    asset = memory_store.save_generated_asset(bible_id, "episode_plan", plan.model_dump())
    return {**asset, "plan": plan.model_dump()}


@router.get("/assets/{asset_id}")
def get_episode_asset(asset_id: str, user_id: str = Depends(get_current_user_id)):
    asset = assert_asset_access(asset_id, user_id)
    if asset["asset_type"] != "episode_plan":
        raise HTTPException(status_code=404, detail="Episode plan not found.")
    return asset
