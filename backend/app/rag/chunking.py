"""Structure-aware chunking.

* Chunks never span pages, so every citation has an exact page (``page_end == page``).
* Chunks never mix sections: text is split per (page, heading) section; each chunk carries the heading it sits
  under (headings carry over to following pages until a new one appears).
* Within a section the splitter prefers paragraph, then sentence boundaries, with overlap.
* Tables stay whole (up to a limit) so rows keep their header context.
* Each chunk records its extraction method (text layer or OCR), a content hash and whether it contains
  instruction-like text (possible prompt injection).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import get_settings
from app.rag.injection import scan
from app.rag.pdf import PageContent

MIN_CHUNK_CHARS = 40
_SOFT_WRAP = re.compile(r"(?<!\n)\n(?!\n)")


@dataclass(slots=True)
class Chunk:
    index: int
    page: int
    kind: str  # "text" | "table"
    text: str
    section_heading: str | None = None
    method: str = "text"  # text | ocr
    injection_spans: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()

    @property
    def injection_suspected(self) -> bool:
        return bool(self.injection_spans)

    def embedding_text(self) -> str:
        """What gets embedded: the heading gives a passage its context (stored text stays verbatim)."""
        return f"{self.section_heading}\n{self.text}" if self.section_heading else self.text


def _sections(page: PageContent, heading: str | None) -> tuple[list[tuple[str | None, str]], str | None]:
    if not page.blocks:  # plain text (older callers): paragraphs separated by blank lines
        return ([(heading, _SOFT_WRAP.sub(" ", page.text))] if page.text else []), heading
    out: list[tuple[str | None, list[str]]] = [(heading, [])]
    for b in page.blocks:
        if b.kind == "heading":
            heading = b.text[:300]
            out.append((heading, []))
        else:
            out[-1][1].append(b.text)
    return [(h, "\n\n".join(ps)) for h, ps in out if ps], heading


def chunk_pages(pages: list[PageContent], chunk_size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    s = get_settings()
    size = chunk_size or s.chunk_size
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=min(overlap if overlap is not None else s.chunk_overlap, size // 2),
        separators=["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""],
        keep_separator="end",
    )
    chunks: list[Chunk] = []
    heading: str | None = None
    for page in pages:
        method = "ocr" if page.method == "ocr" else "text"
        sections, heading = _sections(page, heading)
        for sec_heading, text in sections:
            for piece in splitter.split_text(text):
                piece = piece.strip()
                if len(piece) >= MIN_CHUNK_CHARS:
                    chunks.append(Chunk(len(chunks), page.number, "text", piece, sec_heading, method, scan(piece)))
        for table in page.tables:
            for piece in splitter.split_text(table) if len(table) > 3 * size else [table]:
                piece = piece.strip()
                chunks.append(Chunk(len(chunks), page.number, "table", piece, heading, method, scan(piece)))
    return chunks
