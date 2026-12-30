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

## Milestone 1 result

M1 completed: the six listed defects now have regression coverage and fixes. All 51 tests pass.

Full-suite invocation: pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])

Actual result:
~~~text
...................................................                      [100%]
51 passed, 3 warnings in 2.53s
~~~

The warnings remain dependency/FastAPI deprecations. One earlier targeted run accidentally reached the configured music provider because the speaker test retained its default emotion; the provider returned HTTP 429 and produced no audio. The test now disables that path, and the final focused and full-suite runs passed without provider requests. No approved live test was run.

## Milestone 2 result

M2 completed: the full director package now calls the AI episode and storyboard planners, logs rule-based fallback when either fails, and normalizes each scene to 3-10 second shots whose durations preserve the scene total. Camera/lighting fields are always populated; dialogue is restored exactly from the planned scene and assigned once.

Full-suite invocation: pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])

Actual result:
~~~text
........................................................                 [100%]
56 passed, 3 warnings in 2.47s
~~~

Fake-LLM tests cover both planner calls, both fallback logs, and duration/dialogue normalization. No provider request was made. Gemini 3.8 Flash structured-output support and the Python SDK Pydantic response_schema configuration were checked against current official docs: https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash and https://googleapis.github.io/python-genai/.

## Section-by-section status

| # | Blueprint section | Status | Evidence (file and existing test coverage) |
|---:|---|---|---|
| 1 | Product Vision | PARTIAL | README.md, src/anime_ai/workers/tasks.py; no end-to-end test. |
| 2 | Master Architecture | PARTIAL | src/anime_ai/api/v1/router.py, src/anime_ai/workers/celery_app.py; no integration test across stages. |
| 3 | Input Layer | PARTIAL | src/anime_ai/ai/input/{detector,extractors,pipeline,vision}.py, src/anime_ai/api/v1/story.py; tests/test_input.py covers TXT, DOCX, unknown type and one upload. Scanned PDF, image understanding and manga sequencing have no test. |
| 4 | Story Brain | PARTIAL | src/anime_ai/ai/story/{schema,parser,merge}.py assigns deterministic character IDs from story title and canonical name; tests/test_milestone3_memory_world.py covers stable IDs and preserves supplied IDs. Broader story-brain requirements remain. |
| 5 | Story Graph | PARTIAL | src/anime_ai/ai/story/graph.py, src/anime_ai/api/v1/story.py; no graph test. |
| 6 | World Memory | PARTIAL | src/anime_ai/ai/world/engine.py and src/anime_ai/workers/tasks.py add world/location/rule context and prior saved-shot continuity to image prompts and critic review; tests/test_milestone3_memory_world.py covers prompt context and worker flow. Broader cross-episode world checks remain. |
| 7 | Character Engine | PARTIAL | src/anime_ai/ai/story/schema.py and src/anime_ai/ai/character/engine.py assign stable character IDs and place them in reference packs; tests/test_milestone3_memory_world.py covers both. Reference generation still depends on the configured image provider. |
| 8 | Character Consistency Engine | PARTIAL | src/anime_ai/ai/image/references.py and src/anime_ai/workers/tasks.py select pose/emotion references by shot; src/anime_ai/ai/critic/media.py compares generated images with up to four references. tests/test_milestone3_memory_world.py covers selection and critic forwarding; remaining section-8 features are incomplete. |
| 9 | Anime Director AI | PARTIAL | src/anime_ai/ai/director/engine.py now uses both AI planners and logs rule-based fallback; tests/test_milestone2_director.py covers the AI path and both fallback cases. Wider directing behavior remains. |
| 10 | Episode Engine | PARTIAL | src/anime_ai/ai/episode/planner.py validates positive finite scene duration and the full package now calls plan_episodes_with_ai; tests/test_milestone2_director.py uses a fake planner. Further episode planning features remain. |
| 11 | Storyboard Engine | PARTIAL | src/anime_ai/ai/storyboard/engine.py reconciles dialogue to source scenes and balances durations into 3-10s shots; tests/test_milestone2_director.py covers AI and rule paths. Advanced shot-level director detail remains. |
| 12 | Visual Generation Engine | PARTIAL | src/anime_ai/ai/image/{engine,planner}.py, src/anime_ai/workers/tasks.py and core/config.py generate shot, character pose/expression reference, background and prop images under VISUAL_STYLE; refs feed shot generation and critic. tests/test_milestone5_visual_motion_critic.py covers planning, style propagation and background/prop worker generation. Provider quality and style consistency are not live-verified. |
| 13 | Motion Engine | PARTIAL | src/anime_ai/ai/motion/{engine,planner}.py plans character action, camera and detected environment motion cues and carries the shared style into video prompts; tests/test_milestone1_bugs.py::test_motion_prompt_accepts_multiple_sound_cues and tests/test_milestone5_visual_motion_critic.py::test_motion_plan_and_prompt_include_character_camera_and_environment_motion. Motion planning is rule-based and generated video quality is not live-verified. |
| 14 | Video Engine | PARTIAL | src/anime_ai/ai/router/media.py now retries transient provider failures with exponential backoff; every attempt counts against the job cap. tests/test_milestone4_reliability.py covers retry timing and per-attempt accounting. Video generation remains unverified live. |
| 15 | Critic AI | PARTIAL | src/anime_ai/ai/critic/{media,video}.py and src/anime_ai/workers/tasks.py review character identity, face, clothing, pose, action, background, objects, lighting, camera and continuity; videos are sampled with FFmpeg and each frame is reviewed. Failed final video attempts are marked needs_review and block rendering until approved. tests/test_milestone5_visual_motion_critic.py covers all checks, frame sampling, video retry, review gate and approval. Live model judgments and real generated-video FFmpeg sampling remain unverified. |
| 16 | Audio Blueprint | PARTIAL | src/anime_ai/ai/audio/{engine,planner}.py measures WAV duration (or uses FFprobe), persists per-line timings and fixed character voices; scene music prompts include action/emotion/location/sound; common SFX use original layered procedural recipes; src/anime_ai/rendering/ffmpeg.py applies category gains and dialogue sidechain ducking. tests/test_milestone6_audio_lipsync.py and tests/test_milestone1_bugs.py cover duration, mapping, SFX and filter graph. No licensed SFX sample library is bundled; unsupported cues fail clearly. |
| 17 | Lip Sync | BLOCKED | src/anime_ai/ai/lipsync/engine.py builds measured-audio-aligned viseme tracks and punctuation pauses; tests/test_milestone6_audio_lipsync.py covers timing. Real mouth animation is not wired because the user must select a backend from the verified options in the M6 result below. |
| 18 | Editor AI | PARTIAL | src/anime_ai/ai/production/plans.py and src/anime_ai/rendering/ffmpeg.py support contiguous timed clips, fade transitions, color grades, opening/ending media, and audio/subtitle offsets; tests/test_milestone7_render.py covers these controls. A visual timeline editor and per-shot controls are still absent. |
| 19 | Final Render | PARTIAL | src/anime_ai/rendering/ffmpeg.py renders opening, shot and ending media, mixes audio, offsets subtitles, then validates MP4 duration and audio/video stream duration (≤0.2s), resolution, fps and audio presence with FFprobe; src/anime_ai/workers/tasks.py binds measured audio assets to their timeline cues. Mocked coverage passes in tests/test_milestone7_render.py; its real FFmpeg/FFprobe integration test is skipped because neither executable is installed/resolvable in this environment. End-to-end generation with live AI assets remains unverified. |
| 20 | Memory Architecture | PARTIAL | src/anime_ai/ai/memory/{store,context,retrieval,assets}.py adds a retriever/embedding interface, persistent SQLite vectors and cosine retrieval; keyword search remains fallback. Vector mode is opt-in with MEMORY_VECTOR_ENABLED=true and a Gemini key. tests/test_milestone3_memory_world.py covers fake embeddings and SQLite cache. |
| 21 | Model Architecture | PARTIAL | src/anime_ai/ai/router/{model_router,media}.py, src/anime_ai/models/registry.py; interfaces exist, but only Gemini is an implemented provider and registry entries do not drive routing; tests/test_llm.py covers only fake text adapter behavior. |
| 22 | Training System | BLOCKED | src/anime_ai/training/{datasets,evaluation}.py, src/anime_ai/api/v1/training.py; cleaning/evaluation/registry scaffolding exists, but no annotation or fine-tuning runner. Training needs user data and GPU resources. |
| 23 | Database Blueprint | PARTIAL | src/anime_ai/ai/memory/store.py, src/anime_ai/services/identity.py, migrations/001_core_schema.sql; runtime is SQLite and does not persist the full episode/scene/shot relational model; no DB adapter test. |
| 24 | Backend Blueprint | PARTIAL | src/anime_ai/api/v1/media.py adds an authenticated asset-approval route using assert_asset_access; tests/test_milestone1_bugs.py covers the route. Broader service boundaries remain incomplete. |
| 25 | Job System | PARTIAL | src/anime_ai/workers/tasks.py resumes from saved plans/assets and reports per-shot states; src/anime_ai/ai/jobs/{store,budget}.py persists progress and atomically enforces MAX_API_CALLS_PER_RUN (default 200); GET /api/v1/jobs/{job_id} returns progress and usage. tests/test_milestone4_reliability.py covers reuse, resume, retries, cap and API fields. |
| 26 | Infrastructure | PARTIAL | Dockerfile, docker-compose.yml, docker-compose.gpu.yml; clean-clone deployment was not run and no cloud object-storage adapter exists. |
| 27 | Security | PARTIAL | src/anime_ai/core/security.py, src/anime_ai/services/identity.py and src/anime_ai/api/v1/media.py; approval checks asset access. Wider security coverage, at-rest secret handling and distributed rate limiting remain. |
| 28 | Complete Software Folder Blueprint | PARTIAL | frontend/index.html, src/anime_ai/, migrations/, training/, evaluation/, monitoring/, infrastructure/; several editor UIs and storage/database adapters are absent. |
| 29 | Development Roadmap | MISSING | No tracked implementation roadmap matching the 13 phases; the source PDF is the only complete roadmap. |
| 30 | Final Product Flow | PARTIAL | src/anime_ai/workers/tasks.py; M1 regressions are covered by tests/test_milestone1_bugs.py, but the full story-to-MP4 path is not yet proven end-to-end. |
| 31 | Strategic Recommendation | PARTIAL | src/anime_ai/ai/router/, src/anime_ai/training/; adapters and training scaffolding follow the replaceable-model direction, while memory/critic/production requirements remain incomplete; no strategic-flow test. |

## Milestone 1 bug outcomes and remaining audit findings

1. **RESOLVED: motion sound cues.** motion_prompt() joins list-valued sound cues before searching; tests/test_milestone1_bugs.py::test_motion_prompt_accepts_multiple_sound_cues passes.
2. **RESOLVED: long scene duration mismatch.** Rule-based and AI storyboard paths split 45s shots into segments at or below the provider 15s cap without losing total planned duration; tests/test_milestone1_bugs.py::test_45_second_scene_is_split_to_supported_video_durations passes.
3. **RESOLVED: dialogue speaker mapping.** Subtitles, audio plans, voice selection and lip-sync tracks honor dialogue_speakers with a character fallback; tests/test_milestone1_bugs.py::test_dialogue_speakers_are_used_by_subtitles_audio_plan_lipsync_and_voice passes.
4. **RESOLVED: scenery critique requirements.** Character and location checks are included only when those facts exist; tests/test_milestone1_bugs.py::test_critic_allows_scenery_without_character_or_location passes.
5. **RESOLVED: failed image review gate.** The third failed image is marked needs_review; video generation and final rendering reject it until approval, and POST /api/v1/media/{asset_id}/approve persists approval; tests/test_milestone1_bugs.py covers retry metadata, render blocking, API approval and store persistence.
6. **RESOLVED: duplicate warning case.** check_bible() now emits a lowercase duplicate warning; tests/test_story.py::test_check_bible_flags_unknown_names_and_duplicates passes.
7. **RESOLVED in M2: full pipeline planner path.** create_director_package() calls the AI episode and storyboard planners; each rule-based fallback emits a warning. Tests/test_milestone2_director.py covers the success path and both fallbacks.
8. **RESOLVED in M3: reference selection by shot pose/emotion.** References are keyed by stable character ID, selected by pose/emotion and supplied to both image generation and the critic. Evidence: src/anime_ai/ai/image/references.py and src/anime_ai/workers/tasks.py; tests/test_milestone3_memory_world.py covers selection and worker forwarding.
9. **RESOLVED in M3: world context in image generation and review.** The world bible, matching location, rules and earlier saved shot summaries are passed into image prompts and critic review. Evidence: src/anime_ai/ai/world/engine.py, src/anime_ai/ai/image/engine.py and src/anime_ai/ai/critic/media.py; tests/test_milestone3_memory_world.py covers world and prior-shot context.
10. **Audio timeline fidelity is incomplete.** AudioClip.gain is not applied, generated music duration is only prompt text (Lyria 4's documented range is about 45s-5m), and no dialogue ducking exists. Evidence: src/anime_ai/ai/audio/engine.py, src/anime_ai/ai/production/plans.py, src/anime_ai/rendering/ffmpeg.py. No audio/render tests.
11. **RESOLVED in M7: opening/ending and measured render properties.** render_timeline() includes opening and ending media, applies video grades and fades, keeps subtitle/audio offsets, and probes final MP4 duration, resolution, fps and audio stream. Evidence: src/anime_ai/rendering/ffmpeg.py; tests/test_milestone7_render.py.
12. **RESOLVED in M4: pipeline resume/idempotency and run-level request controls.** Valid existing image/video/audio/reference/render assets are reused; saved episode/storyboard plans resume the pipeline; retries use exponential backoff; every provider attempt is counted against the job's configurable cap; the job API exposes current step and per-shot state. Evidence: src/anime_ai/workers/tasks.py, src/anime_ai/ai/jobs/{store,budget}.py and src/anime_ai/ai/router/{adapters/gemini,media}.py; tests/test_milestone4_reliability.py.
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

## Milestone 1 checkpoint

M1 was locally committed as 68d567a. The user later directed work through M6, so implementation continues sequentially from M2.


## Milestone 2 exit

M2 is tested and committed locally. Continue with M3 under the user's request to complete through M6.

## Milestone 3 result

M3 is implemented and locally tested. Character IDs are deterministic and persisted in Story Bible/reference metadata. Reference selection is based on shot action/emotion, and the selected references are passed to the visual critic. World setting, matching location details, rules and prior saved shots are included in image and critic prompts. Vector retrieval is available through provider/retriever interfaces, caches document vectors in SQLite, and falls back to keyword search when disabled or unavailable.

Full-suite command: `pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])`

Actual result:
~~~text
.................................................................        [100%]
65 passed, 3 warnings in 2.68s
~~~

The warnings are the same dependency/FastAPI deprecations. The new tests use fake providers; no Gemini embedding, image, or other live provider request was made. Gemini embedding model ID `gemini-embedding-2`, REST `embedContent` request shape, task-prefix guidance, recommended output dimensions and the 8,192-token input limit were checked against Google's current [official embeddings documentation](https://ai.google.dev/gemini-api/docs/embeddings). Vector mode remains opt-in (`MEMORY_VECTOR_ENABLED=false` by default), so ordinary memory searches keep keyword behavior until configured.

## Milestone 4 result

M4 is implemented and locally tested. Full-pipeline reruns resume from saved episode/storyboard plans and reuse valid reference, image, video, audio and render assets. Job progress includes stage and per-shot states. Gemini text, media and embedding requests count every actual attempt against the job's atomic cap; transient Gemini failures retry with exponential backoff. `MAX_API_CALLS_PER_RUN` defaults to 200 and is stored per job so later configuration changes do not alter an active run.

Full-suite command: `pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])`

Actual result:
~~~text
........................................................................ [ 94%]
....                                                                     [100%]
76 passed, 3 warnings in 2.95s
~~~

The warnings are the same dependency/FastAPI deprecations. Tests use fake providers and temporary SQLite; no live Gemini calls were made.

## Milestone 5 result

M5 adds one `VISUAL_STYLE` setting across shot, character pose/expression references, backgrounds, props and motion prompts. The storyboard/image plan includes those asset types; the image worker generates and reuses background/prop references and attaches matching references to shot generation and review. Motion plans include character action, camera movement and detected weather/environment cues. The critic scores the section 15 visual items and samples three evenly spaced video frames with FFmpeg; each frame is reviewed. A video that still fails after three generations is marked `needs_review`, cannot enter a final render, and can be approved through the existing media review endpoint. World continuity context from the saved image is sent to both the motion prompt and video critic.

Full-suite command: `pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])`

Actual result:
~~~text
........................................................................ [ 80%]
.................                                                        [100%]
89 passed, 3 warnings in 3.01s
~~~

The tests use fake providers and stub the FFmpeg subprocess while asserting its frame timestamps; they made no live Gemini calls. Actual generated-video FFmpeg sampling and live visual quality remain unverified.

## Milestone 6 result

M6 measures each generated WAV's actual duration and stores it on the dialogue asset. The full pipeline passes those measurements to audio-plan, subtitle and lip-sync cue timing, and persists the selected voice by character. Scene-music prompts now include scene emotion, action, location, cast and sound atmosphere. Original procedural SFX recipes cover rain, wind, water, fire, footsteps, metal, impact, doors, birds, magic and crowds; an unregistered cue raises a clear error. FFmpeg applies voice/music/SFX gains and compresses the music bus when dialogue is active. The full viseme plan is still only timing data: no animated mouth backend has been chosen or integrated.

Full-suite command: `pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])`

Actual result:
~~~text
........................................................................ [ 74%]
.........................                                                [100%]
97 passed, 3 warnings in 3.49s
~~~

All provider tests used fakes. The FFmpeg render test checks the generated filter graph with a stubbed subprocess; no paid/live provider or real video render ran. Current Gemini 3.8 TTS documentation says unary output is a complete 24 kHz mono 16-bit WAV, matching the measured-duration path: [official speech generation docs](https://ai.google.dev/gemini-api/docs/speech-generation).

### Mouth-animation backend options (reviewed 2026-12-29)

1. **MuseTalk 1.5, local.** The code is MIT and the official FAQ says there is no separate fee for commercial inference. Its README also says to confirm HDTF dataset-related permission for commercial use of the released weights, so that point needs clarification before commercial deployment. The project reports a Windows test on an RTX 3050 Ti with 4 GB VRAM; in fp16, an 8-second video took about 5 minutes. Software license cost is $0; hardware/electricity or rented GPU cost is extra. [Official repository and commercial FAQ](https://github.com/TMElyralab/MuseTalk/blob/main/README.md).
2. **SadTalker, local.** The current repository license is Apache 2.0, with separate terms for listed third-party components. The official README documents Windows setup and CUDA/PyTorch installation; it does not publish a minimum VRAM figure. Maintainers say CPU face rendering is very slow. Software license cost is $0; local or rented GPU cost is extra. [Official license](https://github.com/OpenTalker/SadTalker/blob/main/LICENSE), [official README](https://github.com/OpenTalker/SadTalker/blob/main/README.md), [maintainer CPU note](https://github.com/OpenTalker/SadTalker/issues/261).
3. **sync. labs `lipsync-2`, hosted API.** No local GPU is needed; video and audio are processed by the hosted service. Its current standard usage rate is $0.04-$0.05 per second at 25 fps ($2.40-$3.00 for 60 seconds), plus any applicable subscription/plan costs. The service has a separate free allowance of three video generations/month up to 15 seconds each; paid terms and media handling apply. [Official billing documentation](https://sync.so/docs/product/billing), [model documentation](https://sync.so/docs/models/lipsync).

These tools primarily document face/talking-head workflows; anime-art quality is not promised by their maintainers and needs a small visual trial. **Needed from the user:** choose MuseTalk, SadTalker, or sync. labs before the real mouth-animation backend is integrated. No backend was selected automatically.

## Milestone 7 result

M7 implements timeline timing and final MP4 validation. Measured speech that outlasts the storyboard shot extends that shot and moves later shots forward; audio assets are mapped back to their dialogue/music/SFX cues. The renderer supports image or video opening/ending cards, fade transitions, the configured color grade, and offsets audio and subtitles by the opening duration. It rejects dialogue/subtitle drift above 0.2 seconds and checks output duration and audio/video stream duration (0.2-second tolerance), resolution, fps, and audio presence with FFprobe.

Full-suite command: `pytest.main(["-q", "-p", "no:cacheprovider", "-c", str(repo / "pytest.ini"), str(repo / "tests")])`

Actual result: **104 passed, 3 warnings in 3.44s**. The warnings are the same dependency/FastAPI deprecations. The standalone real-render test result was **1 skipped in 0.79s** because FFmpeg and FFprobe could not be resolved. A temporary Windows build download timed out after 6.4 MB of 119.5 MB; its partial archive was removed. The full AI-generated story-to-MP4 flow remains unverified, and section 18 remains PARTIAL because the browser timeline editor is not implemented.
