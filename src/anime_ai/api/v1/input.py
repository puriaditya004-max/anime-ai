from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile

from anime_ai.ai.input import UnsupportedFileError, extract_document
from anime_ai.core.config import settings

router = APIRouter(prefix="/input", tags=["input"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


@router.post("/extract")
async def extract(file: UploadFile = File(...)):
    original_name = Path(file.filename or "upload").name
    content = await file.read()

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

    return {
        "filename": doc.filename,
        "file_type": doc.file_type.value,
        "char_count": doc.char_count,
        "word_count": doc.word_count,
        "page_count": len(doc.pages),
        "metadata": doc.metadata,
        "warnings": doc.warnings,
        "text_preview": doc.text[:1000],
    }