"""Offer size, EPS / P/E and market capitalisation."""

from __future__ import annotations

import re
from typing import Any

from .numbers import parse_number, to_crore_factor, token_value

_CUR = r"(?:₹|rs\.?|inr|`|\u20b9)?"
_AMT_RX = re.compile(rf"aggregating\s+(?:up\s+)?to\s+{_CUR}\s*(\[\s*[●•]\s*\]|[●•]|[\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|million|mn|lakhs?|lacs?)?",
                     re.I | re.S)
_SHARES_RX = re.compile(r"(?:up\s+to\s+)?([\d,]{4,}|\[\s*[●•]\s*\])\s+(?:fully\s+paid[- ]up\s+)?equity\s+shares", re.I)
_FRESH_START = r"fresh\s+issue\s+of"
_OFS_START = r"offer\s+for\s+sale\s+of"


def _clauses(text: str, start_rx: str, stop_rx: str, limit: int = 8):
    """Text from each 'fresh issue of ...' / 'offer for sale of ...' mention to the start of the next clause."""
    for i, m in enumerate(re.finditer(start_rx, text, re.I)):
        if i >= limit:
            break
        seg = text[m.start(): m.start() + 900]
        stop = re.search(stop_rx, seg[15:], re.I)
        yield seg[: 15 + stop.start()] if stop else seg


def _amount(seg: str, upper_band: float | None) -> tuple[float | None, str | None]:
    a = _AMT_RX.search(seg)
    if a and re.match(r"[\d,]", a.group(1)) and a.group(2):
        return round(float(a.group(1).replace(",", "")) * to_crore_factor(a.group(2)), 2), "amount stated"
    sh = _SHARES_RX.search(seg)  # amount printed as [●]: shares x upper band
    if sh and re.match(r"\d", sh.group(1)) and upper_band:
        return round(int(sh.group(1).replace(",", "")) * upper_band / 1e7, 2), "shares x upper band"
    return None, None


def parse_offer(text: str, upper_band: float | None = None, notes: list | None = None) -> dict[str, float | None]:
    """Fresh issue and offer-for-sale amounts from the RHP cover page.

    Handles 'aggregating up to Rs X crore / million / lakh' with Rs, Rs., INR, the rupee sign or the backtick
    many RHP fonts extract it as; long clauses ('of face value of Rs 10 each ... by our Company'); and amounts
    printed as [●] (common for the offer for sale), which are then worked out as shares x upper band."""
    out: dict[str, float | None] = {"fresh_cr": None, "ofs_cr": None, "total_cr": None}
    for seg in _clauses(text, _FRESH_START, r"offer\s+for\s+sale|selling\s+shareholders?|employee\s+reservation"):
        v, how = _amount(seg, upper_band)
        if v is not None:
            out["fresh_cr"] = v
            if notes is not None:
                notes.append(f"fresh issue: {how}")
            break
    for seg in _clauses(text, _OFS_START, r"fresh\s+issue|employee\s+reservation|net\s+offer|the\s+offer\s+(?:shall|will)\s+constitute"):
        v, how = _amount(seg, upper_band)
        if v is not None:
            out["ofs_cr"] = v
            if notes is not None:
                notes.append(f"offer for sale: {how}")
            break
    head = text[:30000]
    neg = r"(?:does\s+not\s+(?:include|comprise|have)|\bno|without)\s+(?:an?\s+|any\s+)?"
    no_ofs = (not re.search(r"offer\s+for\s+sale", head, re.I)
              or re.search(r"(?:only|entirely|solely)\s+(?:of\s+)?(?:a\s+)?fresh\s+issue", head, re.I)
              or re.search(neg + r"offer\s+for\s+sale", head, re.I))
    no_fresh = (not re.search(r"fresh\s+issue", head, re.I)
                or re.search(r"(?:only|entirely|purely|solely)\s+(?:of\s+)?(?:an\s+)?offer\s+for\s+sale", head, re.I)
                or re.search(neg + r"fresh\s+issue", head, re.I))
    if out["fresh_cr"] is not None and out["ofs_cr"] is None and no_ofs:
        out["ofs_cr"] = 0.0
    if out["ofs_cr"] is not None and out["fresh_cr"] is None and no_fresh:
        out["fresh_cr"] = 0.0
    if out["fresh_cr"] is not None and out["ofs_cr"] is not None:
        out["total_cr"] = round(out["fresh_cr"] + out["ofs_cr"], 2)
    return out


_YEAR_ROW = re.compile(r"^\s*(?:(?:fiscal|fy|f\.y\.|financial\s+year)(?:\s+ended\s+march\s+31,)?\s*(?:20\d{2}\s*[-–]\s*)?(?:20)?(\d{2})"
                       r"|(?:year\s+ended\s+)?march\s+31,?\s*20(\d{2}))(?!\d)(.*)$", re.I)


def parse_eps_pe(text: str, upper_band: float | None) -> dict[str, Any]:
    """Latest basic EPS from 'Basis for Offer Price', P/E at the upper band (computed) and the RHP's stated P/E."""
    out: dict[str, Any] = {"eps_basic": None, "eps_year": None, "pe_at_upper_band": None, "pe_stated": None}
    m = re.search(r"basis\s+for\s+(?:the\s+)?(?:offer|issue)\s+price", text, re.I)
    if not m:
        return out
    chunk = text[m.end(): m.end() + 12000]
    stop = re.search(r"price\s*/\s*earning|p\s*/\s*e\s+ratio", chunk, re.I)
    eps_part = chunk[: stop.start() if stop else len(chunk)]
    best = None
    for ln in eps_part.splitlines():
        if re.search(r"weighted|average", ln, re.I):
            continue
        mm = _YEAR_ROW.match(" ".join(ln.split()))
        if not mm:
            continue
        year = int(mm.group(1) or mm.group(2))
        vals = [v for ok, v in (token_value(t) for t in mm.group(3).split()) if ok and v is not None]
        if vals and (best is None or year > best[0]):
            best = (year, vals[0])
    if best:
        out["eps_year"], out["eps_basic"] = f"FY{best[0]:02d}", best[1]
        if upper_band and best[1] > 0:
            out["pe_at_upper_band"] = round(upper_band / best[1], 2)
    pm = re.search(r"(?:upper\s+end|cap\s+price|higher\s+end)[^\n]{0,160}?(\d{1,4}(?:\.\d+)?)\s*(?:x|times)?\s*$",
                   chunk, re.I | re.M)
    if pm:
        out["pe_stated"] = float(pm.group(1))
    return out


def parse_market_cap(text: str) -> float | None:
    """Post-issue market capitalisation at the upper end of the price band, in Rs crore."""
    m = re.search(r"(?:post[- ]issue\s+|post[- ]offer\s+)?market\s+capitali[sz]ation[^\n.]{0,160}?(?:upper\s+end|upper\s+band|cap\s+price|offer\s+price|"
                  r"higher\s+end)[^\n]{0,120}?(?:rs\.?|₹|inr)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|million|mn|lakhs?|lacs?)", text, re.I)
    if not m:
        return None
    v = parse_number(m.group(1))
    return round(v * to_crore_factor(m.group(2)), 2) if v else None
