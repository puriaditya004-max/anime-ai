# Blueprint Progress Audit

Audit date: 2026-12-29 UTC
Repository commit audited: 92949ab
Specification: 4-page PDF; all 31 sections read and visually reviewed.

## Milestone 0 result

No application code was changed. This file is the requested audit artifact. No paid or live provider request was made.

Existing suite: **42 passed, 1 failed**. Pytest 9.2.0 ran with Python 3.12.10 using the repository virtual environment's site-packages because that venv's Python launcher points to a missing Windows Store Python.

Pytest invocation: pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])

Actual result:
~~~text
..................F........................                              [100%]
1 failed, 42 passed, 3 warnings in 2.65s
FAILED tests/test_story.py::test_check_bible_flags_unknown_names_and_duplicates
~~~

The 3 warnings are dependency/application deprecations (opentelemetry._logs and FastAPI on_event).

## Section-by-section status

| # | Blueprint section | Status | Evidence (file and existing test coverage) |
|---:|---|---|---|
| 1 | Product Vision | PARTIAL | README.md, src/anime_ai/workers/tasks.py; no end-to-end test. |
| 2 | Master Architecture | PARTIAL | src/anime_ai/api/v1/router.py, src/anime_ai/workers/celery_app.py; no integration test across stages. |
| 3 | Input Layer | PARTIAL | src/anime_ai/ai/input/{detector,extractors,pipeline,vision}.py, src/anime_ai/api/v1/story.py; tests/test_input.py covers TXT, DOCX, unknown type and one upload. Scanned PDF, image understanding and manga sequencing have no test. |
| 4 | Story Brain | PARTIAL | src/anime_ai/ai/story/{schema,parser,merge}.py; tests/test_story.py covers parsing/merge, with one failing duplicate-warning assertion. |
| 5 | Story Graph | PARTIAL | src/anime_ai/ai/story/graph.py, src/anime_ai/api/v1/story.py; no graph test. |
| 6 | World Memory | PARTIAL | src/anime_ai/ai/world/{schema,engine}.py, src/anime_ai/api/v1/world.py; world data is derived from a Story Bible, not yet used in generation/continuity; no test. |
| 7 | Character Engine | PARTIAL | src/anime_ai/ai/character/engine.py, src/anime_ai/ai/image/engine.py; name-based profiles/reference packs, no stable character ID; no test. |
| 8 | Character Consistency Engine | PARTIAL | src/anime_ai/ai/image/engine.py, src/anime_ai/ai/critic/media.py, src/anime_ai/workers/tasks.py; retries exist, but failed final images are still saved; no test. |
| 9 | Anime Director AI | PARTIAL | src/anime_ai/ai/director/engine.py, src/anime_ai/api/v1/director.py; the active package path is rule-based; no test. |
| 10 | Episode Engine | PARTIAL | src/anime_ai/ai/episode/planner.py; AI planner exists but full pipeline does not call it; no test. |
| 11 | Storyboard Engine | PARTIAL | src/anime_ai/ai/storyboard/engine.py; rule-based path creates one 45s shot per scene; no test. |
| 12 | Visual Generation Engine | PARTIAL | src/anime_ai/ai/image/engine.py; shot and character reference generation exist, but no distinct background/prop/pose/expression engines or shared style setting; no test. |
| 13 | Motion Engine | PARTIAL | src/anime_ai/ai/motion/engine.py; motion prompt exists, but current sound-list concatenation raises TypeError; no test. |
| 14 | Video Engine | PARTIAL | src/anime_ai/ai/video/engine.py, src/anime_ai/ai/router/media.py; generation is capped at 3-15s while scene timelines default to 45s; no test. |
| 15 | Critic AI | PARTIAL | src/anime_ai/ai/critic/media.py, src/anime_ai/workers/tasks.py; image checks cover only part of the blueprint and do not gate failed assets; no test. |
| 16 | Audio Blueprint | PARTIAL | src/anime_ai/ai/audio/{engine,planner}.py, src/anime_ai/rendering/ffmpeg.py; voice/music paths exist, SFX are procedural noise/sweeps, and mixing has no dialogue ducking; no test. |
| 17 | Lip Sync | PARTIAL | src/anime_ai/ai/lipsync/engine.py, src/anime_ai/api/v1/production.py; produces estimated viseme cues, not mouth animation; no test. |
| 18 | Editor AI | PARTIAL | src/anime_ai/ai/production/plans.py, src/anime_ai/rendering/ffmpeg.py, frontend/index.html; basic timeline/concatenation only, no timeline editor or full transition/audio controls; no test. |
| 19 | Final Render | PARTIAL | src/anime_ai/rendering/ffmpeg.py; MP4 path exists, opening/ending fields are unused, and no ffprobe output validation exists; no render test. |
| 20 | Memory Architecture | PARTIAL | src/anime_ai/ai/memory/{store,context,retrieval,assets}.py; SQLite, short-term context and keyword search exist; no vector retrieval; no tests for the new memory paths. |
| 21 | Model Architecture | PARTIAL | src/anime_ai/ai/router/{model_router,media}.py, src/anime_ai/models/registry.py; interfaces exist, but only Gemini is an implemented provider and registry entries do not drive routing; tests/test_llm.py covers only fake text adapter behavior. |
| 22 | Training System | BLOCKED | src/anime_ai/training/{datasets,evaluation}.py, src/anime_ai/api/v1/training.py; cleaning/evaluation/registry scaffolding exists, but no annotation or fine-tuning runner. Training needs user data and GPU resources. |
| 23 | Database Blueprint | PARTIAL | src/anime_ai/ai/memory/store.py, src/anime_ai/services/identity.py, migrations/001_core_schema.sql; runtime is SQLite and does not persist the full episode/scene/shot relational model; no DB adapter test. |
| 24 | Backend Blueprint | PARTIAL | src/anime_ai/api/v1/, src/anime_ai/services/identity.py; major API groups exist, but scene/shot/audio/render service boundaries are incomplete; tests cover only input, LLM, story and health. |
| 25 | Job System | PARTIAL | src/anime_ai/workers/{celery_app,tasks}.py, src/anime_ai/ai/jobs/store.py, src/anime_ai/api/v1/jobs.py; Celery jobs exist, but no resume/checkpoint, per-shot progress, or run-level API-call budget; no worker tests. |
| 26 | Infrastructure | PARTIAL | Dockerfile, docker-compose.yml, docker-compose.gpu.yml, infrastructure/README.md; Docker/Redis files exist but clean-clone deployment was not run; no cloud object-storage adapter. |
| 27 | Security | PARTIAL | src/anime_ai/core/security.py, src/anime_ai/services/identity.py, src/anime_ai/api/v1/media.py, src/anime_ai/main.py; auth/project checks/signed URLs/rate limit exist, but there are no security tests, secrets are not encrypted at rest, and the limiter is process-local. |
| 28 | Complete Software Folder Blueprint | PARTIAL | frontend/index.html, src/anime_ai/, migrations/, training/, evaluation/, monitoring/, infrastructure/; several editor UIs and storage/database adapters are absent. |
| 29 | Development Roadmap | MISSING | No tracked implementation roadmap matching the 13 phases; the source PDF is the only complete roadmap. |
| 30 | Final Product Flow | PARTIAL | src/anime_ai/workers/tasks.py, src/anime_ai/ai/director/engine.py, src/anime_ai/rendering/ffmpeg.py; a full-pipeline task is wired but not proven end-to-end and has the issues below; no E2E test. |
| 31 | Strategic Recommendation | PARTIAL | src/anime_ai/ai/router/, src/anime_ai/training/; adapters and training scaffolding follow the replaceable-model direction, while memory/critic/production requirements remain incomplete; no strategic-flow test. |

## Confirmed known issues for Milestone 1

1. **Motion prompt crashes on list-valued sound cues.** motion_prompt() concatenates shot.sound (a list) with strings. Evidence: src/anime_ai/ai/motion/engine.py. No existing test covers it.
2. **Generated clip duration cannot meet the current timeline duration.** PlannedScene.duration_seconds defaults to 45s; the provider clamps generated video to 3-15s; the timeline still budgets the shot duration. Evidence: src/anime_ai/ai/episode/planner.py, src/anime_ai/ai/router/media.py, src/anime_ai/ai/production/plans.py. No duration test.
3. **Dialogue speakers are ignored downstream.** Timeline subtitle speakers are selected by character index; _generate_audio() also picks a character by line index; lip-sync picks the first shot character. Evidence: src/anime_ai/ai/production/plans.py, src/anime_ai/workers/tasks.py, src/anime_ai/ai/lipsync/engine.py. No test.
4. **Scenery-only shots fail image critique.** character_reference and location are mandatory checks. Evidence: src/anime_ai/ai/critic/media.py. No critic test.
5. **Three failed image attempts still produce a saved, usable asset.** The last attempt is saved with its failed critic report; there is no needs_review state and the render path does not reject it. Evidence: src/anime_ai/workers/tasks.py, src/anime_ai/ai/memory/assets.py, src/anime_ai/rendering/ffmpeg.py. No test.
6. **Duplicate warning test fails on case.** check_bible() emits “Duplicate character: ...”; the test searches for lowercase “duplicate” case-sensitively. Evidence: src/anime_ai/ai/story/parser.py, tests/test_story.py::test_check_bible_flags_unknown_names_and_duplicates. Test output above.
7. **Full pipeline bypasses AI planners.** create_director_package() calls deterministic plan_episodes() and build_storyboard(); it does not call the AI variants or log fallback. Evidence: src/anime_ai/ai/director/engine.py, src/anime_ai/workers/tasks.py. No director test.
8. **Reference images are not selected by shot pose/emotion.** The worker stores only the first character reference found, despite generating multiple views. Evidence: src/anime_ai/workers/tasks.py. No test.
9. **World context is not fed into shot prompts or continuity.** World Bible is derivable/savable, but image prompting and continuity checks operate without it. Evidence: src/anime_ai/ai/world/engine.py, src/anime_ai/ai/image/engine.py, src/anime_ai/ai/critic/continuity.py. No test.
10. **Audio timeline fidelity is incomplete.** AudioClip.gain is not applied, generated music duration is only prompt text (Lyria 4's documented range is about 45s-5m), and no dialogue ducking exists. Evidence: src/anime_ai/ai/audio/engine.py, src/anime_ai/ai/production/plans.py, src/anime_ai/rendering/ffmpeg.py. No audio/render tests.
11. **Opening/ending and measured render properties are not verified.** Timeline fields exist but render_timeline() ignores opening_path/ending_path; no ffprobe assertion checks duration, resolution, fps, or audio stream. Evidence: src/anime_ai/ai/production/plans.py, src/anime_ai/rendering/ffmpeg.py. No render test.
12. **Pipeline resume/idempotency and cost controls are absent.** Re-running generation can regenerate existing assets; jobs have only coarse status and media calls have no run-level cap/backoff. Evidence: src/anime_ai/workers/tasks.py, src/anime_ai/ai/jobs/store.py, src/anime_ai/ai/router/media.py. No worker tests.
13. **PostgreSQL and object storage are not runtime adapters.** migrations/001_core_schema.sql is not wired into the SQLite store; media is local filesystem. Evidence: src/anime_ai/ai/memory/store.py, src/anime_ai/ai/memory/assets.py, infrastructure/README.md. No adapter tests.
14. **Docker build context can include local secrets.** .dockerignore is absent, Dockerfile runs COPY . ., and .env exists locally (it is ignored by Git but Git ignores do not filter Docker context). .env was not opened or tracked in this audit. Evidence: .dockerignore absent, Dockerfile, .gitignore. No Docker test.
15. **Interactions requests use server-side storage by default.** _call() does not send store: false; current official Interactions docs state storage is on by default. Evidence: src/anime_ai/ai/router/media.py. No provider test for privacy request fields.
16. **The repository venv launcher is broken on this machine.** .venv/pyvenv.cfg points to a missing Windows Store Python, so .\.venv\Scripts\python.exe -m pytest fails before collecting tests. The audit used the installed Codex Python runtime plus the existing venv site-packages; no dependencies were installed. No application code change.

## Official Gemini documentation check

Model IDs currently present in src/anime_ai/core/config.py were checked against Google's official docs on 2026-12-29:

- Text/vision: gemini-3.8-flash is listed as stable and accepts image input with text output: [Gemini 3.8 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash).
- Image: gemini-nano-banana-3; Interactions image output and reference-image support are documented. The API allows up to 14 reference images overall with a per-category character/object split; this code currently sends at most 6: [Image generation](https://ai.google.dev/gemini-api/docs/image-generation).
- Video: gemini-omni-1.2-flash; documented duration is whole seconds from 3 to 15, and up to 6 reference images. The code's duration string format and raw REST steps[].content[] extraction match the docs; the 45s scene mismatch is a separate application bug: [Omni video docs](https://ai.google.dev/gemini-api/docs/omni).
- Speech: gemini-3.8-flash-tts; v1beta, user_input text, speech_metadata, and generation_config.speech_config are documented. The current one-voice request shape matches: [TTS docs](https://ai.google.dev/gemini-api/docs/speech-generation).
- Music: lyria-4; current docs describe roughly 45 seconds to 5 minutes and paid-tier access. The current app asks for about 15 seconds for short shots, below that documented range: [Lyria 4](https://ai.google.dev/gemini-api/docs/models/lyria-4).
- Interactions requests use v1beta; the official docs say store defaults to true: [Interactions API](https://ai.google.dev/gemini-api/docs/interactions-overview).

These are documentation checks only. No real provider call was made, so runtime account access, quotas, and live responses remain unverified.

## M0 exit

Next milestone is Milestone 1 (known bugs). Per the requested workflow, wait for the user to say continue before changing application code.
