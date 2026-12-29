from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from anime_ai.api.v1.router import api_router
from anime_ai.core.config import settings

app = FastAPI(title=settings.app_name, version="0.3.0")
app.include_router(api_router, prefix="/api/v1")

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(PROJECT_ROOT / "frontend" / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name}