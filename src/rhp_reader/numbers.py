"""Numbers, units and table rows as they appear in text extracted from an RHP."""

from __future__ import annotations

import re


def to_crore_factor(word: str) -> float:
    """Factor that converts an amount stated in `word` (crore, million, lakh ...) to crore."""
    w = word.lower()
    return 1.0 if w.startswith("cr") else 0.1 if w.startswith(("mil", "mn")) else 0.01 if w.startswith(("lakh", "lac")) else 1.0


_NIL = {"-", "–", "—", "na", "n.a.", "n.a", "nil", "[●]", "●", "[•]", "•"}
UNIT_RX = re.compile(r"(?:₹|rs\.?|inr|amount|figures|all\s+amounts?)\s*(?:are\s+)?(?:in\s+)?(?:₹|rs\.?|inr)?\s*"
                     r"(lakhs?|lacs?|millions?|mn|crores?|cr\.?)(?![a-z])|\bin\s+(?:₹|rs\.?|inr)?\s*(lakhs?|lacs?|millions?|mn|crores?)(?![a-z])",
                     re.I)


def unit_factor(chunk: str) -> tuple[float | None, str | None]:
    """(factor to crore, the unit word) from a line like '(₹ in million)'; (None, None) when no unit is stated."""
    m = UNIT_RX.search(chunk)
    if not m:
        return None, None
    word = (m.group(1) or m.group(2)).lower()
    return to_crore_factor(word), word


def token_value(tok: str) -> tuple[bool, float | None]:
    """(is a value cell, value). Nil markers count as cells with no value, so columns stay aligned."""
    t = tok.strip().strip("₹*#^†").replace("`", "")
    if t.lower() in _NIL:
        return True, None
    neg = t.startswith("(") and t.endswith(")")
    core = t.strip("()").replace(",", "")
    if core.startswith("-") and len(core) > 1:
        neg, core = True, core[1:]
    if re.fullmatch(r"\d+(?:\.\d+)?", core):
        v = float(core)
        return True, -v if neg else v
    return False, None


def _values_in(text: str, only_values: bool = False) -> list[float | None] | None:
    """Consecutive value cells in `text` (skipping the label words before them). only_values: the line must
    contain nothing but values (a wrapped continuation line)."""
    vals: list[float | None] = []
    for tok in text.split():
        is_val, v = token_value(tok)
        if is_val:
            vals.append(v)
        elif vals or only_values:
            if only_values:
                return None
            break
    return vals


def row_values(lines: list[str], label_rx: re.Pattern, exclude: re.Pattern | None = None) -> tuple[list[float | None] | None, str | None]:
    """Values of the first row whose label matches; numbers may sit on the same line or wrap onto the next lines,
    and a label may wrap before its numbers ('Restated profit / (loss) for the' + 'year 448.3 371.2')."""
    clean = [re.sub(r"(?<=[A-Za-z\)])\(\d{1,2}\)", " ", ln) for ln in lines]  # footnote markers like EBITDA(1)
    for i, line in enumerate(clean):
        cand = [line]
        if i + 1 < len(clean) and not re.search(r"\d", line):
            cand.append(line + " " + clean[i + 1])
        for text in cand:
            m = label_rx.search(text)
            if not m or (exclude and exclude.search(text)):
                continue
            vals = _values_in(text[m.end():]) or []
            j = i + (2 if text is not line else 1)
            while len(vals) < 2 and j < len(clean) and j <= i + 3:
                more = _values_in(clean[j], only_values=True)
                if not more:
                    break
                vals += more
                j += 1
            if any(v is not None for v in vals):
                return vals, m.group(0)
    return None, None


def parse_number(tok: str) -> float | None:
    """'1,234.5' or '(1,234.5)' as a float (brackets mean negative); None when it is not a number."""
    t = tok.strip().replace(",", "")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v
