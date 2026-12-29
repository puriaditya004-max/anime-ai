from fastapi import APIRouter, Depends, HTTPException

from anime_ai.ai.critic.continuity import check_continuity
from anime_ai.ai.critic.media import critique_shot
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.memory.assets import read_media_asset
from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan
from anime_ai.core.security import assert_asset_access, assert_bible_access, get_current_user_id

router = APIRouter(prefix="/critic", tags=["critic"])


@router.get("/continuity/{bible_id}")
def continuity_report(bible_id: str, user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    return {"bible_id": bible_id, "project_id": saved["project_id"], **check_continuity(StoryBible.model_validate(saved["story_bible"]))}


@router.post("/shot/{storyboard_asset_id}/{shot_id}")
def review_shot(storyboard_asset_id: str, shot_id: str, image_asset_id: str | None = None, user_id: str = Depends(get_current_user_id)):
    asset = assert_asset_access(storyboard_asset_id, user_id)
    if asset["asset_type"] != "storyboard_plan":
        raise HTTPException(status_code=404, detail="Storyboard not found.")
    shots = StoryboardPlan.model_validate(asset["content"]).shots
    shot = next((item for item in shots if item.shot_id == shot_id), None)
    if shot is None:
        raise HTTPException(status_code=404, detail="Shot not found.")
    image_bytes, mime = None, "image/png"
    if image_asset_id:
        image_asset = assert_asset_access(image_asset_id, user_id)
        if image_asset["bible_id"] != asset["bible_id"] or image_asset["asset_type"] != "shot_image":
            raise HTTPException(status_code=404, detail="Matching shot image not found.")
        _asset, image_bytes = read_media_asset(image_asset_id)
        mime = image_asset["content"].get("mime_type", mime)
    result = critique_shot(shot, image_bytes, mime)
    saved = memory_store.save_generated_asset(asset["bible_id"], "critic_report", result.model_dump())
    return {**saved, "report": result.model_dump()}
