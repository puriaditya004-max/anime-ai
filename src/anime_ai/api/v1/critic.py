from fastapi import APIRouter, HTTPException

from anime_ai.ai.critic.continuity import check_continuity
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.story import StoryBible

router = APIRouter(prefix="/critic", tags=["critic"])


@router.get("/continuity/{bible_id}")
def continuity_report(bible_id: str):
    saved = memory_store.get_story_bible(bible_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Story Bible nahi mili.")
    bible = StoryBible.model_validate(saved["story_bible"])
    return {
        "bible_id": bible_id,
        "project_id": saved["project_id"],
        **check_continuity(bible),
    }