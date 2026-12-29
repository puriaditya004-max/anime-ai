from fastapi import APIRouter, Depends, HTTPException, Query

from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.memory.context import get_scene_context, save_scene_context
from anime_ai.ai.memory.retrieval import search_project_memory
from anime_ai.core.security import assert_asset_access, assert_project_access, get_current_user_id

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/projects/{project_id}/entities")
def get_project_entities(project_id: str, entity_type: str | None = Query(None), user_id: str = Depends(get_current_user_id)):
    assert_project_access(project_id, user_id)
    return {"project_id": project_id, "entities": memory_store.list_project_memory(project_id, entity_type)}


@router.get("/projects/{project_id}/search")
def search_memory(project_id: str, query: str = Query(..., min_length=2, max_length=500), limit: int = Query(10, ge=1, le=50), user_id: str = Depends(get_current_user_id)):
    assert_project_access(project_id, user_id)
    return {"project_id": project_id, "query": query, "results": search_project_memory(project_id, query, limit)}


@router.get("/projects/{project_id}/assets")
def get_project_assets(project_id: str, bible_id: str | None = Query(None), asset_type: str | None = Query(None), user_id: str = Depends(get_current_user_id)):
    assert_project_access(project_id, user_id)
    return {"project_id": project_id, "assets": memory_store.list_generated_assets(project_id, bible_id=bible_id, asset_type=asset_type)}


@router.get("/assets/{asset_id}")
def get_asset(asset_id: str, user_id: str = Depends(get_current_user_id)):
    return assert_asset_access(asset_id, user_id)


@router.get("/projects/{project_id}/scenes/{scene_id}")
def get_short_term_context(project_id: str, scene_id: str, user_id: str = Depends(get_current_user_id)):
    assert_project_access(project_id, user_id)
    return {"project_id": project_id, "scene_id": scene_id, "context": get_scene_context(project_id, scene_id)}


@router.put("/projects/{project_id}/scenes/{scene_id}")
def put_short_term_context(project_id: str, scene_id: str, context: dict, bible_id: str, user_id: str = Depends(get_current_user_id)):
    assert_project_access(project_id, user_id)
    saved = memory_store.get_story_bible(bible_id)
    if saved is None or saved["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Story Bible not found.")
    return save_scene_context(project_id, bible_id, scene_id, context)
