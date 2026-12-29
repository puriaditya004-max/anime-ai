from pathlib import Path

from anime_ai.ai.input.detector import detect_file_type
from anime_ai.ai.input.extractors import extract_docx, extract_epub, extract_pdf, extract_txt
from anime_ai.ai.input.models import ExtractedDocument, FileType
from anime_ai.ai.input.vision import extract_image_text, extract_pdf_ocr


class UnsupportedFileError(Exception):
    pass


def extract_document(path: str | Path, filename: str | None = None) -> ExtractedDocument:
    """File detection, document extraction, and image-based OCR when required."""
    p = Path(path)
    name = filename or p.name
    file_type = detect_file_type(p)
    if file_type == FileType.TXT:
        return extract_txt(p, name)
    if file_type == FileType.PDF:
        document = extract_pdf(p, name)
        if document.char_count < 20:
            try:
                pages = extract_pdf_ocr(p)
                text = "\n\n".join(f"[Page {i+1}]\n{value}" for i, value in enumerate(pages) if value)
                if text.strip():
                    document.pages = pages
                    document.text = text
                    document.warnings = [warning for warning in document.warnings if "scanned" not in warning.casefold()]
                    document.metadata["ocr"] = "gemini-vision"
            except ValueError as exc:
                document.warnings.append(f"Scanned-page OCR unavailable: {exc}")
        return document
    if file_type == FileType.DOCX:
        return extract_docx(p, name)
    if file_type == FileType.EPUB:
        return extract_epub(p, name)
    if file_type == FileType.IMAGE:
        mime = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".bmp": "image/bmp",
        }.get(p.suffix.casefold(), "application/octet-stream")
        try:
            text = extract_image_text(p.read_bytes(), mime, name)
        except ValueError as exc:
            raise UnsupportedFileError(f"Image understanding failed: {exc}") from None
        return ExtractedDocument(
            filename=name, file_type=FileType.IMAGE, text=text,
            pages=[text], metadata={"panel_ocr": True, "reading_order": "top-to-bottom"},
        )
    raise UnsupportedFileError("Supported inputs: TXT, MD, PDF, DOCX, EPUB, PNG, JPG, WEBP, and BMP.")
