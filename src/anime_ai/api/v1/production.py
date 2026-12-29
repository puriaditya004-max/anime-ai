from fastapi import APIRouter, HTTPException

from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.production.plans import (
    build_audio_plan,
    build_image_plan,
    build_motion_plan,
    build_timeline,
)
from anime_ai.ai.storyboard.engine import StoryboardPlan

router = APIRouter(prefix="/production", tags=["production"])


def _load_storyboard(asset_id: str):
    asset = memory_store.get_generated_asset(asset_id)
    if asset is None or asset["asset_type"] != "storyboard_plan":
        raise HTTPException(status_code=404, detail="Storyboard nahi mili.")
    return asset, StoryboardPlan.model_validate(asset["content"])


@router.post("/image-plan/{storyboard_asset_id}")
def create_image_plan(storyboard_asset_id: str):
    asset, storyboard = _load_storyboard(storyboard_asset_id)
    result = build_image_plan(storyboard).model_dump()
    saved = memory_store.save_generated_asset(
        asset["bible_id"], "image_generation_plan", result
    )
    return {**saved, "image_plan": result}


@router.post("/motion-plan/{storyboard_asset_id}")
def create_motion_plan(storyboard_asset_id: str):
    asset, storyboard = _load_storyboard(storyboard_asset_id)
    result = build_motion_plan(storyboard).model_dump()
    saved = memory_store.save_generated_asset(asset["bible_id"], "motion_plan", result)
    return {**saved, "motion_plan": result}


@router.post("/audio-plan/{storyboard_asset_id}")
def create_audio_plan(storyboard_asset_id: str):
    asset, storyboard = _load_storyboard(storyboard_asset_id)
    result = build_audio_plan(storyboard).model_dump()
    saved = memory_store.save_generated_asset(asset["bible_id"], "audio_plan", result)
    return {**saved, "audio_plan": result}


@router.post("/timeline/{storyboard_asset_id}")
def create_timeline(storyboard_asset_id: str, audio_asset_id: str | None = None):
    asset, storyboard = _load_storyboard(storyboard_asset_id)
    audio_plan = None
    if audio_asset_id:
        audio_asset = memory_store.get_generated_asset(audio_asset_id)
        if (
            audio_asset is None
            or audio_asset["asset_type"] != "audio_plan"
            or audio_asset["bible_id"] != asset["bible_id"]
        ):
            raise HTTPException(status_code=404, detail="Matching audio plan nahi mila.")
        from anime_ai.ai.audio.planner import AudioPlan

        audio_plan = AudioPlan.model_validate(audio_asset["content"])
    result = build_timeline(storyboard, audio_plan).model_dump()
    saved = memory_store.save_generated_asset(
        asset["bible_id"], "timeline_manifest", result
    )
    return {**saved, "timeline": result}