from dataclasses import dataclass, field
from enum import Enum


class FileType(str, Enum):
    TXT = "txt"
    PDF = "pdf"
    DOCX = "docx"
    EPUB = "epub"
    IMAGE = "image"
    UNKNOWN = "unknown"


@dataclass
class ExtractedDocument:
    """Input layer ka standard output. Aage ka Story Parser isi ko lega."""

    filename: str
    file_type: FileType
    text: str
    pages: list[str] = field(default_factory=list)  # PDF pages / EPUB chapters
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def word_count(self) -> int:
        return len(self.text.split())