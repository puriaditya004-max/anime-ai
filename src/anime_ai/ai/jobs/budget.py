from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Iterator

from anime_ai.ai.jobs import store as job_store


_active_job_id: ContextVar[str | None] = ContextVar("anime_ai_active_job_id", default=None)


@contextmanager
def api_call_budget(job_id: str) -> Iterator[None]:
    token = _active_job_id.set(job_id)
    try:
        yield
    finally:
        _active_job_id.reset(token)


def reserve_provider_call() -> int | None:
    job_id = _active_job_id.get()
    return job_store.reserve_api_call(job_id) if job_id else None
