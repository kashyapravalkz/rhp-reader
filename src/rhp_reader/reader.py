"""Reads one RHP: every field is parsed and checked on its own, so one missing table never loses the others."""

from __future__ import annotations

from os import PathLike
from pathlib import Path
from typing import Any

from .anchors import parse_anchor_allocation
from .diagnostics import Diagnostics
from .document import OcrFunction, pdf_text, read_document, unzip_pdf
from .financials import build_financials, extract_financials, resolve_units
from .models import AnchorBook, Offer, RhpResult
from .offer import parse_eps_pe, parse_market_cap, parse_offer
from .peers import extract_peers

STATED_PE_TOLERANCE = 0.05
MARKET_CAP_TOLERANCE = 0.35  # EPS is pre-issue and the market cap post-issue, so dilution explains part of the gap


def _load(source: bytes | str | PathLike[str]) -> bytes:
    return source if isinstance(source, bytes) else Path(source).read_bytes()


def read_rhp(source: bytes | str | PathLike[str], company: str = "", upper_band: float | None = None,
             ocr: OcrFunction | None = None) -> RhpResult:
    """Read an RHP from a path or bytes (a PDF, or a zip with the PDF inside).

    company     the issuer's name, so its own row is left out of the peer table
    upper_band  upper end of the price band in rupees; needed for P/E and for offer amounts printed as [●]
    ocr         function for scanned PDFs, e.g. rhp_reader.tesseract_ocr"""
    diag = Diagnostics()
    text, info = read_document(_load(source), diag, ocr)
    if text is None:
        return RhpResult(fields=diag.fields, problems=diag.problems, reason=diag.reason(), document=info)
    return _parse(text, company, upper_band, diag, info)


def parse_text(text: str, company: str = "", upper_band: float | None = None) -> RhpResult:
    """Same as `read_rhp`, for text you have already extracted."""
    return _parse(text, company, upper_band, Diagnostics(), {"chars": len(text)})


def read_anchor_allocation(source: bytes | str | PathLike[str], upper_band: float | None = None) -> AnchorBook | None:
    """Read an anchor investor allocation notice (PDF or zip). None when no reliable rows are found."""
    pdf = unzip_pdf(_load(source))
    return parse_anchor_allocation(pdf_text(pdf), upper_band) if pdf else None


def _read_offer(text: str, upper_band: float | None, diag: Diagnostics) -> Offer:
    notes: list[str] = []
    offer = parse_offer(text, upper_band, notes)
    if offer.total_cr:
        diag.ok("offer", "; ".join(notes))
    elif offer.fresh_shares or offer.ofs_shares:
        diag.bad("offer", "NEEDS_UPPER_BAND", "an amount is printed as [●]; the share count was read")
    else:
        diag.bad("offer", "SECTION_NOT_FOUND", "no complete 'fresh issue / offer for sale ... aggregating up to' amounts on the cover")
    return offer


def _read_eps(text: str, table: dict[str, Any] | None, upper_band: float | None, diag: Diagnostics) -> dict[str, Any]:
    eps = parse_eps_pe(text, upper_band)
    if eps["eps_basic"] is None and table and table["labels_known"]:  # else: the restated summary's Basic EPS row
        latest = max((year for year, row in table["years"].items() if row.get("eps") is not None), default=None)
        if latest is not None:
            eps.update(eps_basic=table["years"][latest]["eps"], eps_year=f"FY{latest:02d}")
            if upper_band and eps["eps_basic"] > 0:
                eps["pe_at_upper_band"] = round(upper_band / eps["eps_basic"], 2)
            diag.note("eps", "OK", "from the restated summary's Basic EPS row")
    if eps["eps_basic"] is None:
        diag.bad("eps", "ROW_NOT_FOUND", "no Basic EPS in 'Basis for Offer Price' or the restated summary")
    else:
        diag.ok("eps")
    return eps


def _parse(text: str, company: str, upper_band: float | None, diag: Diagnostics, info: dict[str, Any]) -> RhpResult:
    offer = _read_offer(text, upper_band, diag)
    peers = extract_peers(text, company, diag) or []
    table = extract_financials(text, diag)
    eps = _read_eps(text, table, upper_band, diag)
    market_cap = parse_market_cap(text)

    years, rejected = [], []
    if table:
        factor = resolve_units(table, eps["eps_basic"], upper_band, offer.total_cr, market_cap, diag)
        if factor is None:
            _, rows = build_financials(table, 1.0, Diagnostics())
            rejected = [{**row, "unit": "unknown (numbers as printed)"} for row in rows]
        else:
            accepted, rows = build_financials(table, factor, diag)
            years, rejected = accepted or [], [] if accepted else rows

    checks: list[dict[str, Any]] = []
    pe = eps["pe_at_upper_band"]
    if pe and eps["pe_stated"]:
        checks.append({"check": "P/E from EPS matches the stated P/E", "ok": abs(pe / eps["pe_stated"] - 1) <= STATED_PE_TOLERANCE,
                       "detail": f"computed {pe} vs stated {eps['pe_stated']}"})
    statement_eps = next((year.eps for year in years if year.label == eps["eps_year"]), None)
    if statement_eps is not None:
        checks.append({"check": "EPS matches the restated statement", "ok": abs(eps["eps_basic"] - statement_eps) <= 0.011,
                       "detail": f"{eps['eps_basic']} vs {statement_eps}"})
    if market_cap is None:
        diag.bad("market_cap", "NOT_STATED", "an RHP is filed before the price is fixed; the final prospectus states it")
    else:
        diag.ok("market_cap")
        if pe and years and years[-1].pat_cr > 0:
            implied = market_cap / years[-1].pat_cr
            agrees = abs(implied / pe - 1) <= MARKET_CAP_TOLERANCE
            detail = f"market cap / profit {implied:.1f} vs price / EPS {pe:.1f}"
            checks.append({"check": "Market cap / profit is close to price / EPS", "ok": agrees, "detail": detail})
            if not agrees:  # better missing than wrong
                market_cap = None
                diag.bad("market_cap", "SANITY_REJECTED", detail)

    return RhpResult(offer=offer, **eps, financials=years, financials_basis=table["basis"] if table and years else None,
                     unverified_table=rejected, peers=peers, market_cap_cr=market_cap, checks=checks,
                     fields=diag.fields, problems=diag.problems, reason=diag.reason(), document=info)
