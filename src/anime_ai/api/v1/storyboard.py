from fastapi import APIRouter, HTTPException, Query

from anime_ai.ai.episode.planner import plan_episodes
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router import LLMError
from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import build_storyboard, build_storyboard_with_ai

router = APIRouter(prefix="/storyboards", tags=["storyboards"])


def _make_storyboard(bible_id: str, events_per_episode: int):
    saved = memory_store.get_story_bible(bible_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Story Bible nahi mili.")
    bible = StoryBible.model_validate(saved["story_bible"])
    return saved, plan_episodes(bible, events_per_episode=events_per_episode)


@router.get("/plan/{bible_id}")
def get_storyboard_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)):
    saved, episodes = _make_storyboard(bible_id, events_per_episode)
    storyboard = build_storyboard(episodes)
    return {"bible_id": bible_id, "project_id": saved["project_id"], "storyboard": storyboard.model_dump()}


@router.post("/plan/{bible_id}")
def save_storyboard_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)):
    _saved, episodes = _make_storyboard(bible_id, events_per_episode)
    storyboard = build_storyboard(episodes)
    asset = memory_store.save_generated_asset(bible_id, "storyboard_plan", storyboard.model_dump())
    return {**asset, "storyboard": storyboard.model_dump()}


@router.post("/plan-ai/{bible_id}")
def create_ai_storyboard_plan(bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)):
    _saved, episodes = _make_storyboard(bible_id, events_per_episode)
    try:
        storyboard = build_storyboard_with_ai(episodes)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    asset = memory_store.save_generated_asset(bible_id, "storyboard_plan", storyboard.model_dump())
    return {**asset, "storyboard": storyboard.model_dump()}


@router.get("/assets/{asset_id}")
def get_storyboard_asset(asset_id: str):
    asset = memory_store.get_generated_asset(asset_id)
    if asset is None or asset["asset_type"] != "storyboard_plan":
        raise HTTPException(status_code=404, detail="Storyboard nahi mili.")
    return asset