import zipfile
from pathlib import Path

from anime_ai.ai.input.models import FileType

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
TEXT_EXTENSIONS = {".txt", ".md"}


def detect_file_type(path: str | Path) -> FileType:
    """Extension + file ke andar ke signature dono dekhkar type batata hai."""
    p = Path(path)
    ext = p.suffix.lower()

    with open(p, "rb") as f:
        head = f.read(8)

    if head.startswith(b"%PDF"):
        return FileType.PDF

    if head.startswith(b"PK"):  # zip container: DOCX ya EPUB
        try:
            with zipfile.ZipFile(p) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile:
            return FileType.UNKNOWN
        if "word/document.xml" in names:
            return FileType.DOCX
        if "META-INF/container.xml" in names:
            return FileType.EPUB
        return FileType.UNKNOWN

    if (
        head.startswith(b"\x89PNG")
        or head.startswith(b"\xff\xd8")
        or head.startswith(b"RIFF")
        or head.startswith(b"BM")
    ) and ext in IMAGE_EXTENSIONS:
        return FileType.IMAGE

    if ext in TEXT_EXTENSIONS:
        return FileType.TXT

    return FileType.UNKNOWN