"""Offer size, EPS / P/E and market capitalisation."""

from __future__ import annotations

import re
from typing import Any

from .models import Offer
from .numbers import parse_number, to_crore_factor, token_value

RUPEES_PER_CRORE = 1e7
COVER_CHARS = 40_000  # the cover pages, where the offer amounts are
CLAUSE_CHARS = 900
MAX_CLAUSES = 8

_AMOUNT_RX = re.compile(r"aggregating\s+(?:up\s+)?to\s+(?:₹|rs\.?|inr|`)?\s*(\[\s*[●•]\s*\]|[●•]|[\d,]+(?:\.\d+)?)\s*"
                        r"(crores?|cr\.?|million|mn|lakhs?|lacs?)?", re.I)
_SHARES_RX = re.compile(r"(?:up\s+to\s+)?([\d,]{4,}|\[\s*[●•]\s*\])\s+(?:fully\s+paid[- ]up\s+)?equity\s+shares", re.I)
_FRESH_RX = re.compile(r"\bfresh\s+issue\s+of\b", re.I)
_OFS_RX = re.compile(r"\boffer\s+for\s+sale\s+of\b", re.I)
_AFTER_FRESH_RX = re.compile(r"\boffer\s+for\s+sale|selling\s+shareholders?|employee\s+reservation", re.I)
_AFTER_OFS_RX = re.compile(r"\bfresh\s+issue|employee\s+reservation|net\s+offer|the\s+offer\s+(?:shall|will)\s+constitute|"
                           r"\b(?:comprising|consisting)\b", re.I)
# "... AGGREGATING UP TO ₹ 4,000.00 MILLION ("FRESH ISSUE" OR THE "ISSUE")": the whole issue is fresh
_ONLY_FRESH_RX = re.compile(_AMOUNT_RX.pattern + r"[^\n]{0,8}\(\s*[“\"]\s*fresh\s+issue\s*[”\"]", re.I)
_NONE_RX = r"(?:does\s+not\s+(?:include|comprise|have)|\bno|without)\s+(?:an?\s+|any\s+)?"


def _clauses(text: str, start: re.Pattern[str], stop: re.Pattern[str]) -> list[str]:
    """Text from each mention of `start` to the start of the next clause."""
    clauses = []
    for match in list(start.finditer(text))[:MAX_CLAUSES]:
        clause = text[match.start(): match.start() + CLAUSE_CHARS]
        end = stop.search(clause, match.end() - match.start())
        clauses.append(clause[: end.start()] if end else clause)
    return clauses


def _amount_and_shares(clauses: list[str], upper_band: float | None) -> tuple[float | None, int | None, str]:
    """(amount in crore, shares, how the amount was found), from the first clause that gives each."""
    amount = shares = None
    how = ""
    for clause in clauses:
        stated, count = _AMOUNT_RX.search(clause), _SHARES_RX.search(clause)
        clause_shares = int(count.group(1).replace(",", "")) if count and count.group(1)[0].isdigit() else None
        if shares is None:
            shares = clause_shares
        same_offer = clause_shares is None or clause_shares == shares  # later clauses can be one seller's part
        if amount is None and same_offer and stated and stated.group(1)[0].isdigit() and stated.group(2):
            amount = round(float(stated.group(1).replace(",", "")) * to_crore_factor(stated.group(2)), 2)
            how = "amount stated"
    if amount is None and shares and upper_band:
        amount, how = round(shares * upper_band / RUPEES_PER_CRORE, 2), "shares x upper band"
    return amount, shares, how


def parse_offer(text: str, upper_band: float | None = None, notes: list[str] | None = None) -> Offer:
    """Fresh issue and offer for sale from the cover pages.

    An amount printed as [●] is worked out as shares x upper band; without the band, only the share count is returned."""
    cover = text[:COVER_CHARS]
    flat = " ".join(cover.split())
    fresh, fresh_shares, fresh_how = _amount_and_shares(_clauses(flat, _FRESH_RX, _AFTER_FRESH_RX), upper_band)
    ofs, ofs_shares, ofs_how = _amount_and_shares(_clauses(flat, _OFS_RX, _AFTER_OFS_RX), upper_band)
    if fresh is None:
        only_fresh = _ONLY_FRESH_RX.search(flat)
        if only_fresh and only_fresh.group(1)[0].isdigit() and only_fresh.group(2):
            fresh = round(float(only_fresh.group(1).replace(",", "")) * to_crore_factor(only_fresh.group(2)), 2)
            fresh_how = "amount stated"

    has_ofs, has_fresh = bool(_OFS_RX.search(flat)), bool(_FRESH_RX.search(flat)) or fresh is not None
    no_ofs = (not has_ofs or re.search(r"(?:only|entirely|solely)\s+(?:of\s+)?(?:a\s+)?fresh\s+issue", flat, re.I)
              or re.search(_NONE_RX + r"offer\s+for\s+sale", flat, re.I))
    no_fresh = (not has_fresh or re.search(r"(?:only|entirely|purely|solely)\s+(?:of\s+)?(?:an\s+)?offer\s+for\s+sale", flat, re.I)
                or re.search(_NONE_RX + r"fresh\s+issue", flat, re.I))
    if ofs is None and ofs_shares is None and fresh is not None and no_ofs:
        ofs = 0.0
    if fresh is None and fresh_shares is None and (ofs is not None or ofs_shares) and no_fresh:
        fresh = 0.0
    if notes is not None:
        notes += [f"{name}: {how}" for name, how in (("fresh issue", fresh_how), ("offer for sale", ofs_how)) if how]
    total = round(fresh + ofs, 2) if fresh is not None and ofs is not None else None
    return Offer(fresh_cr=fresh, ofs_cr=ofs, total_cr=total, fresh_shares=fresh_shares, ofs_shares=ofs_shares)


_EPS_HEADING_RX = re.compile(r"basic\s+(?:and|&)\s+diluted\s+(?:earnings?|eps)|basis\s+for\s+(?:the\s+)?(?:offer|issue)\s+price", re.I)
EPS_TABLE_CHARS = 1500
# "March 31, 2026 9.28 6.75 3", "Fiscal 2026 ...", "Financial Year ended March 31, 2026 ...", "2026 4.14 3"
_EPS_ROW_RX = re.compile(r"^(?:(?:for\s+the\s+)?(?:fiscal|fy|f\.y\.|financial\s+year|year)?(?:\s+ended)?\s*(?:on\s+)?(?:march\s+31,?\s*)?)"
                         r"(?:20\d{2}\s*[-–]\s*)?(?:20)?(\d{2})\s+(?=[\d(\[-])(.*)$", re.I)
_STUB_ROW_RX = re.compile(r"months?|period|quarter|june|september|december", re.I)


def _eps_table(chunk: str) -> dict[int, float]:
    """{fiscal year: basic EPS} from one 'Basic and diluted EPS' table, which ends at its 'Weighted average' row."""
    rows: dict[int, float] = {}
    for raw in chunk.splitlines():
        line = " ".join(raw.split())
        if re.match(r"weighted\s+average", line, re.I):
            break
        row = None if _STUB_ROW_RX.search(line) else _EPS_ROW_RX.match(line)
        if not row:
            continue
        values = [value for is_value, value in map(token_value, row.group(2).split()) if is_value and value is not None]
        if len(values) >= 2:  # EPS and its weight, at least: a lone number is a page number or a date
            rows.setdefault(int(row.group(1)), values[0])
    return rows


def parse_eps_pe(text: str, upper_band: float | None) -> dict[str, Any]:
    """Latest basic EPS from 'Basis for Offer Price', P/E at the upper band (computed) and the RHP's stated P/E."""
    result: dict[str, Any] = {"eps_basic": None, "eps_year": None, "pe_at_upper_band": None, "pe_stated": None}
    for match in _EPS_HEADING_RX.finditer(text):
        rows = _eps_table(text[match.end(): match.end() + EPS_TABLE_CHARS])
        if not rows:
            continue
        year = max(rows)
        result.update(eps_year=f"FY{year:02d}", eps_basic=rows[year])
        if upper_band and rows[year] > 0:
            result["pe_at_upper_band"] = round(upper_band / rows[year], 2)
        stated = re.search(r"basic\s+eps[^\n]{0,60}(?:upper\s+end|cap\s+price|higher\s+end)[^\n]{0,60}?(\d{1,4}(?:\.\d+)?)\s*(?:x|times)?\s*$",
                           text[match.end(): match.end() + 4 * EPS_TABLE_CHARS], re.I | re.M)
        if stated:
            result["pe_stated"] = float(stated.group(1))
        break
    return result


_MARKET_CAP_RX = re.compile(
    r"market\s+capitali[sz]ation[^\n.]{0,160}?(?:upper\s+end|upper\s+band|cap\s+price|offer\s+price|higher\s+end)[^\n]{0,120}?"
    r"(?:rs\.?|₹|inr)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|million|mn|lakhs?|lacs?)", re.I)


def parse_market_cap(text: str) -> float | None:
    """Post-issue market capitalisation at the upper end of the price band, in Rs crore.

    An RHP is filed before the price band is set, so this is normally [●]. The final prospectus states it."""
    match = _MARKET_CAP_RX.search(text)
    value = parse_number(match.group(1)) if match else None
    return round(value * to_crore_factor(match.group(2)), 2) if match and value else None
