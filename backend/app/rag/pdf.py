"""PDF validation and extraction: text, headings, paragraphs and tables per page, with OCR as a fallback.

pdfplumber (MIT) reads the text layer with word positions and font sizes; pages are rendered with pypdfium2
(Apache/BSD, bundled with pdfplumber) for OCR and the viewer. Tesseract is used only when a page has too little
extractable text, and OCR output is labelled as such with its confidence: it is never treated as exact text.

Handled: multi-page documents, empty pages, repeated running headers/footers and page numbers (removed),
two-column layouts (read column by column), hyphenation across lines, Unicode normalisation (NFKC; control and
zero-width characters removed), tables (kept as pipe-delimited rows, excluded from the page text so they are
not indexed twice), scanned pages (OCR). Encrypted, corrupt, oversized and non-PDF files are rejected with a
clear message.
"""

from __future__ import annotations

import io
import itertools
import math
import re
import shutil
import statistics
import time
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_settings


class PDFError(ValueError):
    """The upload is not a usable PDF (user-facing message)."""


class ProcessingTimeout(TimeoutError):
    pass


@dataclass(slots=True)
class Block:
    kind: str  # heading | paragraph
    text: str


@dataclass(slots=True)
class PageContent:
    number: int  # 1-based
    text: str  # headings and paragraphs, separated by blank lines (tables excluded)
    tables: list[str] = field(default_factory=list)  # each rendered as pipe-delimited rows
    blocks: list[Block] = field(default_factory=list)
    method: str = "text"  # text | ocr | empty | ocr_unavailable
    ocr_confidence: float | None = None  # mean Tesseract word confidence (0-100)
    has_images: bool = False
    width: float | None = None
    height: float | None = None

    @property
    def headings(self) -> list[str]:
        return [b.text for b in self.blocks if b.kind == "heading"]


@dataclass(slots=True)
class Extraction:
    pages: list[PageContent]
    metadata: dict[str, str]
    repeated_lines_removed: list[str]

    @property
    def ocr_pages(self) -> int:
        return sum(p.method == "ocr" for p in self.pages)

    @property
    def status(self) -> str:
        methods = {p.method for p in self.pages if p.method in ("text", "ocr")}
        if methods == {"text"}:
            return "text"
        if methods == {"ocr"}:
            return "ocr"
        return "mixed" if methods else "failed"


def validate_upload(data: bytes, filename: str) -> None:
    s = get_settings()
    if len(data) > s.document_max_mb * 1024 * 1024:
        raise PDFError(f"The file is larger than {s.document_max_mb} MB.")
    if not filename.lower().endswith(".pdf"):
        raise PDFError("Upload a PDF file (.pdf).")
    if not data.startswith(b"%PDF-"):
        raise PDFError("The file is not a PDF.")
    if b"%%EOF" not in data[-2048:]:
        raise PDFError("The PDF is incomplete or damaged (no end-of-file marker).")
    if re.search(rb"/Encrypt\s", data):
        raise PDFError("The PDF is encrypted or password-protected. Remove the protection and upload it again.")


# ------------------------------------------------------------------ text normalisation

_WS = re.compile(r"[ \t\u00a0]+")
_INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad]")
_PAGE_NUM = re.compile(r"^(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.IGNORECASE)


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    return _WS.sub(" ", text).strip()


def _table_text(rows: list[list[str | None]]) -> str | None:
    cleaned = [[clean_text((c or "").replace("\n", " ")) for c in row] for row in rows if row]
    cleaned = [r for r in cleaned if any(r)]
    if len(cleaned) < 2 or max(len(r) for r in cleaned) < 2:
        return None  # not a real table
    return "\n".join(" | ".join(r) for r in cleaned)


# ------------------------------------------------------------------ layout: lines, columns, paragraphs


@dataclass(slots=True)
class Line:
    text: str
    top: float
    bottom: float
    x0: float
    size: float
    bold: bool


def _columns(words: list[dict[str, Any]], width: float) -> list[list[dict[str, Any]]]:
    """Split a two-column page at its gutter (a vertical strip in the middle no word crosses)."""
    if len(words) < 40 or width <= 0:
        return [words]
    covered = [False] * (int(width) + 2)
    for w in words:
        for x in range(max(0, int(w["x0"])), min(len(covered), int(w["x1"]) + 1)):
            covered[x] = True
    lo, hi = int(width * 0.35), int(width * 0.65)
    best: tuple[int, int] | None = None
    start = None
    for x in range(lo, hi + 1):
        if not covered[x] and start is None:
            start = x
        if (covered[x] or x == hi) and start is not None:
            if x - start >= 8 and (best is None or x - start > best[1] - best[0]):
                best = (start, x)
            start = None
    if best is None:
        return [words]
    gx = (best[0] + best[1]) / 2
    left = [w for w in words if w["x1"] <= gx]
    right = [w for w in words if w["x0"] >= gx]
    spanning = [w for w in words if w["x0"] < gx < w["x1"]]
    if min(len(left), len(right)) < 0.2 * len(words):
        return [words]
    return [g for g in (spanning, left, right) if g]


def _lines(words: list[dict[str, Any]]) -> list[Line]:
    out: list[Line] = []
    cur: list[dict[str, Any]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if cur and abs(w["top"] - cur[0]["top"]) > 2.5:
            out.append(_line(cur))
            cur = []
        cur.append(w)
    if cur:
        out.append(_line(cur))
    return out


def _line(ws: list[dict[str, Any]]) -> Line:
    ws = sorted(ws, key=lambda w: w["x0"])
    bold = (
        sum("bold" in str(w.get("fontname", "")).lower() or "black" in str(w.get("fontname", "")).lower() for w in ws)
        > len(ws) / 2
    )
    return Line(
        text=clean_text(" ".join(w["text"] for w in ws)),
        top=min(w["top"] for w in ws),
        bottom=max(w["bottom"] for w in ws),
        x0=ws[0]["x0"],
        size=statistics.median(float(w.get("size") or 0) for w in ws),
        bold=bold,
    )


def _is_heading(line: Line, body_size: float, body_bold: bool) -> bool:
    t = line.text
    words = t.split()
    if not (1 <= len(words) <= 14) or len(t) > 120 or not re.search(r"[A-Za-z]{2}", t):
        return False
    if t.endswith((".", ",", ";")) and not re.match(r"^\d+(\.\d+)*\.?\s", t):
        return False
    larger = body_size > 0 and line.size >= body_size * 1.15
    return larger or (line.bold and not body_bold)


def _paragraphs(lines: list[Line], body_size: float, body_bold: bool) -> list[Block]:
    if not lines:
        return []
    gaps = [b.top - a.bottom for a, b in itertools.pairwise(lines) if b.top >= a.top]
    typical = statistics.median([g for g in gaps if g >= 0] or [2.0])
    blocks: list[Block] = []
    para: list[str] = []
    prev: Line | None = None

    def flush() -> None:
        if para:
            text = para[0]
            for nxt in para[1:]:
                text = text[:-1] + nxt if text.endswith("-") and nxt[:1].islower() else f"{text} {nxt}"
            blocks.append(Block("paragraph", text))
            para.clear()

    for ln in lines:
        if not ln.text:
            continue
        if _is_heading(ln, body_size, body_bold):
            flush()
            if blocks and blocks[-1].kind == "heading" and prev is not None and ln.top - prev.bottom < typical * 1.5:
                blocks[-1].text += f" {ln.text}"  # a heading wrapped over two lines
            else:
                blocks.append(Block("heading", ln.text))
        else:
            gap = ln.top - prev.bottom if prev is not None else 0
            if prev is not None and (
                gap > max(2.0, typical * 1.8) or (blocks and blocks[-1].kind == "heading" and not para)
            ):
                flush()
            para.append(ln.text)
        prev = ln
    flush()
    return blocks


def _margin_key(line: Line, height: float) -> str | None:
    if height and (line.top < height * 0.07 or line.bottom > height * 0.93):
        return re.sub(r"\d+", "#", line.text.lower()).strip()
    return None


# ------------------------------------------------------------------ OCR


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _ocr(page: Any) -> tuple[list[Block], float | None]:
    import pytesseract

    s = get_settings()
    img = page.to_image(resolution=s.ocr_dpi).original
    d = pytesseract.image_to_data(
        img, lang=s.ocr_language, output_type=pytesseract.Output.DICT, timeout=s.ocr_page_timeout_seconds
    )
    paras: dict[tuple[int, int], list[tuple[int, str]]] = {}
    confs: list[float] = []
    for i, word in enumerate(d["text"]):
        word = (word or "").strip()
        conf = float(d["conf"][i])
        if not word or conf < 0:
            continue
        confs.append(conf)
        paras.setdefault((d["block_num"][i], d["par_num"][i]), []).append((d["line_num"][i], word))
    blocks = [Block("paragraph", clean_text(" ".join(w for _, w in ws))) for _, ws in sorted(paras.items())]
    blocks = [b for b in blocks if b.text]
    return blocks, (round(sum(confs) / len(confs), 1) if confs else None)


# ------------------------------------------------------------------ main entry points


def _metadata(pdf: Any) -> dict[str, str]:
    keep = ("Title", "Author", "Subject", "Creator", "Producer", "CreationDate", "ModDate")
    out = {}
    for k in keep:
        v = (pdf.metadata or {}).get(k)
        if isinstance(v, bytes):
            v = v.decode("utf-8", "replace")
        if v:
            out[k.lower()] = clean_text(str(v))[:200]
    return out


def extract_document(
    data: bytes,
    *,
    ocr: bool | None = None,
    progress: Callable[[str, int], None] | None = None,
    deadline: float | None = None,
) -> Extraction:
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    s = get_settings()
    ocr = s.ocr_enabled if ocr is None else ocr
    if re.search(rb"/Encrypt\s", data):
        raise PDFError("The PDF is encrypted or password-protected. Remove the protection and upload it again.")
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except PDFPasswordIncorrect as exc:
        raise PDFError("The PDF is password-protected. Remove the password and upload it again.") from exc
    except Exception as exc:  # PDFSyntaxError and any other parser failure: a bad upload
        raise PDFError("The PDF could not be read. It may be damaged.") from exc
    with pdf:
        if getattr(pdf.doc, "encryption", None):
            raise PDFError("The PDF is encrypted. Remove the protection and upload it again.")
        n = len(pdf.pages)
        if n == 0:
            raise PDFError("The PDF has no pages.")
        if n > s.document_max_pages:
            raise PDFError(f"The PDF has more than {s.document_max_pages} pages.")
        meta = _metadata(pdf)

        # Pass 1: lines and tables per page.
        raw: list[tuple[Any, list[Line], list[str]]] = []
        for page in pdf.pages:
            if deadline and time.monotonic() > deadline:
                raise ProcessingTimeout("Extraction took too long.")
            text_page, tables = page, []
            try:
                for found in page.find_tables():
                    rendered = _table_text(found.extract())
                    if rendered:
                        tables.append(rendered)
                        # Table content lives only in the table chunk, so it isn't retrieved (and cited) twice.
                        text_page = text_page.outside_bbox(found.bbox)
            except Exception:  # noqa: BLE001 - table detection is best-effort
                tables, text_page = [], page
            try:
                words = text_page.extract_words(extra_attrs=["size", "fontname"], x_tolerance=1.5, y_tolerance=3)
            except Exception:  # noqa: BLE001 - a broken content stream: treat the page as having no text layer
                words = []
            lines = [ln for col in _columns(words, float(page.width)) for ln in _lines(col)]
            raw.append((page, lines, tables))
            if progress:
                progress("extracting", page.page_number)

        # Running headers/footers: the same margin line on at least half the pages (and 3+ pages).
        counts = Counter(
            k for page, lines, _ in raw for k in {_margin_key(ln, float(page.height)) for ln in lines} if k
        )
        threshold = max(3, math.ceil(0.5 * n))
        repeated = {k for k, c in counts.items() if c >= threshold}
        sizes = [ln.size for _, lines, _ in raw for ln in lines for _ in range(max(1, len(ln.text) // 20)) if ln.size]
        body_size = statistics.median(sizes) if sizes else 0.0
        bold_share = [ln.bold for _, lines, _ in raw for ln in lines]
        body_bold = sum(bold_share) > 0.6 * len(bold_share) if bold_share else False

        pages: list[PageContent] = []
        can_ocr = ocr and tesseract_available()
        for page, lines, tables in raw:
            if deadline and time.monotonic() > deadline:
                raise ProcessingTimeout("Extraction took too long.")
            h = float(page.height)
            kept = [
                ln
                for ln in lines
                if not ((k := _margin_key(ln, h)) and (k in repeated or _PAGE_NUM.match(ln.text.strip())))
            ]
            blocks = _paragraphs(kept, body_size, body_bold)
            text = "\n\n".join(b.text for b in blocks)
            pc = PageContent(
                page.page_number, text, tables, blocks, "text", None, bool(page.images), float(page.width), h
            )
            if len(text.strip()) < s.ocr_min_text_chars and not tables:
                if can_ocr:
                    if progress:
                        progress("ocr", page.page_number)
                    try:
                        ob, conf = _ocr(page)
                    except RuntimeError:  # pytesseract raises RuntimeError on its own timeout
                        ob, conf = [], None
                    if ob:
                        pc.blocks, pc.text, pc.method, pc.ocr_confidence = (
                            ob,
                            "\n\n".join(b.text for b in ob),
                            "ocr",
                            conf,
                        )
                    else:
                        pc.method = "empty"
                else:
                    pc.method = (
                        "ocr_unavailable"
                        if (page.images and not text.strip())
                        else ("empty" if not text.strip() else "text")
                    )
            pages.append(pc)

    if not any(p.text or p.tables for p in pages):
        if not can_ocr and any(p.method == "ocr_unavailable" for p in pages):
            raise PDFError("No text could be found. This looks like a scanned PDF and OCR is not available.")
        raise PDFError("No text could be found in the PDF, even with OCR.")
    return Extraction(pages, meta, sorted(repeated))


def extract(data: bytes) -> list[PageContent]:
    return extract_document(data).pages


def render_page_png(data: bytes, page_number: int, scale: float = 1.5) -> bytes:
    """Render one page to PNG (for the authenticated viewer; the PDF file itself is never exposed)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        if not 1 <= page_number <= len(pdf):
            raise PDFError("Page not found.")
        img = pdf[page_number - 1].render(scale=max(0.5, min(scale, 3.0))).to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    finally:
        pdf.close()


def find_text_boxes(data: bytes, page_number: int, snippet: str) -> list[dict[str, float]]:
    """Normalised (0-1) rectangles of ``snippet`` on a page, for highlighting in the viewer (text pages only)."""
    import pdfplumber

    words = snippet.split()
    if not words:
        return []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if not 1 <= page_number <= len(pdf.pages):
            return []
        page = pdf.pages[page_number - 1]
        w, h = float(page.width), float(page.height)
        # Search a few words at a time (layout may break a long sentence across lines and columns).
        rects: list[dict[str, float]] = []
        for i in range(0, min(len(words), 60), 6):
            part = " ".join(words[i : i + 6])
            if len(part) < 8:
                continue
            try:
                for m in page.search(re.escape(part), regex=True, case=False)[:1]:
                    rects.append({"x0": m["x0"] / w, "top": m["top"] / h, "x1": m["x1"] / w, "bottom": m["bottom"] / h})
            except Exception:  # noqa: BLE001, S112 - highlighting is best-effort
                continue
        return rects
