# Deployment and worker scaling

The default deployment runs the FastAPI app, Redis, and a Celery worker in Docker. Generated files and the SQLite database live in the shared `appstorage` volume.

For local Windows development, activate the virtual environment and start the API with:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn anime_ai.main:app --reload --host 127.0.0.1 --port 8001 --app-dir src
```

For the production-shaped Docker deployment, copy `.env.example` to `.env`, set provider and security secrets, then run `docker compose up --build`. The default compose file installs FFmpeg in the app image and keeps media workers on separate Celery queues: `story`, `image`, `video`, `audio`, `render`, and `production`.

Scale work by queue with multiple worker processes or containers. Set `AUTH_REQUIRED=true`, provide random 32-character-or-longer `AUTH_SECRET` and `ASSET_SIGNING_SECRET`, and keep `.env` out of Git before exposing an API publicly.

The code uses local filesystem object storage and SQLite by default. For multi-node cloud production, mount shared durable object storage and migrate the repository layer to a managed PostgreSQL/pgvector service before running multiple API replicas. The current model/provider interfaces and storage path are designed for that adapter boundary; they do not silently claim that a cloud database or GPU runtime is configured.
