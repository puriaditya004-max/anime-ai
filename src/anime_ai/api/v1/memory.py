from fastapi import APIRouter, HTTPException, Query

from anime_ai.ai.memory import store as memory_store

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/projects/{project_id}/entities")
def get_project_entities(
    project_id: str,
    entity_type: str | None = Query(None),
):
    if not any(p["project_id"] == project_id for p in memory_store.list_projects()):
        raise HTTPException(status_code=404, detail="Project nahi mila.")
    return {
        "project_id": project_id,
        "entities": memory_store.list_project_memory(project_id, entity_type),
    }


@router.get("/projects/{project_id}/assets")
def get_project_assets(
    project_id: str,
    bible_id: str | None = Query(None),
    asset_type: str | None = Query(None),
):
    if not any(p["project_id"] == project_id for p in memory_store.list_projects()):
        raise HTTPException(status_code=404, detail="Project nahi mila.")
    return {
        "project_id": project_id,
        "assets": memory_store.list_generated_assets(
            project_id, bible_id=bible_id, asset_type=asset_type
        ),
    }


@router.get("/assets/{asset_id}")
def get_asset(asset_id: str):
    asset = memory_store.get_generated_asset(asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset nahi mila.")
    return asset