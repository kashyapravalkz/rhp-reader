"""Text of an RHP: opens the PDF, or the zip an exchange ships it in, and reads every page."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable
from typing import Any

import pypdfium2 as pdfium

from .diagnostics import Diagnostics

OcrFunction = Callable[[bytes, list[int]], "str | None"]  # (pdf bytes, zero-based page numbers) -> text

MAX_PAGES = 2000
MAX_OCR_PAGES = 200
MIN_CHARS_PER_PAGE = 40  # fewer than this on average means the pages are images
MIN_OCR_CHARS = 200
OCR_DPI = 200
POINTS_PER_INCH = 72
MAX_UNZIPPED_BYTES = 300 * 1024 * 1024  # refuses zip bombs; real RHPs are far smaller
_PRINTED_PAGE_NUMBER = re.compile(r"\A\s*\d{1,3}[ \t]*\n|\n[ \t]*\d{1,3}\s*\Z")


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


def _clean_page(text: str) -> str:
    """One page with plain line ends and hyphens, without its printed page number (it would look like a table value)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufffe", "-").replace("\x02", "-").replace("\f", "\n")
    return _PRINTED_PAGE_NUMBER.sub("\n", text)


def pdf_text(pdf: bytes) -> str:
    """Text of every page, joined by form feeds."""
    document = pdfium.PdfDocument(pdf)
    try:
        texts = []
        for number in range(min(len(document), MAX_PAGES)):
            try:
                page = document[number]
                text_page = page.get_textpage()
                texts.append(_clean_page(text_page.get_text_bounded()))
                text_page.close()
                page.close()
            except pdfium.PdfiumError:  # one unreadable page must not lose the others
                texts.append("")
        return "\f".join(texts)
    finally:
        document.close()


def tesseract_ocr(pdf: bytes, pages: list[int]) -> str | None:
    """OCR with Tesseract. Needs `pip install rhp-reader[ocr]` and the Tesseract program."""
    import pytesseract

    document = pdfium.PdfDocument(pdf)
    try:
        return "\f".join(pytesseract.image_to_string(document[number].render(scale=OCR_DPI / POINTS_PER_INCH).to_pil())
                         for number in pages if number < len(document))
    finally:
        document.close()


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
    except Exception as exc:  # damaged files raise several types; the caller needs one clear status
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
