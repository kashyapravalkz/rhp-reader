"""Turn an Indian IPO prospectus (RHP) into structured data."""

__version__ = "0.1.0"

from .anchors import parse_anchor_allocation
from .document import tesseract_ocr
from .models import AnchorBook, AnchorEntry, FinancialYear, Offer, Peer, RhpResult
from .reader import parse_text, read_anchor_allocation, read_rhp

__all__ = ["AnchorBook", "AnchorEntry", "FinancialYear", "Offer", "Peer", "RhpResult",
           "parse_anchor_allocation", "parse_text", "read_anchor_allocation", "read_rhp", "tesseract_ocr"]
