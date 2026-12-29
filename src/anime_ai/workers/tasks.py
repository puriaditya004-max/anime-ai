from anime_ai.ai.episode.planner import plan_episodes_with_ai
from anime_ai.ai.jobs import store as job_store
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import build_storyboard_with_ai
from anime_ai.workers.celery_app import celery_app


@celery_app.task(name="anime_ai.generate_episode_plan")
def generate_episode_plan(job_id: str, bible_id: str, events_per_episode: int = 5):
    job_store.update_job(job_id, "running")
    try:
        saved = memory_store.get_story_bible(bible_id)
        if saved is None:
            raise KeyError(f"Story Bible nahi mili: {bible_id}")
        bible = StoryBible.model_validate(saved["story_bible"])
        plan = plan_episodes_with_ai(bible, events_per_episode=events_per_episode)
        asset = memory_store.save_generated_asset(
            bible_id, "episode_plan", plan.model_dump()
        )
        job_store.update_job(job_id, "succeeded", result_asset_id=asset["asset_id"])
        return asset
    except Exception as exc:
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.generate_storyboard_plan")
def generate_storyboard_plan(job_id: str, bible_id: str, events_per_episode: int = 5):
    job_store.update_job(job_id, "running")
    try:
        saved = memory_store.get_story_bible(bible_id)
        if saved is None:
            raise KeyError(f"Story Bible nahi mili: {bible_id}")
        from anime_ai.ai.episode.planner import plan_episodes

        bible = StoryBible.model_validate(saved["story_bible"])
        episodes = plan_episodes(bible, events_per_episode=events_per_episode)
        storyboard = build_storyboard_with_ai(episodes)
        asset = memory_store.save_generated_asset(
            bible_id, "storyboard_plan", storyboard.model_dump()
        )
        job_store.update_job(job_id, "succeeded", result_asset_id=asset["asset_id"])
        return asset
    except Exception as exc:
        job_store.update_job(job_id, "failed", error=str(exc))
        raise