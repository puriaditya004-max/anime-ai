from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from anime_ai.ai.input import UnsupportedFileError, extract_document
from anime_ai.core.config import settings
from anime_ai.core.security import get_current_user_id

router = APIRouter(prefix="/input", tags=["input"])


@router.post("/extract")
async def extract(file: UploadFile = File(...), user_id: str = Depends(get_current_user_id)):
    original_name = Path(file.filename or "upload").name
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="File is empty.")
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File exceeds configured upload limit.")
    uploads = Path(settings.storage_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    destination = uploads / f"{uuid4().hex}_{original_name}"
    destination.write_bytes(content)
    try:
        document = extract_document(destination, filename=original_name)
    except UnsupportedFileError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"File could not be read: {str(exc)[:300]}") from None
    return {
        "filename": document.filename, "file_type": document.file_type.value,
        "char_count": document.char_count, "word_count": document.word_count,
        "page_count": len(document.pages), "metadata": document.metadata,
        "warnings": document.warnings, "text_preview": document.text[:1000],
        "authenticated_user": user_id,
    }
