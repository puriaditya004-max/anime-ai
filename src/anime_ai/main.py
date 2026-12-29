from collections import defaultdict, deque
from pathlib import Path
from threading import Lock
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from anime_ai.api.v1.router import api_router
from anime_ai.core.config import settings

app = FastAPI(title=settings.app_name, version="1.0.0", docs_url="/docs", redoc_url="/redoc")
app.include_router(api_router, prefix="/api/v1")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
_request_times = defaultdict(deque)
_rate_lock = Lock()


@app.on_event("startup")
def validate_runtime_configuration():
    settings.validate_security()


@app.middleware("http")
async def rate_limit_api(request: Request, call_next):
    if request.url.path.startswith("/api/v1/"):
        client = request.client.host if request.client else "unknown"
        now = time.monotonic()
        with _rate_lock:
            history = _request_times[client]
            while history and now - history[0] > 60:
                history.popleft()
            if len(history) >= max(1, settings.rate_limit_per_minute):
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."})
            history.append(now)
    return await call_next(request)


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(PROJECT_ROOT / "frontend" / "index.html")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": app.version,
        "authentication_required": settings.auth_required,
        "media_provider_configured": bool(settings.gemini_api_key),
    }
