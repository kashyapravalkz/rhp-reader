"""The anchor investor allocation notice: price, every allottee, shares and amount."""

from __future__ import annotations

import re

from .models import AnchorBook, AnchorEntry
from .numbers import parse_number

_NUMBER = r"-?\(?[\d,]*\d(?:\.\d+)?\)?"
_PRICE_RX = re.compile(
    r"(?:allocation\s+price|anchor\s+investor\s+(?:offer\s+|issue\s+)?price|price\s+of)[^\d₹\n]{0,40}?"
    r"(?:rs\.?|inr|₹|`)\s*([\d,]+(?:\.\d+)?)", re.I)
_ROW_RX = re.compile(r"^(\d{1,3})[\.\)]?\s+(.*)$")
RUPEES_PER_CRORE = 1e7
MIN_SHARES = 100
MIN_BOOK_CR = 1.0  # smaller totals mean the rows were not allotments


def parse_anchor_allocation(text: str, upper_band: float | None = None) -> AnchorBook | None:
    """Rows of serial number, investor, shares, [% of the anchor portion], amount in rupees.

    A row whose stated amount is not shares x price (within 1%) is dropped. `upper_band` is the price to use
    when the notice does not state one. Returns None when no reliable rows are found."""
    match = _PRICE_RX.search(text)
    price = (parse_number(match.group(1)) if match else None) or upper_band
    if not price or price <= 0:
        return None
    entries = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        row = _ROW_RX.match(line)
        if not row or re.search(r"\btotal\b", line, re.I):
            continue
        words = row.group(2).split(" ")
        cells: list[str] = []
        while words and re.fullmatch(_NUMBER + r"%?", words[-1]):
            cells.insert(0, words.pop())
        name = " ".join(words).strip(" -:|")
        if len(cells) < 2 or not re.search(r"[A-Za-z]{3}", name):
            continue
        shares = parse_number(cells[0].rstrip("%"))
        if shares is None or shares < MIN_SHARES or shares != int(shares):
            continue
        amount_cr = shares * price / RUPEES_PER_CRORE
        stated = parse_number(cells[-1].rstrip("%"))
        if stated and stated > shares and abs(stated / RUPEES_PER_CRORE - amount_cr) > 0.01 * amount_cr + 0.01:
            continue
        entries.append(AnchorEntry(name=name, shares=int(shares), amount_cr=round(amount_cr, 4)))
    if sum(entry.amount_cr for entry in entries) < MIN_BOOK_CR:
        return None
    return AnchorBook(price=price, entries=entries)
