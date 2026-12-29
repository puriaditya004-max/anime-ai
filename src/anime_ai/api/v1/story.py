import json
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from anime_ai.ai.input import UnsupportedFileError, extract_document
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router import LLMError, get_llm
from anime_ai.ai.story import StoryBible, StoryTooLongError, check_bible, parse_story_with_info
from anime_ai.ai.story.graph import build_story_graph
from anime_ai.core.config import settings
from anime_ai.core.security import assert_bible_access, assert_project_access, get_current_user_id
from anime_ai.services.identity import assign_project_owner, project_owner

router = APIRouter(prefix="/story", tags=["story"])
MAX_UPLOAD_BYTES = settings.max_upload_bytes


class ParseTextRequest(BaseModel):
    text: str
    title: str | None = None
    project_id: str | None = None


class ProjectRequest(BaseModel):
    name: str


def _natural_name_key(value: str):
    return tuple((1, int(part)) if part.isdigit() else (0, part.casefold()) for part in re.split(r"(\d+)", value))


def _save_bible(bible: StoryBible, source: dict, project_id: str | None):
    folder = Path(settings.storage_dir) / "assets" / "story_bibles"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid4().hex}.json"
    path.write_text(json.dumps(bible.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        record = memory_store.save_story_bible(bible, project_id=project_id, source=source)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Project not found: {exc.args[0]}") from None
    return str(path), record


def _resolve_project(project_id: str | None, user_id: str, title: str | None) -> str:
    if project_id:
        assert_project_access(project_id, user_id)
        return project_id
    if user_id == "local":
        return "default"
    project = memory_store.create_project(title or "Untitled story")
    assign_project_owner(project["project_id"], user_id)
    return project["project_id"]


def _parse(text, title, source, warnings, chunk_chars, project_id, user_id):
    try:
        result = parse_story_with_info(text, title=title, llm=get_llm(), chunk_chars=chunk_chars)
    except StoryTooLongError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from None
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    project_id = _resolve_project(project_id, user_id, title)
    saved_to, record = _save_bible(result.bible, source, project_id)
    return {
        "source": source, "chunks": result.chunks, "warnings": warnings + check_bible(result.bible),
        "saved_to": saved_to, **record, "story_bible": result.bible.model_dump(),
    }


@router.post("/projects")
def create_project(body: ProjectRequest, user_id: str = Depends(get_current_user_id)):
    try:
        project = memory_store.create_project(body.name)
        assign_project_owner(project["project_id"], user_id)
        return project
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/projects")
def get_projects(user_id: str = Depends(get_current_user_id)):
    projects = memory_store.list_projects()
    if user_id != "local":
        projects = [project for project in projects if project_owner(project["project_id"]) == user_id]
    return {"projects": projects}


@router.get("/projects/{project_id}/bibles")
def get_project_bibles(project_id: str, user_id: str = Depends(get_current_user_id)):
    assert_project_access(project_id, user_id)
    return {"project_id": project_id, "bibles": memory_store.list_story_bibles(project_id)}


@router.get("/bibles/{bible_id}")
def get_saved_bible(bible_id: str, user_id: str = Depends(get_current_user_id)):
    return assert_bible_access(bible_id, user_id)


@router.get("/bibles/{bible_id}/graph")
def get_story_graph(bible_id: str, user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(bible_id, user_id)
    graph = build_story_graph(StoryBible.model_validate(saved["story_bible"]))
    return {"bible_id": bible_id, "project_id": saved["project_id"], "graph": graph.model_dump()}


@router.post("/parse-text")
def parse_text(
    body: ParseTextRequest,
    chunk_chars: int | None = Query(None, ge=300, le=200000),
    user_id: str = Depends(get_current_user_id),
):
    if body.project_id:
        assert_project_access(body.project_id, user_id)
    source = {"type": "text", "word_count": len(body.text.split())}
    return _parse(body.text, body.title, source, [], chunk_chars, body.project_id, user_id)


@router.post("/parse")
async def parse_file(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    chunk_chars: int | None = Query(None, ge=300, le=200000),
    user_id: str = Depends(get_current_user_id),
):
    if project_id:
        assert_project_access(project_id, user_id)
    original_name = Path(file.filename or "upload").name
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="File is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the configured upload limit.")
    uploads = Path(settings.storage_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    dest = uploads / f"{uuid4().hex}_{original_name}"
    dest.write_bytes(content)
    try:
        doc = extract_document(dest, filename=original_name)
    except UnsupportedFileError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"File could not be read: {str(exc)[:300]}") from None
    title = doc.metadata.get("title") or Path(original_name).stem
    source = {
        "type": "file", "filename": doc.filename, "file_type": doc.file_type.value,
        "word_count": doc.word_count, "page_count": len(doc.pages),
    }
    return _parse(doc.text, title, source, list(doc.warnings), chunk_chars, project_id, user_id)



@router.post("/parse-images")
async def parse_image_sequence(
    files: list[UploadFile] = File(...),
    title: str | None = Form(None),
    project_id: str | None = Form(None),
    user_id: str = Depends(get_current_user_id),
):
    """Understand a manga/manhwa image sequence, rebuild page order, then parse a Story Bible."""
    if not files or len(files) > 40:
        raise HTTPException(status_code=400, detail="Upload between 1 and 40 page images.")
    if project_id:
        assert_project_access(project_id, user_id)
    ordered = sorted(files, key=lambda item: _natural_name_key(Path(item.filename or "").name))
    uploads = Path(settings.storage_dir) / "uploads" / "pages"
    uploads.mkdir(parents=True, exist_ok=True)
    total = 0
    page_text = []
    source_names = []
    for index, upload in enumerate(ordered, 1):
        name = Path(upload.filename or f"page-{index}.png").name
        data = await upload.read()
        total += len(data)
        if not data:
            raise HTTPException(status_code=400, detail=f"Image page {name} is empty.")
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Combined image upload exceeds the configured limit.")
        destination = uploads / f"{uuid4().hex}_{name}"
        destination.write_bytes(data)
        try:
            document = extract_document(destination, filename=name)
        except (UnsupportedFileError, ValueError) as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from None
        if document.file_type.value != "image":
            raise HTTPException(status_code=415, detail=f"{name} is not a supported image.")
        page_text.append(f"[Page {index}: {name}]\n{document.text}")
        source_names.append(name)
    story_text = "\n\n".join(page_text)
    source = {"type": "image_sequence", "filenames": source_names, "page_count": len(source_names), "word_count": len(story_text.split())}
    return _parse(story_text, title or Path(source_names[0]).stem, source, [], None, project_id, user_id)
