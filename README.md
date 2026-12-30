# Anime AI Studio

A story-to-anime production workspace with a FastAPI backend, browser dashboard, Celery jobs, local media storage, and pluggable AI providers.

## Blueprint coverage

The repository implements the main production path:

- Text, document, PDF, and manga/manhwa page ingestion, including OCR and image understanding.
- Structured Story Bible extraction, story graph, character/world memory, episode and scene planning.
- Director package, storyboard shots, image prompts, motion prompts, and audio plans.
- Optional Gemini-backed character references, shot images, video clips, dialogue speech, and original scene-matched music.
- Fixed per-character voice profiles, measured dialogue duration, subtitle/viseme timing, original procedural sound effects, and dialogue ducking in the FFmpeg mix.
- Media critic feedback, asset metadata and generation records, project/user ownership, and signed media URLs.
- Celery job queues, an FFmpeg timeline renderer, subtitles, audio mixing and dialogue ducking, fade transitions, color grades, optional opening/ending media, and FFprobe checks for duration, resolution, frame rate, and audio stream.
- Dataset intake, model registry/evaluation records, migration reference schema, Docker deployment, and monitoring events.

This is an extensible application baseline, not a turnkey studio render service. AI generation needs a working provider key and model access. Rendering needs generated media plus FFmpeg and FFprobe; completed MP4 duration and audio/video stream timing are checked against the timeline with a 0.2-second tolerance. Lip-sync uses measured speech duration to produce timing/viseme cues; real mouth animation needs a backend choice and is not wired yet. SFX use original procedural recipes for registered common cues. SQLite and local filesystem storage are used by the current repository layer. PostgreSQL/cloud object storage and multi-node production adapters remain deployment work.

## Run locally on Windows

From the repository root in PowerShell:

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
~~~

Set GEMINI_API_KEY in .env if you want AI generation. Start Redis and the API:

~~~powershell
docker compose up -d redis
uvicorn anime_ai.main:app --reload --host 127.0.0.1 --port 8001 --app-dir src
~~~

In a second terminal, start the worker:

~~~powershell
.\.venv\Scripts\Activate.ps1
celery -A anime_ai.workers.celery_app:celery_app worker --loglevel=INFO --queues=story,image,video,audio,render,production
~~~

Open http://127.0.0.1:8001. API docs are at /docs; health is /health. FFmpeg and FFprobe must be installed and available on PATH, or set FFMPEG_PATH and FFPROBE_PATH.

## Docker

Copy .env.example to .env, configure provider/security values, then run:

~~~powershell
docker compose up --build
~~~

The API is on port 8000. Docker starts Redis and a worker for all queues. The optional docker-compose.gpu.yml is only for custom workers that actually use a local GPU; the default Gemini adapter makes remote API calls and does not use that GPU.

## Authentication and deployment settings

Local development defaults to AUTH_REQUIRED=false. Before exposing the service, set ENVIRONMENT=production, AUTH_REQUIRED=true, and use separate random secrets of at least 32 characters for AUTH_SECRET and ASSET_SIGNING_SECRET. Never commit .env.

Uploads default to 50 MiB. The API currently stores metadata in SQLite and media on the configured local storage volume. A multi-replica deployment needs a shared media store and a database repository adapter; the SQL migration file documents the intended relational schema.

## Typical API flow

1. Register or log in at POST /api/v1/auth/register or POST /api/v1/auth/login.
2. Create a project with POST /api/v1/story/projects.
3. Parse story text with POST /api/v1/story/parse-text, or upload a document to /api/v1/story/parse. Manga pages can be sent as multipart files to /api/v1/story/parse-images.
4. Create a director package with POST /api/v1/director/plan/{bible_id}; it saves storyboard, world/graph, image/motion/audio, lip-sync cue, and timeline assets. Or queue the full run at /api/v1/generation/full-pipeline/{bible_id}.
5. Poll /api/v1/jobs/{job_id}. Generated assets are listed under /api/v1/memory/projects/{project_id}/assets; project memory search is /api/v1/memory/projects/{project_id}/search.

Protected routes accept Authorization: Bearer <access_token>. When AUTH_REQUIRED=false, the dashboard can use local mode for development.

## Provider notes

The Gemini adapter uses the model IDs configured in .env and requires access to those models in the user's API project. Audio/music and video generation can have separate availability, quota, and billing requirements. A missing provider key returns a clear provider error instead of generating placeholder video.

## Repository checks

Static imports and OpenAPI loading can be checked with the project Python environment. The existing test suite can be run with pytest when you want to validate behavior beyond startup.
