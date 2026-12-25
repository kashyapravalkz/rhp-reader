"""Text of an RHP: opens the PDF (or the zip an exchange ships it in) and reads only the chapters that matter."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable
from typing import Any

from pypdf import PdfReader

from .diagnostics import Diagnostics

OcrFunction = Callable[[bytes, list[int]], "str | None"]  # (pdf bytes, zero-based page numbers) -> text

SECTION_TITLES = (
    r"basis\s+for\s+(?:the\s+)?(?:offer|issue)\s+price",
    r"summary\s+of\s+(?:the\s+)?(?:restated|financial)",
    r"restated\s+(?:consolidated\s+)?(?:summary|financial)",
    r"the\s+offer|the\s+issue",
    r"capital\s+structure",
    r"objects\s+of\s+the\s+(?:offer|issue)",
    r"offer\s+document\s+summary|summary\s+of\s+the\s+offer\s+document",
)
COVER_PAGES = range(4)  # the fresh issue / offer for sale amounts are on the cover
PAGES_PER_SECTION = 18
MAX_PAGES = 700
MAX_OCR_PAGES = 60
MIN_CHARS_PER_PAGE = 40  # fewer than this on average means the pages are images
MIN_OCR_CHARS = 200
MAX_UNZIPPED_BYTES = 300 * 1024 * 1024  # refuses zip bombs; real RHPs are far smaller


def unzip_pdf(data: bytes) -> bytes:
    """The largest PDF inside a zip; the data unchanged when it is not a zip; b"" when the zip has no PDF."""
    if data[:2] != b"PK":
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        pdfs = [item for item in archive.infolist() if item.filename.lower().endswith(".pdf")]
        if not pdfs:
            return b""
        largest = max(pdfs, key=lambda item: item.file_size)
        if largest.file_size > MAX_UNZIPPED_BYTES:
            raise ValueError("PDF inside the zip is too large")
        return archive.read(largest)


def _section_starts(reader: PdfReader) -> set[int]:
    """Pages where the needed chapters start, from the PDF's bookmarks."""
    starts: set[int] = set()

    def walk(items: Any) -> None:
        for item in items or []:
            if isinstance(item, list):
                walk(item)
                continue
            try:
                if any(re.search(rx, str(item.title or ""), re.I) for rx in SECTION_TITLES):
                    page = reader.get_destination_page_number(item)
                    if page is not None and page >= 0:
                        starts.add(page)
            except Exception:  # one broken bookmark must not stop the read
                continue

    try:
        walk(reader.outline)
    except Exception:  # damaged outline: the caller reads the whole document instead
        return set()
    return starts


def pdf_text(pdf: bytes) -> str:
    """Text of the chapters the parsers need, pages joined by form feeds. Reads the whole PDF when it has no bookmarks."""
    reader = PdfReader(io.BytesIO(pdf))
    page_count = len(reader.pages)
    starts = _section_starts(reader)
    if starts:
        wanted = {p for s in starts for p in range(s, min(page_count, s + PAGES_PER_SECTION))}
        pages = sorted(wanted | {p for p in COVER_PAGES if p < page_count})
    else:
        pages = list(range(min(page_count, MAX_PAGES)))
    texts = []
    for number in pages:
        try:
            texts.append(reader.pages[number].extract_text() or "")
        except Exception:  # one unreadable page must not lose the others
            texts.append("")
    return "\f".join(texts)


def tesseract_ocr(pdf: bytes, pages: list[int]) -> str | None:
    """OCR with PyMuPDF and Tesseract. Needs `pip install rhp-reader[ocr]` and the Tesseract program."""
    import pymupdf
    import pytesseract
    from PIL import Image

    texts = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for number in pages:
            if number < doc.page_count:
                pix = doc[number].get_pixmap(dpi=200)
                texts.append(pytesseract.image_to_string(Image.frombytes("RGB", (pix.width, pix.height), pix.samples)))
    return "\f".join(texts)


def read_document(data: bytes, diag: Diagnostics, ocr: OcrFunction | None = None) -> tuple[str | None, dict[str, Any]]:
    """(text, information about the document). The text is None when it cannot be read, and `diag` says why."""
    info: dict[str, Any] = {"bytes": len(data), "pages_read": 0, "chars": 0, "ocr": False}
    if not (data[:4] == b"%PDF" or data[:2] == b"PK"):
        is_web_page = data[:600].lstrip().lower().startswith((b"<", b"{"))
        diag.bad("document", "NOT_A_PDF" if is_web_page else "BAD_PDF", "" if is_web_page else f"{len(data)} bytes of unknown type")
        return None, info
    try:
        pdf = unzip_pdf(data)
        if not pdf:
            diag.bad("document", "BAD_PDF", "the zip has no PDF inside")
            return None, info
        text = pdf_text(pdf)
    except Exception as exc:  # pypdf raises many types on damaged files; the caller needs one clear status
        diag.bad("document", "BAD_PDF", type(exc).__name__)
        return None, info
    pages = text.split("\f")
    info.update(pages_read=len(pages), chars=len(text))
    if len(text.strip()) >= MIN_CHARS_PER_PAGE * len(pages):
        diag.ok("document")
        return text, info
    if ocr is None:
        diag.bad("document", "SCANNED_NO_TEXT", "pass an OCR function, or use --ocr on the command line")
        return None, info
    ocr_pages = list(range(min(len(pages), MAX_OCR_PAGES)))
    recovered = ocr(pdf, ocr_pages)
    if not recovered or len(recovered.strip()) < MIN_OCR_CHARS:
        diag.bad("document", "SCANNED_NO_TEXT", "OCR returned no text")
        return None, info
    info.update(ocr=True, chars=len(recovered))
    diag.ok("document")
    diag.note("document", "OCR_USED", f"{len(ocr_pages)} pages")
    return recovered, info
