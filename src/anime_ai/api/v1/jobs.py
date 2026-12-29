from fastapi import APIRouter, HTTPException, Query, status

from anime_ai.ai.jobs import store as job_store
from anime_ai.ai.memory import store as memory_store

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _enqueue(bible_id: str, job_type: str, events_per_episode: int):
    if memory_store.get_story_bible(bible_id) is None:
        raise HTTPException(status_code=404, detail="Story Bible nahi mili.")
    job = job_store.create_job(bible_id, job_type)
    try:
        from anime_ai.workers.tasks import generate_episode_plan, generate_storyboard_plan

        task = (
            generate_episode_plan
            if job_type == "episode_plan"
            else generate_storyboard_plan
        )
        task.delay(job["job_id"], bible_id, events_per_episode)
    except Exception:
        job_store.update_job(
            job["job_id"], "failed", error="Redis/Celery queue available nahi hai."
        )
        raise HTTPException(status_code=503, detail="Job queue available nahi hai.")
    return job


@router.post("/episode-plan/{bible_id}", status_code=status.HTTP_202_ACCEPTED)
def enqueue_episode_plan(
    bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)
):
    return _enqueue(bible_id, "episode_plan", events_per_episode)


@router.post("/storyboard/{bible_id}", status_code=status.HTTP_202_ACCEPTED)
def enqueue_storyboard(
    bible_id: str, events_per_episode: int = Query(5, ge=1, le=20)
):
    return _enqueue(bible_id, "storyboard_plan", events_per_episode)


@router.get("/{job_id}")
def get_job(job_id: str):
    job = job_store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job nahi mila.")
    return job