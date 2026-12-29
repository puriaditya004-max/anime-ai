from fastapi import APIRouter, Depends, HTTPException, Query

from anime_ai.ai.episode.planner import plan_episodes
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router import LLMError
from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import build_storyboard, build_storyboard_with_ai
from anime_ai.core.security import assert_asset_access, assert_bible_access, get_current_user_id

router = APIRouter(prefix="/storyboards", tags=["storyboards"])


def _make_storyboard(bible_id: str, events_per_episode: int, user_id: str):
    saved = assert_bible_access(bible_id, user_id)
    episodes = plan_episodes(StoryBible.model_validate(saved["story_bible"]), events_per_episode)
    return saved, episodes


@router.get("/plan/{bible_id}")
def get_storyboard_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20), user_id: str = Depends(get_current_user_id)):
    saved, episodes = _make_storyboard(bible_id, events_per_episode, user_id)
    storyboard = build_storyboard(episodes)
    return {"bible_id": bible_id, "project_id": saved["project_id"], "storyboard": storyboard.model_dump()}


@router.post("/plan/{bible_id}")
def save_storyboard_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20), user_id: str = Depends(get_current_user_id)):
    _saved, episodes = _make_storyboard(bible_id, events_per_episode, user_id)
    storyboard = build_storyboard(episodes)
    asset = memory_store.save_generated_asset(bible_id, "storyboard_plan", storyboard.model_dump())
    return {**asset, "storyboard": storyboard.model_dump()}


@router.post("/plan-ai/{bible_id}")
def create_ai_storyboard_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20), user_id: str = Depends(get_current_user_id)):
    _saved, episodes = _make_storyboard(bible_id, events_per_episode, user_id)
    try:
        storyboard = build_storyboard_with_ai(episodes)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    asset = memory_store.save_generated_asset(bible_id, "storyboard_plan", storyboard.model_dump())
    return {**asset, "storyboard": storyboard.model_dump()}


@router.get("/assets/{asset_id}")
def get_storyboard_asset(asset_id: str, user_id: str = Depends(get_current_user_id)):
    asset = assert_asset_access(asset_id, user_id)
    if asset["asset_type"] != "storyboard_plan":
        raise HTTPException(status_code=404, detail="Storyboard not found.")
    return asset
