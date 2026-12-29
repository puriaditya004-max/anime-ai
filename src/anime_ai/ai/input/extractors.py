import re
from html.parser import HTMLParser
from pathlib import Path

from anime_ai.ai.input.models import ExtractedDocument, FileType


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------- TXT ----------
def extract_txt(path: Path, filename: str) -> ExtractedDocument:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    warnings = []
    if text is None:
        text = raw.decode("utf-8", errors="replace")
        warnings.append("Encoding detect nahi hui, kuch characters kharab ho sakte hain.")
    return ExtractedDocument(
        filename=filename,
        file_type=FileType.TXT,
        text=_clean(text),
        warnings=warnings,
    )


# ---------- PDF ----------
def extract_pdf(path: Path, filename: str) -> ExtractedDocument:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        if reader.decrypt("") == 0:
            raise ValueError("PDF password-protected hai.")

    pages = [_clean(page.extract_text() or "") for page in reader.pages]
    text = _clean("\n\n".join(pages))

    warnings = []
    if len(text) < 20:
        warnings.append(
            "PDF me text nahi mila. Ye scanned/image PDF lagti hai, OCR chahiye (baad ke step me)."
        )

    metadata = {"page_count": len(pages)}
    if reader.metadata and reader.metadata.title:
        metadata["title"] = str(reader.metadata.title)

    return ExtractedDocument(
        filename=filename,
        file_type=FileType.PDF,
        text=text,
        pages=pages,
        metadata=metadata,
        warnings=warnings,
    )


# ---------- DOCX ----------
def extract_docx(path: Path, filename: str) -> ExtractedDocument:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs]

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    title = doc.core_properties.title
    return ExtractedDocument(
        filename=filename,
        file_type=FileType.DOCX,
        text=_clean("\n".join(parts)),
        metadata={"title": title} if title else {},
    )


# ---------- EPUB ----------
class _HTMLToText(HTMLParser):
    BLOCK_TAGS = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _html_to_text(html: bytes) -> str:
    parser = _HTMLToText()
    parser.feed(html.decode("utf-8", errors="replace"))
    return _clean("".join(parser.parts))


def extract_epub(path: Path, filename: str) -> ExtractedDocument:
    import ebooklib
    from ebooklib import epub

    book = epub.read_epub(str(path), options={"ignore_ncx": True})

    chapters = []
    for item_id, _linear in book.spine:
        item = book.get_item_with_id(item_id)
        if item is None:
            continue
        # Sirf asli chapters lo: table of contents (nav) aur non-document items skip
        if item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        if isinstance(item, epub.EpubNav) or "nav" in (getattr(item, "properties", None) or []):
            continue
        text = _html_to_text(item.get_content())
        if text:
            chapters.append(text)

    metadata = {"chapter_count": len(chapters)}
    titles = book.get_metadata("DC", "title")
    if titles:
        metadata["title"] = titles[0][0]

    return ExtractedDocument(
        filename=filename,
        file_type=FileType.EPUB,
        text=_clean("\n\n".join(chapters)),
        pages=chapters,
        metadata=metadata,
    )