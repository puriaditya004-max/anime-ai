from pathlib import Path

from anime_ai.ai.input.detector import detect_file_type
from anime_ai.ai.input.extractors import (
    extract_docx,
    extract_epub,
    extract_pdf,
    extract_txt,
)
from anime_ai.ai.input.models import ExtractedDocument, FileType


class UnsupportedFileError(Exception):
    pass


def extract_document(path: str | Path, filename: str | None = None) -> ExtractedDocument:
    """File Detection -> Text Extraction. Ek hi entry point."""
    p = Path(path)
    name = filename or p.name
    file_type = detect_file_type(p)

    if file_type == FileType.TXT:
        return extract_txt(p, name)
    if file_type == FileType.PDF:
        return extract_pdf(p, name)
    if file_type == FileType.DOCX:
        return extract_docx(p, name)
    if file_type == FileType.EPUB:
        return extract_epub(p, name)
    if file_type == FileType.IMAGE:
        raise UnsupportedFileError(
            "Manga/manhwa image input (OCR + panel detection) baad ke step me aayega."
        )
    raise UnsupportedFileError(
        "File type supported nahi hai. Supported: TXT, MD, PDF, DOCX, EPUB."
    )