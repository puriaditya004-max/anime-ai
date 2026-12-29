from pathlib import Path

from anime_ai.ai.router.media import MediaGenerationError, get_media_provider


def extract_image_text(data: bytes, mime_type: str, filename: str = "page") -> str:
    prompt = (
        "Read this manga, manhwa, or scanned story page in panel reading order. "
        "For each panel, describe visible action briefly and transcribe dialogue exactly when legible. "
        "Label speakers only when the image makes the speaker clear. Keep captions and sound effects. "
        "Do not invent text or story facts. Return plain text with [Panel 1], [Panel 2] labels."
    )
    try:
        return get_media_provider().understand_image(data, mime_type, prompt)
    except MediaGenerationError as exc:
        raise ValueError(str(exc)) from None


def extract_pdf_ocr(path: str | Path, max_pages: int = 100) -> list[str]:
    try:
        import fitz
    except ImportError:
        raise ValueError("Scanned PDF OCR requires PyMuPDF. Install project requirements.") from None
    try:
        document = fitz.open(str(path))
    except Exception as exc:
        raise ValueError(f"PDF pages could not be rendered: {type(exc).__name__}") from None
    if len(document) > max_pages:
        raise ValueError(f"Scanned PDF exceeds the OCR limit of {max_pages} pages.")
    pages = []
    for index, page in enumerate(document):
        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        data = pixmap.tobytes("png")
        text = extract_image_text(data, "image/png", f"page-{index+1}")
        pages.append(text.strip())
    return pages
