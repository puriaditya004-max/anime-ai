from fastapi import APIRouter, Depends, HTTPException, Query

from anime_ai.ai.director import create_director_package
from anime_ai.ai.memory import store as memory_store
from anime_ai.core.security import assert_bible_access, get_current_user_id

router = APIRouter(prefix="/director", tags=["director"])


@router.post("/plan/{bible_id}")
def create_plan(
    bible_id: str,
    events_per_episode: int = Query(5, ge=1, le=20),
    user_id: str = Depends(get_current_user_id),
):
    saved = assert_bible_access(bible_id, user_id)
    from anime_ai.ai.story import StoryBible
    bible = StoryBible.model_validate(saved["story_bible"])
    package = create_director_package(bible, events_per_episode)
    records = {}
    for name, asset_type, value in [
        ("world_bible", "world_bible", package.world_bible),
        ("story_graph", "story_graph", package.story_graph),
        ("episode_plan", "episode_plan", package.episode_plan),
        ("scene_plan", "scene_plan", package.scene_plan),
        ("storyboard", "storyboard_plan", package.storyboard),
        ("image_plan", "image_generation_plan", package.image_plan),
        ("motion_plan", "motion_plan", package.motion_plan),
        ("audio_plan", "audio_plan", package.audio_plan),
        ("lip_sync_plan", "lip_sync_plan", package.lip_sync_plan),
        ("timeline", "timeline_manifest", package.timeline),
    ]:
        records[name] = memory_store.save_generated_asset(bible_id, asset_type, value.model_dump())
    return {"bible_id": bible_id, "project_id": saved["project_id"], "assets": records, "package": package.model_dump()}
