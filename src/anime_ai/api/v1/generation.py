from fastapi import APIRouter, Depends, HTTPException, status

from anime_ai.ai.jobs import store as job_store
from anime_ai.core.security import assert_asset_access, assert_bible_access, get_current_user_id

router = APIRouter(prefix="/generation", tags=["generation"])


def _queue(asset_id: str, asset_type: str, job_type: str, task_name: str, user_id: str):
    asset = assert_asset_access(asset_id, user_id)
    if asset["asset_type"] != asset_type:
        raise HTTPException(status_code=404, detail=f"{asset_type} asset not found.")
    job = job_store.create_job(asset["bible_id"], job_type)
    try:
        from anime_ai.workers import tasks
        task = getattr(tasks, task_name)
        task.delay(job["job_id"], asset["bible_id"], asset_id)
    except Exception:
        job_store.update_job(job["job_id"], "failed", error="Redis/Celery queue is unavailable.")
        raise HTTPException(status_code=503, detail="Job queue is unavailable.") from None
    return job


@router.post("/character-references/{bible_id}", status_code=status.HTTP_202_ACCEPTED)
def generate_character_references(bible_id: str, user_id: str = Depends(get_current_user_id)):
    assert_bible_access(bible_id, user_id)
    job = job_store.create_job(bible_id, "character_references")
    try:
        from anime_ai.workers.tasks import generate_character_references as task
        task.delay(job["job_id"], bible_id, "")
    except Exception:
        job_store.update_job(job["job_id"], "failed", error="Redis/Celery queue is unavailable.")
        raise HTTPException(status_code=503, detail="Job queue is unavailable.") from None
    return job


@router.post("/images/{storyboard_asset_id}", status_code=status.HTTP_202_ACCEPTED)
def generate_images(storyboard_asset_id: str, user_id: str = Depends(get_current_user_id)):
    return _queue(storyboard_asset_id, "storyboard_plan", "image_generation", "generate_shot_images", user_id)


@router.post("/videos/{storyboard_asset_id}", status_code=status.HTTP_202_ACCEPTED)
def generate_videos(storyboard_asset_id: str, user_id: str = Depends(get_current_user_id)):
    return _queue(storyboard_asset_id, "storyboard_plan", "video_generation", "generate_video_clips", user_id)


@router.post("/audio/{storyboard_asset_id}", status_code=status.HTTP_202_ACCEPTED)
def generate_audio(storyboard_asset_id: str, user_id: str = Depends(get_current_user_id)):
    return _queue(storyboard_asset_id, "storyboard_plan", "audio_generation", "generate_audio_tracks", user_id)


@router.post("/render/{timeline_asset_id}", status_code=status.HTTP_202_ACCEPTED)
def render_video(timeline_asset_id: str, user_id: str = Depends(get_current_user_id)):
    return _queue(timeline_asset_id, "timeline_manifest", "render", "render_timeline_job", user_id)


@router.post("/full-pipeline/{bible_id}", status_code=status.HTTP_202_ACCEPTED)
def run_full_pipeline(bible_id: str, user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    job = job_store.create_job(bible_id, "full_pipeline")
    try:
        from anime_ai.workers.tasks import run_production_pipeline
        run_production_pipeline.delay(job["job_id"], bible_id)
    except Exception:
        job_store.update_job(job["job_id"], "failed", error="Redis/Celery queue is unavailable.")
        raise HTTPException(status_code=503, detail="Job queue is unavailable.") from None
    return {**job, "project_id": saved["project_id"]}
