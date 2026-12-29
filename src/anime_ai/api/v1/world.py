from fastapi import APIRouter, Depends, HTTPException

from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.world import build_world_bible
from anime_ai.ai.story import StoryBible
from anime_ai.core.security import assert_asset_access, assert_bible_access, get_current_user_id

router = APIRouter(prefix="/world", tags=["world memory"])


@router.post("/{bible_id}")
def save_world_bible(bible_id: str, user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    bible = StoryBible.model_validate(saved["story_bible"])
    world = build_world_bible(bible)
    asset = memory_store.save_generated_asset(bible_id, "world_bible", world.model_dump())
    return {**asset, "world_bible": world.model_dump()}


@router.get("/assets/{asset_id}")
def get_world_asset(asset_id: str, user_id: str = Depends(get_current_user_id)):
    asset = assert_asset_access(asset_id, user_id)
    if asset["asset_type"] != "world_bible":
        raise HTTPException(status_code=404, detail="World Bible not found.")
    return asset
