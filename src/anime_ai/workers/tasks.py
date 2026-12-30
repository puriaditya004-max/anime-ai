import logging
from pathlib import Path

from anime_ai.ai.audio.engine import (
    generate_scene_music, generate_sound_effect, measure_audio_duration, synthesize_dialogue,
)
from anime_ai.ai.episode.planner import EpisodePlan, plan_episodes, plan_episodes_with_ai
from anime_ai.ai.image.engine import (
    generate_background_image, generate_character_reference, generate_prop_image,
    generate_shot_image,
)
from anime_ai.ai.image.references import select_reference_labels
from anime_ai.ai.jobs import store as job_store
from anime_ai.ai.jobs.budget import api_call_budget
from anime_ai.ai.router import LLMError
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.memory.assets import read_media_asset, record_generation, save_media_asset
from anime_ai.ai.motion.engine import generate_motion_clip
from anime_ai.ai.critic.video import critique_video_clip
from anime_ai.ai.production.plans import build_audio_plan, build_timeline
from anime_ai.ai.lipsync.engine import build_lip_sync_plan
from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan, build_storyboard, build_storyboard_with_ai, dialogue_speaker
from anime_ai.ai.critic.media import critique_shot
from anime_ai.ai.world.engine import world_context_for_shot
from anime_ai.ai.world.schema import WorldBible, world_from_story
from anime_ai.core.config import settings
from anime_ai.rendering.ffmpeg import render_timeline
from anime_ai.workers.celery_app import celery_app


logger = logging.getLogger(__name__)


def _load_bible(bible_id: str):
    saved = memory_store.get_story_bible(bible_id)
    if saved is None:
        raise KeyError(f"Story Bible not found: {bible_id}")
    return StoryBible.model_validate(saved["story_bible"])


def _load_storyboard(asset_id: str):
    asset = memory_store.get_generated_asset(asset_id)
    if asset is None or asset["asset_type"] != "storyboard_plan":
        raise KeyError(f"Storyboard not found: {asset_id}")
    return asset, StoryboardPlan.model_validate(asset["content"])


def _latest_generated_asset(bible_id: str, asset_type: str):
    story = memory_store.get_story_bible(bible_id)
    if story is None:
        return None
    rows = memory_store.list_generated_assets(
        story["project_id"], bible_id=bible_id, asset_type=asset_type,
    )
    for row in rows:
        asset = memory_store.get_generated_asset(row["asset_id"])
        if asset:
            return asset
    return None


def _load_image_reference(bible_id: str, shot_id: str):
    assets = memory_store.list_generated_assets(
        memory_store.get_story_bible(bible_id)["project_id"],
        bible_id=bible_id, asset_type="shot_image",
    )
    for item in assets:
        asset = memory_store.get_generated_asset(item["asset_id"])
        if asset and asset["content"].get("shot_id") == shot_id:
            if asset["content"].get("needs_review"):
                raise RuntimeError(f"Shot {shot_id} needs review before video generation.")
            _row, data = read_media_asset(item["asset_id"])
            return data, asset["content"].get("mime_type", "image/png")
    return None


def _world_context_for_shot_image(bible_id: str, shot_id: str) -> str:
    story = memory_store.get_story_bible(bible_id)
    if story is None:
        return ""
    rows = memory_store.list_generated_assets(
        story["project_id"], bible_id=bible_id, asset_type="shot_image",
    )
    for row in rows:
        asset = memory_store.get_generated_asset(row["asset_id"])
        if asset and asset["content"].get("shot_id") == shot_id:
            return str(asset["content"].get("world_context", ""))
    return ""


def _shot_status(job_id: str | None, stage: str, shot_id: str, status: str, index: int, total: int):
    if job_id:
        job_store.update_progress(job_id, {
            "step": stage,
            "completed_steps": max(0, index - (1 if status == "running" else 0)),
            "total_steps": total,
            "current_shot": shot_id if status == "running" else "",
            "shot_status": {shot_id: status},
        })


def _existing_media_assets(bible_id: str, asset_type: str) -> list[dict]:
    story = memory_store.get_story_bible(bible_id)
    if story is None:
        return []
    rows = memory_store.list_generated_assets(
        story["project_id"], bible_id=bible_id, asset_type=asset_type,
    )
    valid = []
    for row in rows:
        asset = memory_store.get_generated_asset(row["asset_id"])
        if not asset or not asset["content"].get("file_path"):
            continue
        try:
            read_media_asset(row["asset_id"])
        except (OSError, KeyError, ValueError):
            continue
        valid.append(asset)
    return valid


def _generate_character_references(bible_id: str, job_id: str | None = None):
    bible = _load_bible(bible_id)
    saved_ids = []
    existing = _existing_media_assets(bible_id, "character_reference_image")
    existing_by_key = {}
    for item in existing:
        content = item["content"]
        key = (content.get("character_id", "") or content.get("character_name", "").casefold(), content.get("view", ""))
        existing_by_key.setdefault(key, item)
    labels = ["front", "side", "back", "close-up", "full body", "happy", "sad", "angry", "fighting", "running", "sitting"]
    total = len(bible.characters) * len(labels)
    index = 0
    for character in bible.characters:
        for label in labels:
            index += 1
            key = (character.character_id, label)
            old_key = key if key in existing_by_key else (character.name.casefold(), label)
            if old_key in existing_by_key:
                old = existing_by_key[old_key]
                if old:
                    saved_ids.append(old["asset_id"])
                continue
            media, prompt = generate_character_reference(
                bible, character.name, label, style=settings.visual_style,
            )
            asset = save_media_asset(
                bible_id, "character_reference_image", media.data, media.mime_type,
                {"character_id": character.character_id, "character_name": character.name,
                 "view": label, "prompt": prompt,
                 "provider": media.provider, "model": media.model},
            )
            record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
            saved_ids.append(asset["asset_id"])
            if job_id:
                job_store.update_progress(job_id, {
                    "step": "character_references", "completed_steps": index,
                    "total_steps": total, "current_item": f"{character.character_id}:{label}",
                })
    return memory_store.save_generated_asset(
        bible_id, "character_reference_batch", {"reference_asset_ids": saved_ids, "count": len(saved_ids)}
    )


def _generate_background_and_props(bible_id: str):
    bible = _load_bible(bible_id)
    saved_ids = []
    backgrounds = _existing_media_assets(bible_id, "background_image")
    background_names = {item["content"].get("location_name", "").casefold() for item in backgrounds}
    for location in bible.locations:
        if location.name.casefold() in background_names:
            continue
        media, prompt = generate_background_image(location, style=settings.visual_style)
        asset = save_media_asset(
            bible_id, "background_image", media.data, media.mime_type,
            {"location_name": location.name, "style": settings.visual_style,
             "prompt": prompt, "provider": media.provider, "model": media.model},
        )
        record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
        saved_ids.append(asset["asset_id"])

    props = _existing_media_assets(bible_id, "prop_reference_image")
    prop_names = {item["content"].get("object_name", "").casefold() for item in props}
    for item in bible.objects:
        if item.name.casefold() in prop_names:
            continue
        media, prompt = generate_prop_image(item, style=settings.visual_style)
        asset = save_media_asset(
            bible_id, "prop_reference_image", media.data, media.mime_type,
            {"object_name": item.name, "style": settings.visual_style,
             "prompt": prompt, "provider": media.provider, "model": media.model},
        )
        record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
        saved_ids.append(asset["asset_id"])
    return saved_ids


def _generate_images(bible_id: str, storyboard: StoryboardPlan, job_id: str | None = None):
    bible = _load_bible(bible_id)
    _generate_background_and_props(bible_id)
    profiles = {item.name.casefold(): item for item in bible.characters}
    asset_rows = memory_store.list_generated_assets(
        memory_store.get_story_bible(bible_id)["project_id"],
        bible_id=bible_id, asset_type="character_reference_image",
    )
    references_by_id = {}
    references_by_name = {}
    for row in asset_rows:
        asset = memory_store.get_generated_asset(row["asset_id"])
        if asset:
            content = asset["content"]
            name = content.get("character_name", "").casefold()
            character_id = content.get("character_id", "")
            label = content.get("view", "front")
            _asset, data = read_media_asset(row["asset_id"])
            reference = (data, content.get("mime_type", "image/png"))
            if character_id:
                references_by_id.setdefault(character_id, {}).setdefault(label, reference)
            if name:
                references_by_name.setdefault(name, {}).setdefault(label, reference)

    backgrounds_by_location = {}
    for asset in _existing_media_assets(bible_id, "background_image"):
        location_name = asset["content"].get("location_name", "").casefold()
        if location_name:
            _row, data = read_media_asset(asset["asset_id"])
            backgrounds_by_location.setdefault(location_name, (data, asset["content"].get("mime_type", "image/png")))
    props_by_name = {}
    for asset in _existing_media_assets(bible_id, "prop_reference_image"):
        object_name = asset["content"].get("object_name", "").casefold()
        if object_name:
            _row, data = read_media_asset(asset["asset_id"])
            props_by_name.setdefault(object_name, (data, asset["content"].get("mime_type", "image/png")))

    project_id = memory_store.get_story_bible(bible_id)["project_id"]
    world_rows = memory_store.list_generated_assets(
        project_id, bible_id=bible_id, asset_type="world_bible",
    )
    world = None
    if world_rows:
        world_asset = memory_store.get_generated_asset(world_rows[0]["asset_id"])
        if world_asset:
            world = WorldBible.model_validate(world_asset["content"])
    if world is None:
        world = (
            world_from_story(bible)
            if all(hasattr(bible, field) for field in ("world_rules", "locations", "objects", "events"))
            else WorldBible(title=storyboard.story_title, setting="")
        )

    current_ids = {shot.shot_id for shot in storyboard.shots}
    prior_shots = []
    prior_rows = memory_store.list_generated_assets(
        project_id, bible_id=bible_id, asset_type="shot_image",
    )
    for row in prior_rows:
        asset = memory_store.get_generated_asset(row["asset_id"])
        shot_data = asset["content"].get("shot_plan") if asset else None
        if shot_data and shot_data.get("shot_id") not in current_ids:
            prior_shots.append(shot_data)
    prior_shots.sort(key=lambda item: (
        item.get("episode_number", 0), item.get("scene_number", 0), item.get("shot_id", ""),
    ))
    saved_ids = []
    existing_images = {}
    for item in _existing_media_assets(bible_id, "shot_image"):
        if item["content"].get("shot_id"):
            existing_images.setdefault(item["content"]["shot_id"], item)
    total_shots = len(storyboard.shots)
    for shot_index, shot in enumerate(storyboard.shots, 1):
        _shot_status(job_id, "images", shot.shot_id, "running", shot_index, total_shots)
        existing = existing_images.get(shot.shot_id)
        if existing:
            saved_ids.append(existing["asset_id"])
            _shot_status(
                job_id, "images", shot.shot_id,
                "needs_review" if existing["content"].get("needs_review") else "completed",
                shot_index, total_shots,
            )
            prior_shots.append(shot.model_dump())
            continue
        refs = []
        identity_notes = []
        for name in shot.characters:
            character = profiles.get(name.casefold())
            if character:
                identity_notes.append(
                    f"{character.name} ({character.character_id}): {character.appearance or character.description}"
                )
                available = references_by_id.get(character.character_id) or references_by_name.get(character.name.casefold(), {})
                labels = select_reference_labels(shot, list(available), limit=2)
                for label in labels:
                    if len(refs) < 6:
                        refs.append(available[label])
        background = backgrounds_by_location.get(shot.location.casefold()) if shot.location else None
        if background and len(refs) < 6:
            refs.append(background)
        context = " ".join([shot.action, *shot.dialogue]).casefold()
        object_names = shot.objects or [item.name for item in bible.objects if item.name.casefold() in context]
        for object_name in object_names:
            prop_reference = props_by_name.get(object_name.casefold())
            if prop_reference and len(refs) < 6:
                refs.append(prop_reference)
            prop = next((item for item in bible.objects if item.name.casefold() == object_name.casefold()), None)
            if prop:
                identity_notes.append(f"Established prop {prop.name}: {prop.description}")
        world_context = world_context_for_shot(world, shot, prior_shots)
        prompt_override = None
        last_score = None
        for attempt in range(3):
            media, prompt = generate_shot_image(
                shot, references=refs, identity_notes=identity_notes,
                prompt_override=prompt_override, world_context=world_context,
                style=settings.visual_style,
            )
            report = critique_shot(
                shot, media.data, media.mime_type,
                references=refs, world_context=world_context, style=settings.visual_style,
            )
            if report.passed or attempt == 2:
                asset = save_media_asset(
                    bible_id, "shot_image", media.data, media.mime_type,
                    {"shot_id": shot.shot_id, "shot_plan": shot.model_dump(),
                     "world_context": world_context, "prompt": prompt, "provider": media.provider,
                     "model": media.model, "critic": report.model_dump(),
                     "needs_review": not report.passed,
                     "review_status": "needs_review" if not report.passed else "passed"},
                )
                record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
                saved_ids.append(asset["asset_id"])
                last_score = report
                break
            prompt_override = prompt + " Correct these failed checks: " + "; ".join(report.issues)
        if last_score is None:
            raise RuntimeError(f"Image generation failed for shot {shot.shot_id}.")
        _shot_status(
            job_id, "images", shot.shot_id,
            "needs_review" if not last_score.passed else "completed",
            shot_index, total_shots,
        )
        prior_shots.append(shot.model_dump())
    return memory_store.save_generated_asset(
        bible_id, "image_batch", {"shot_image_asset_ids": saved_ids, "count": len(saved_ids)}
    )


def _generate_videos(bible_id: str, storyboard: StoryboardPlan, job_id: str | None = None):
    saved_ids = []
    existing_videos = {}
    for item in _existing_media_assets(bible_id, "shot_video"):
        if item["content"].get("shot_id"):
            existing_videos.setdefault(item["content"]["shot_id"], item)
    total_shots = len(storyboard.shots)
    for shot_index, shot in enumerate(storyboard.shots, 1):
        _shot_status(job_id, "videos", shot.shot_id, "running", shot_index, total_shots)
        if shot.shot_id in existing_videos:
            existing = existing_videos[shot.shot_id]
            saved_ids.append(existing["asset_id"])
            _shot_status(
                job_id, "videos", shot.shot_id,
                "needs_review" if existing["content"].get("needs_review") else "completed",
                shot_index, total_shots,
            )
            continue
        reference = _load_image_reference(bible_id, shot.shot_id)
        references = [reference] if reference else []
        world_context = _world_context_for_shot_image(bible_id, shot.shot_id)
        correction_notes = ""
        report = None
        media = None
        prompt = ""
        for attempt in range(3):
            media, prompt = generate_motion_clip(
                shot, reference_image=reference, references=references,
                style=settings.visual_style, correction_notes=correction_notes,
                world_context=world_context,
            )
            report = critique_video_clip(
                shot, media.data, media.mime_type, references=references,
                style=settings.visual_style, world_context=world_context,
            )
            if report.passed or attempt == 2:
                break
            correction_notes = "; ".join(report.issues) or "raise every visual quality score"
        if media is None or report is None:
            raise RuntimeError(f"Video generation failed for shot {shot.shot_id}.")
        asset = save_media_asset(
            bible_id, "shot_video", media.data, media.mime_type,
            {"shot_id": shot.shot_id, "shot_plan": shot.model_dump(), "prompt": prompt,
             "provider": media.provider, "model": media.model, "critic": report.model_dump(),
             "needs_review": not report.passed,
             "review_status": "needs_review" if not report.passed else "passed"},
        )
        record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
        saved_ids.append(asset["asset_id"])
        _shot_status(
            job_id, "videos", shot.shot_id,
            "needs_review" if not report.passed else "completed", shot_index, total_shots,
        )
    return memory_store.save_generated_asset(
        bible_id, "video_batch", {"shot_video_asset_ids": saved_ids, "count": len(saved_ids)}
    )


def _generate_audio(bible_id: str, storyboard: StoryboardPlan, job_id: str | None = None):
    bible = _load_bible(bible_id)
    voice_by_name = {item.name.casefold(): item.voice_profile or "Kore" for item in bible.characters}
    saved_ids = []
    existing_by_type = {
        asset_type: _existing_media_assets(bible_id, asset_type)
        for asset_type in ("dialogue_audio", "music_audio", "sfx_audio")
    }
    dialogue_durations = []
    total_shots = len(storyboard.shots)
    for shot_index, shot in enumerate(storyboard.shots, 1):
        _shot_status(job_id, "audio", shot.shot_id, "running", shot_index, total_shots)
        for index, line in enumerate(shot.dialogue):
            character = dialogue_speaker(shot, index)
            old = next((item for item in existing_by_type["dialogue_audio"] if (
                item["content"].get("shot_id") == shot.shot_id
                and item["content"].get("character", "").casefold() == character.casefold()
                and item["content"].get("dialogue") == line
                and item["content"].get("line_index", index) == index
            )), None)
            if old:
                saved_ids.append(old["asset_id"])
                duration = _audio_duration_for_asset(old)
                if duration is not None:
                    dialogue_durations.append({
                        "shot_id": shot.shot_id, "line_index": index,
                        "character": character, "dialogue": line,
                        "duration_seconds": duration,
                    })
                continue
            voice = voice_by_name.get(character.casefold(), "Kore")
            media, prompt = synthesize_dialogue(shot.model_copy(update={"dialogue": [line]}), voice)
            duration = measure_audio_duration(media.data, media.mime_type)
            asset = save_media_asset(
                bible_id, "dialogue_audio", media.data, media.mime_type,
                {"shot_id": shot.shot_id, "line_index": index, "character": character,
                 "voice": voice, "dialogue": line, "duration_seconds": duration,
                 "timing_source": "measured_audio", "prompt": prompt,
                 "provider": media.provider, "model": media.model},
            )
            record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
            saved_ids.append(asset["asset_id"])
            dialogue_durations.append({
                "shot_id": shot.shot_id, "line_index": index,
                "character": character, "dialogue": line,
                "duration_seconds": duration,
            })
        if shot.emotion:
            old = next((item for item in existing_by_type["music_audio"] if item["content"].get("shot_id") == shot.shot_id), None)
            if old:
                saved_ids.append(old["asset_id"])
            else:
                media, prompt = generate_scene_music(shot)
                asset = save_media_asset(
                    bible_id, "music_audio", media.data, media.mime_type,
                    {"shot_id": shot.shot_id, "prompt": prompt, "provider": media.provider, "model": media.model},
                )
                record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": prompt})
                saved_ids.append(asset["asset_id"])
        for cue in shot.sound:
            old = next((item for item in existing_by_type["sfx_audio"] if (
                item["content"].get("shot_id") == shot.shot_id and item["content"].get("prompt") == cue
            )), None)
            if old:
                saved_ids.append(old["asset_id"])
            else:
                media = generate_sound_effect(shot, cue)
                asset = save_media_asset(
                    bible_id, "sfx_audio", media.data, media.mime_type,
                    {"shot_id": shot.shot_id, "prompt": cue, "provider": media.provider, "model": media.model},
                )
                record_generation(asset["asset_id"], {"provider": media.provider, "model": media.model, "prompt": cue})
                saved_ids.append(asset["asset_id"])
        _shot_status(job_id, "audio", shot.shot_id, "completed", shot_index, total_shots)
    return memory_store.save_generated_asset(
        bible_id, "audio_batch", {
            "audio_asset_ids": saved_ids, "count": len(saved_ids),
            "dialogue_durations": dialogue_durations,
        }
    )


def _audio_duration_for_asset(asset: dict) -> float | None:
    content = asset.get("content", {})
    cached = content.get("duration_seconds")
    if isinstance(cached, (int, float)) and cached > 0:
        return float(cached)
    if not content.get("file_path"):
        return None
    _row, data = read_media_asset(asset["asset_id"])
    duration = measure_audio_duration(data, content.get("mime_type", "audio/wav"))
    content.update({"duration_seconds": duration, "timing_source": "measured_audio"})
    memory_store.update_generated_asset_content(asset["asset_id"], content)
    return duration


def _render_asset(bible_id: str, timeline_asset_id: str):
    from anime_ai.ai.production.plans import AudioClip, EditTimeline
    timeline_asset = memory_store.get_generated_asset(timeline_asset_id)
    if timeline_asset is None or timeline_asset["asset_type"] != "timeline_manifest":
        raise KeyError("Timeline manifest not found.")
    existing_render = _latest_generated_asset(bible_id, "final_render")
    if existing_render and existing_render["content"].get("timeline_asset_id") == timeline_asset_id:
        try:
            read_media_asset(existing_render["asset_id"])
            return existing_render
        except (OSError, KeyError, ValueError):
            pass
    timeline = EditTimeline.model_validate(timeline_asset["content"])
    all_assets = memory_store.list_generated_assets(timeline_asset["project_id"], bible_id=bible_id)
    by_shot = {}
    audio_by_shot = {}
    images_by_shot = {}
    for row in all_assets:
        if row["asset_type"] not in {"shot_image", "shot_video", "dialogue_audio", "music_audio", "sfx_audio"}:
            continue
        asset = memory_store.get_generated_asset(row["asset_id"])
        if not asset:
            continue
        shot_id = asset["content"].get("shot_id")
        if row["asset_type"] == "shot_image" and shot_id:
            images_by_shot.setdefault(shot_id, asset)
        elif row["asset_type"] == "shot_video":
            by_shot.setdefault(shot_id, asset)
        elif shot_id:
            audio_by_shot.setdefault(shot_id, []).append(asset)
    for clip in timeline.video_clips:
        image = images_by_shot.get(clip.shot_id)
        if image and image["content"].get("needs_review"):
            raise RuntimeError(f"Shot {clip.shot_id} needs review before final rendering.")
        video = by_shot.get(clip.shot_id)
        if video and video["content"].get("needs_review"):
            raise RuntimeError(f"Video shot {clip.shot_id} needs review before final rendering.")
    for clip in timeline.video_clips:
        item = by_shot.get(clip.shot_id)
        if item:
            clip.media_path = item["content"]["file_path"]
    if timeline.audio_plan and timeline.audio_clips:
        for clip in timeline.audio_clips:
            candidates = audio_by_shot.get(clip.shot_id, [])
            category = clip.category.casefold()
            if category in {"voice", "dialogue"}:
                cue = next((cue for cue in timeline.audio_plan.cues if (
                    cue.shot_id == clip.shot_id and cue.category == "voice"
                    and cue.line_index == clip.line_index
                )), None)
                asset_type = "dialogue_audio"
                match = lambda item: (
                    item["asset_type"] == asset_type
                    and item["content"].get("line_index") == clip.line_index
                    and (cue is None or item["content"].get("dialogue") == (cue.dialogue[0] if cue.dialogue else ""))
                )
            elif category == "music":
                asset_type = "music_audio"
                match = lambda item: item["asset_type"] == asset_type
            else:
                cue = next((cue for cue in timeline.audio_plan.cues if (
                    cue.shot_id == clip.shot_id and cue.category == clip.category
                    and cue.start_seconds == clip.start_seconds
                )), None)
                asset_type = "sfx_audio"
                match = lambda item: (
                    item["asset_type"] == asset_type
                    and (cue is None or item["content"].get("prompt") == cue.description)
                )
            item = next((asset for asset in candidates if match(asset)), None)
            if item is None or not item["content"].get("file_path"):
                raise RuntimeError(
                    f"Audio asset for {clip.category} cue in shot {clip.shot_id} is missing; refusing an incomplete render."
                )
            clip.media_path = item["content"]["file_path"]
    elif not timeline.audio_plan:
        # Compatibility for timelines persisted before audio cues were introduced.
        timeline.audio_clips = []
        for clip in timeline.video_clips:
            for item in audio_by_shot.get(clip.shot_id, []):
                timeline.audio_clips.append(AudioClip(
                    shot_id=clip.shot_id,
                    start_seconds=clip.start_seconds,
                    duration_seconds=min(
                        clip.duration_seconds,
                        float(item["content"].get("duration_seconds") or clip.duration_seconds),
                    ),
                    media_path=item["content"]["file_path"],
                    category=item["asset_type"].replace("_audio", ""),
                ))
    result = render_timeline(timeline)
    file_path = Path(settings.storage_dir) / result["file_path"]
    return save_media_asset(
        bible_id, "final_render", file_path.read_bytes(), "video/mp4",
        {"provider": "ffmpeg", "model": "timeline-renderer", "timeline_asset_id": timeline_asset_id, **result},
    )


def _progress(job_id: str, step: str, completed: int, total: int, *, status: str = "running"):
    job_store.update_progress(job_id, {
        "step": step,
        "status": status,
        "completed_steps": completed,
        "total_steps": total,
        "current_shot": "",
    })


def _mark_current_shot_failed(job_id: str):
    job = job_store.get_job(job_id)
    current = (job or {}).get("progress", {}).get("current_shot")
    if current:
        job_store.update_progress(job_id, {
            "current_shot": "",
            "shot_status": {current: "failed"},
        })


@celery_app.task(name="anime_ai.generate_episode_plan")
def generate_episode_plan(job_id: str, bible_id: str, events_per_episode: int = 5):
    job_store.update_job(job_id, "running")
    try:
        existing = _latest_generated_asset(bible_id, "episode_plan")
        with api_call_budget(job_id):
            if existing:
                asset = existing
            else:
                plan = plan_episodes_with_ai(_load_bible(bible_id), events_per_episode=events_per_episode)
                asset = memory_store.save_generated_asset(bible_id, "episode_plan", plan.model_dump())
        job_store.update_job(job_id, "succeeded", result_asset_id=asset["asset_id"])
        return asset
    except Exception as exc:
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.generate_storyboard_plan")
def generate_storyboard_plan(job_id: str, bible_id: str, events_per_episode: int = 5):
    job_store.update_job(job_id, "running")
    try:
        existing = _latest_generated_asset(bible_id, "storyboard_plan")
        with api_call_budget(job_id):
            if existing:
                asset = existing
            else:
                episodes_asset = _latest_generated_asset(bible_id, "episode_plan")
                if episodes_asset:
                    from anime_ai.ai.episode.planner import EpisodePlan
                    episodes = EpisodePlan.model_validate(episodes_asset["content"])
                else:
                    episodes = plan_episodes_with_ai(_load_bible(bible_id), events_per_episode=events_per_episode)
                    episodes_asset = memory_store.save_generated_asset(bible_id, "episode_plan", episodes.model_dump())
                storyboard = build_storyboard_with_ai(episodes)
                asset = memory_store.save_generated_asset(bible_id, "storyboard_plan", storyboard.model_dump())
        job_store.update_job(job_id, "succeeded", result_asset_id=asset["asset_id"])
        return asset
    except Exception as exc:
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.generate_character_references")
def generate_character_references(job_id: str, bible_id: str, unused_asset_id: str = ""):
    job_store.update_job(job_id, "running")
    try:
        with api_call_budget(job_id):
            result = _generate_character_references(bible_id, job_id)
        job_store.update_job(job_id, "succeeded", result_asset_id=result["asset_id"])
        return result
    except Exception as exc:
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.generate_shot_images")
def generate_shot_images(job_id: str, bible_id: str, storyboard_asset_id: str):
    job_store.update_job(job_id, "running")
    try:
        _asset, storyboard = _load_storyboard(storyboard_asset_id)
        with api_call_budget(job_id):
            result = _generate_images(bible_id, storyboard, job_id)
        job_store.update_job(job_id, "succeeded", result_asset_id=result["asset_id"])
        return result
    except Exception as exc:
        _mark_current_shot_failed(job_id)
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.generate_video_clips")
def generate_video_clips(job_id: str, bible_id: str, storyboard_asset_id: str):
    job_store.update_job(job_id, "running")
    try:
        _asset, storyboard = _load_storyboard(storyboard_asset_id)
        with api_call_budget(job_id):
            result = _generate_videos(bible_id, storyboard, job_id)
        job_store.update_job(job_id, "succeeded", result_asset_id=result["asset_id"])
        return result
    except Exception as exc:
        _mark_current_shot_failed(job_id)
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.generate_audio_tracks")
def generate_audio_tracks(job_id: str, bible_id: str, storyboard_asset_id: str):
    job_store.update_job(job_id, "running")
    try:
        _asset, storyboard = _load_storyboard(storyboard_asset_id)
        with api_call_budget(job_id):
            result = _generate_audio(bible_id, storyboard, job_id)
        job_store.update_job(job_id, "succeeded", result_asset_id=result["asset_id"])
        return result
    except Exception as exc:
        _mark_current_shot_failed(job_id)
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.render_timeline")
def render_timeline_job(job_id: str, bible_id: str, timeline_asset_id: str):
    job_store.update_job(job_id, "running")
    try:
        result = _render_asset(bible_id, timeline_asset_id)
        job_store.update_job(job_id, "succeeded", result_asset_id=result["asset_id"])
        return result
    except Exception as exc:
        job_store.update_job(job_id, "failed", error=str(exc))
        raise


@celery_app.task(name="anime_ai.run_production_pipeline")
def run_production_pipeline(job_id: str, bible_id: str):
    job_store.update_job(job_id, "running")
    try:
        with api_call_budget(job_id):
            existing_run = _latest_generated_asset(bible_id, "production_run")
            if existing_run:
                render_id = existing_run["content"].get("render_asset_id")
                try:
                    if not render_id:
                        raise FileNotFoundError("Production run has no render asset.")
                    read_media_asset(render_id)
                except (OSError, KeyError, ValueError):
                    existing_run = None
            if existing_run:
                result = existing_run
            else:
                total_steps = 7
                storyboard_asset = _latest_generated_asset(bible_id, "storyboard_plan")
                if storyboard_asset:
                    storyboard = StoryboardPlan.model_validate(storyboard_asset["content"])
                else:
                    episode_asset = _latest_generated_asset(bible_id, "episode_plan")
                    if episode_asset:
                        episodes = EpisodePlan.model_validate(episode_asset["content"])
                    else:
                        try:
                            episodes = plan_episodes_with_ai(_load_bible(bible_id))
                        except (LLMError, ValueError) as exc:
                            logger.warning(
                                "AI episode planner failed with %s; using rule-based fallback.",
                                type(exc).__name__,
                            )
                            episodes = plan_episodes(_load_bible(bible_id))
                        episode_asset = memory_store.save_generated_asset(
                            bible_id, "episode_plan", episodes.model_dump(),
                        )
                    try:
                        storyboard = build_storyboard_with_ai(episodes)
                    except (LLMError, ValueError) as exc:
                        logger.warning(
                            "AI storyboard planner failed with %s; using rule-based fallback.",
                            type(exc).__name__,
                        )
                        storyboard = build_storyboard(episodes)
                    storyboard_asset = memory_store.save_generated_asset(
                        bible_id, "storyboard_plan", storyboard.model_dump(),
                    )
                world_asset = _latest_generated_asset(bible_id, "world_bible")
                if world_asset is None:
                    world = world_from_story(_load_bible(bible_id))
                    memory_store.save_generated_asset(bible_id, "world_bible", world.model_dump())
                _progress(job_id, "planning", 1, total_steps)

                _generate_character_references(bible_id, job_id)
                _progress(job_id, "character_references", 2, total_steps)
                image_batch = _generate_images(bible_id, storyboard, job_id)
                _progress(job_id, "images", 3, total_steps)
                video_batch = _generate_videos(bible_id, storyboard, job_id)
                _progress(job_id, "videos", 4, total_steps)
                audio_batch = _generate_audio(bible_id, storyboard, job_id)
                _progress(job_id, "audio", 5, total_steps)

                timing_rows = audio_batch.get("content", {}).get("dialogue_durations", [])
                dialogue_durations = {
                    (item["shot_id"], int(item["line_index"])): float(item["duration_seconds"])
                    for item in timing_rows
                    if item.get("shot_id") and item.get("line_index") is not None
                    and item.get("duration_seconds")
                }
                bible = _load_bible(bible_id)
                voice_profiles = {
                    character.name.casefold(): character.voice_profile or "Kore"
                    for character in bible.characters
                }
                lip_sync = _latest_generated_asset(bible_id, "lip_sync_plan")
                lip_sync_plan = build_lip_sync_plan(
                    storyboard.story_title, storyboard.shots,
                    audio_durations=dialogue_durations,
                )
                if lip_sync is None or lip_sync["content"] != lip_sync_plan.model_dump():
                    lip_sync = memory_store.save_generated_asset(
                        bible_id, "lip_sync_plan", lip_sync_plan.model_dump(),
                    )
                _progress(job_id, "lip_sync", 6, total_steps)

                audio_plan = build_audio_plan(
                    storyboard, dialogue_durations=dialogue_durations,
                    voices=voice_profiles,
                )
                timeline_asset = _latest_generated_asset(bible_id, "timeline_manifest")
                if timeline_asset:
                    from anime_ai.ai.production.plans import EditTimeline
                    timeline = EditTimeline.model_validate(timeline_asset["content"])
                    existing_ids = [clip.shot_id for clip in timeline.video_clips]
                    expected_ids = [shot.shot_id for shot in storyboard.shots]
                    existing_audio = timeline.audio_plan.model_dump() if timeline.audio_plan else None
                    if existing_ids != expected_ids or existing_audio != audio_plan.model_dump():
                        timeline_asset = None
                if timeline_asset is None:
                    timeline = build_timeline(storyboard, audio_plan)
                    timeline_asset = memory_store.save_generated_asset(
                        bible_id, "timeline_manifest", timeline.model_dump(),
                    )
                render = _render_asset(bible_id, timeline_asset["asset_id"])
                _progress(job_id, "render", 7, total_steps, status="completed")
                result = memory_store.save_generated_asset(bible_id, "production_run", {
                    "storyboard_asset_id": storyboard_asset["asset_id"],
                    "image_batch_asset_id": image_batch["asset_id"],
                    "video_batch_asset_id": video_batch["asset_id"],
                    "audio_batch_asset_id": audio_batch["asset_id"],
                    "lip_sync_asset_id": lip_sync["asset_id"],
                    "timeline_asset_id": timeline_asset["asset_id"],
                    "render_asset_id": render["asset_id"],
                })
        job_store.update_job(job_id, "succeeded", result_asset_id=result["asset_id"])
        return result
    except Exception as exc:
        _mark_current_shot_failed(job_id)
        job_store.update_progress(job_id, {"status": "failed", "error": str(exc)[:1000]})
        job_store.update_job(job_id, "failed", error=str(exc))
        raise
