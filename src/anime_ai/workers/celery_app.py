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
)