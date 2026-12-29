import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from anime_ai.ai.input import UnsupportedFileError, extract_document
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router import LLMError, get_llm
from anime_ai.ai.story import StoryBible, StoryTooLongError, check_bible, parse_story_with_info
from anime_ai.core.config import settings

router = APIRouter(prefix="/story", tags=["story"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


class ParseTextRequest(BaseModel):
    text: str
    title: str | None = None
    project_id: str | None = None


class ProjectRequest(BaseModel):
    name: str


def _save_bible(bible: StoryBible, source: dict, project_id: str | None):
    folder = Path(settings.storage_dir) / "assets" / "story_bibles"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid4().hex}.json"
    path.write_text(
        json.dumps(bible.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    try:
        memory_record = memory_store.save_story_bible(
            bible, project_id=project_id, source=source
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail=f"Project nahi mila: {e.args[0]}")
    return str(path), memory_record


def _parse(
    text: str,
    title: str | None,
    source: dict,
    extra_warnings: list[str],
    chunk_chars: int | None,
    project_id: str | None,
):
    try:
        result = parse_story_with_info(
            text, title=title, llm=get_llm(), chunk_chars=chunk_chars
        )
    except StoryTooLongError as e:
        raise HTTPException(status_code=413, detail=str(e))
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    saved_to, memory_record = _save_bible(result.bible, source, project_id)
    return {
        "source": source,
        "chunks": result.chunks,
        "warnings": extra_warnings + check_bible(result.bible),
        "saved_to": saved_to,
        **memory_record,
        "story_bible": result.bible.model_dump(),
    }


@router.post("/projects")
def create_project(body: ProjectRequest):
    try:
        return memory_store.create_project(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/projects")
def get_projects():
    return {"projects": memory_store.list_projects()}


@router.get("/projects/{project_id}/bibles")
def get_project_bibles(project_id: str):
    if not any(p["project_id"] == project_id for p in memory_store.list_projects()):
        raise HTTPException(status_code=404, detail="Project nahi mila.")
    return {"project_id": project_id, "bibles": memory_store.list_story_bibles(project_id)}


@router.get("/bibles/{bible_id}")
def get_saved_bible(bible_id: str):
    result = memory_store.get_story_bible(bible_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Story Bible nahi mili.")
    return result


@router.post("/parse-text")
def parse_text(
    body: ParseTextRequest,
    chunk_chars: int | None = Query(
        None, ge=300, le=200000, description="Test ke liye chhota chunk size"
    ),
):
    """Seedha text se Story Bible banao aur project memory me save karo."""
    source = {"type": "text", "word_count": len(body.text.split())}
    return _parse(body.text, body.title, source, [], chunk_chars, body.project_id)


@router.post("/parse")
def parse_file(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    chunk_chars: int | None = Query(
        None, ge=300, le=200000, description="Test ke liye chhota chunk size"
    ),
):
    """File upload (TXT/PDF/DOCX/EPUB) -> text extract -> Story Bible."""
    original_name = Path(file.filename or "upload").name
    content = file.file.read()

    if not content:
        raise HTTPException(status_code=400, detail="File khaali hai.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File 50 MB se badi hai.")

    uploads = Path(settings.storage_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    dest = uploads / f"{uuid4().hex}_{original_name}"
    dest.write_bytes(content)

    try:
        doc = extract_document(dest, filename=original_name)
    except UnsupportedFileError as e:
        raise HTTPException(status_code=415, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"File read nahi ho payi: {e}")

    title = doc.metadata.get("title") or Path(original_name).stem
    source = {
        "type": "file",
        "filename": doc.filename,
        "file_type": doc.file_type.value,
        "word_count": doc.word_count,
        "page_count": len(doc.pages),
    }
    return _parse(doc.text, title, source, list(doc.warnings), chunk_chars, project_id)