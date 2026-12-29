from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from anime_ai.ai.memory import store as memory_store
from anime_ai.core.config import settings
from anime_ai.core.security import assert_bible_access, get_current_user_id
from anime_ai.models.registry import ModelRecord, list_models, register_model
from anime_ai.training.datasets import prepare_jsonl
from anime_ai.training.evaluation import evaluate_story_bible, evaluate_storyboard
from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan

router = APIRouter(prefix="/training", tags=["training and evaluation"])


class ModelRegistration(BaseModel):
    name: str
    version: str
    kind: str
    provider: str
    location: str = ""
    metrics: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)


@router.post("/datasets/prepare")
async def prepare_dataset(file: UploadFile = File(...), user_id: str = Depends(get_current_user_id)):
    raw = await file.read()
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Dataset file exceeds upload limit.")
    root = Path(settings.storage_dir).resolve() / "uploads" / "training"
    root.mkdir(parents=True, exist_ok=True)
    source = root / f"{uuid4().hex}_source.jsonl"
    destination = root / f"{uuid4().hex}_clean.jsonl"
    source.write_bytes(raw)
    report = prepare_jsonl(source, destination)
    source.unlink(missing_ok=True)
    return {"user_id": user_id, "cleaned_file": str(destination.relative_to(Path(settings.storage_dir).resolve()).as_posix()), "report": report.model_dump()}


@router.get("/evaluate/story/{bible_id}")
def evaluate_story(bible_id: str, user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    return evaluate_story_bible(StoryBible.model_validate(saved["story_bible"]))


@router.get("/evaluate/storyboard/{asset_id}")
def evaluate_storyboard_asset(asset_id: str, user_id: str = Depends(get_current_user_id)):
    asset = memory_store.get_generated_asset(asset_id)
    if asset is None or asset["asset_type"] != "storyboard_plan":
        raise HTTPException(status_code=404, detail="Storyboard not found.")
    assert_bible_access(asset["bible_id"], user_id)
    return evaluate_storyboard(StoryboardPlan.model_validate(asset["content"]))


@router.get("/models")
def models(user_id: str = Depends(get_current_user_id)):
    return {"models": list_models(), "user_id": user_id}


@router.post("/models")
def add_model(body: ModelRegistration, user_id: str = Depends(get_current_user_id)):
    try:
        model = register_model(ModelRecord(**body.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"registered_by": user_id, "model": model.model_dump()}
