from celery import Celery

from anime_ai.core.config import settings

celery_app = Celery(
    "anime_ai",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["anime_ai.workers.tasks"],
)
celery_app.conf.update(
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_routes={
        "anime_ai.generate_episode_plan": {"queue": "story"},
        "anime_ai.generate_storyboard_plan": {"queue": "story"},
        "anime_ai.generate_character_references": {"queue": "image"},
        "anime_ai.generate_shot_images": {"queue": "image"},
        "anime_ai.generate_video_clips": {"queue": "video"},
        "anime_ai.generate_audio_tracks": {"queue": "audio"},
        "anime_ai.render_timeline": {"queue": "render"},
        "anime_ai.run_production_pipeline": {"queue": "production"},
    },
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)
