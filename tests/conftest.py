"""Shared helpers. Every company, investor and number in these tests is invented."""

from __future__ import annotations

import io
import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

FIXTURES = Path(__file__).parent / "fixtures"
TOP, BOTTOM, LINE_HEIGHT = 800, 40, 13


def make_pdf(text: str, bookmarks: dict[int, str] | None = None) -> bytes:
    """A PDF of `text`; a form feed starts a new page. `bookmarks` maps page numbers to titles."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    for number, page in enumerate(text.replace("₹", "Rs.").split("\f")):
        if bookmarks and number in bookmarks:
            pdf.bookmarkPage(f"p{number}")
            pdf.addOutlineEntry(bookmarks[number], f"p{number}")
        y = TOP
        for raw in page.splitlines():
            for line in textwrap.wrap(raw, 100) or [""]:
                if y < BOTTOM:
                    pdf.showPage()
                    y = TOP
                pdf.drawString(20, y, line)
                y -= LINE_HEIGHT
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture
def pdf() -> Callable[..., bytes]:
    return make_pdf


@pytest.fixture
def rhp_text() -> str:
    return (FIXTURES / "rhp_excerpt.txt").read_text(encoding="utf-8")


@pytest.fixture
def anchor_text() -> str:
    return (FIXTURES / "anchor_allocation.txt").read_text(encoding="utf-8")
