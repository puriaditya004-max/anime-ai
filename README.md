# Anime AI

Story -> Anime production pipeline. Roadmap: Phase 01 (Input + Story Parser) se start.

## Local setup (Windows / PowerShell)

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    Copy-Item .env.example .env
    docker compose up -d
    uvicorn anime_ai.main:app --reload --app-dir src

Health check: http://127.0.0.1:8000/health

## Tests

    pytest
