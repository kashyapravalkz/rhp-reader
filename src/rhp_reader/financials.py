"""Restated revenue, EBITDA, profit and EPS from the "Restated financial information" tables."""

from __future__ import annotations

import math
import re
from typing import Any

from .diagnostics import Diagnostics
from .models import FinancialYear
from .numbers import row_values, unit_factor

MAX_PE_GAP = math.log(1.6)  # largest accepted ratio between two ways of working out the P/E
MAX_PROFIT_TO_REVENUE = 1.05  # other income can lift profit slightly above revenue
FIN_SECTION_RX = re.compile(
    r"restated\s+(?:(consolidated|standalone)\s+)?(?:summary\s+)?(?:statements?\s+of\s+(?:profit|assets)|financial\s+(?:information|statements?)|summary\s+statements?)|"
    r"summary\s+of\s+(?:the\s+)?(?:restated\s+)?(consolidated|standalone)?\s*financial\s+(?:information|statements?)|"
    r"(consolidated|standalone)?\s*summary\s+financial\s+information", re.I)
STUB_RX = r"(?:six|nine|three|6|9|3)\s+months?\s+(?:period\s+)?ended[^\n]{0,30}?(?:20)?\d{2}\b|(?:period|quarter)\s+ended[^\n]{0,30}?20\d{2}"
YEAR_RX = (r"(?:fiscal|financial\s+year|f\.?y\.?)\s*(20\d{2}|\d{2})(?:\s*[-–/]\s*(20\d{2}|\d{2}))?(?!\d)|"
           r"(?:year\s+ended\s+)?march\s+31,?\s*(20\d{2})|31(?:st)?[\s.\-/]+(?:march|mar|03)[\s.\-/,]+(20\d{2}|\d{2})(?!\d)")
COL_RX = re.compile(rf"(?P<stub>{STUB_RX})|(?P<year>{YEAR_RX})", re.I)
REV_RX = re.compile(r"revenue\s+from\s+(?:contract\s+with\s+customers|operations)|income\s+from\s+operations|net\s+sales", re.I)
TOTAL_REV_RX = re.compile(r"total\s+revenue\s+from\s+operations?", re.I)
TOTAL_INCOME_RX = re.compile(r"total\s+(?:income|revenue)", re.I)
_PROFIT = r"(?:restated\s+)?(?:net\s+)?(?:profit|loss|\(loss\))\s*(?:/\s*\(?\s*(?:loss|profit)\s*\)?)?"
PAT_RX = re.compile(_PROFIT + r"\s*(?:after\s+tax(?:es)?)?\s*for\s+the\s+(?:year|period)(?:\s*/\s*(?:year|period))?|" + _PROFIT + r"\s+after\s+tax", re.I)
SHORT_PAT_RX = re.compile(r"(?<![a-z])pat(?![a-z])|net\s+profit", re.I)  # used only when no full label is found
PAT_EXCLUDE = re.compile(r"\bbefore\b|non[- ]controlling|comprehensive|margin|%|share\s+of|associates?\b|joint\s+venture|attributable|discontinued", re.I)
EBITDA_RX = re.compile(r"(?<![a-z])ebitda(?![a-z])|earnings\s+before\s+interest,?\s+tax(?:es)?,?\s+depreciation", re.I)
EBITDA_EXCLUDE = re.compile(r"margin|%|adjusted", re.I)
EPS_ROW_RX = re.compile(r"basic\s+(?:eps|earnings\s+per\s+(?:equity\s+)?share)|eps\s*[-–(:]?\s*basic|"
                        r"earnings\s+per\s+(?:equity\s+)?share\s*[-–:(]?\s*basic|^\W*(?:[a-z0-9]{1,3}[\).]\s*)?basic\b", re.I)


def column_labels(head: str) -> list[Any]:
    """Ordered column labels from a table header: 'stub' or the fiscal year (two digits)."""
    cols: list[Any] = []
    for m in COL_RX.finditer(head):
        if m.group("stub"):
            cols.append("stub")
            continue
        a, b, c, d = m.groups()[2:6]
        y = (b or a) if a else (c or d)
        if not y:
            continue
        cols.append(int(str(y)[-2:]))
    seen, out = set(), []
    for c in cols:  # a year printed twice in a header is one column
        if c == "stub" or c not in seen:
            out.append(c)
            if c != "stub":
                seen.add(c)
    return out


def _align(vals: list[float | None], cols: list[Any]) -> list[float | None] | None:
    """The values under the header's columns, or None when the counts differ."""
    if len(vals) == len(cols):
        return vals
    return vals[1:] if len(vals) == len(cols) + 1 else None  # a leading note-number column


def parse_fin_chunk(chunk: str, basis: str) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    """One restated table -> {"basis", "unit", "years": {yy: {revenue, pat, ebitda, eps}}, ...} and problems."""
    probs: list[tuple[str, str]] = []
    lines = [" ".join(x.split()) for x in chunk.splitlines() if x.strip()]
    factor, unit_word = unit_factor(chunk[:3000])
    first_row = min([i for i, ln in enumerate(lines) if REV_RX.search(ln) or TOTAL_INCOME_RX.search(ln)] or [len(lines)])
    cols = column_labels(" ".join(lines[: first_row]))
    rev, rev_label = row_values(lines, TOTAL_REV_RX)
    if rev is None:
        rev, rev_label = row_values(lines, REV_RX)
    if rev is None:
        rev, rev_label = row_values(lines, TOTAL_INCOME_RX)
        if rev is not None:
            probs.append(("note", "revenue taken from 'Total income' (no 'Revenue from operations' row)"))
    if rev is None:
        return None, [("ROW_NOT_FOUND", "no 'Revenue from operations' or 'Total income' row")]
    pat, pat_label = row_values(lines, PAT_RX, PAT_EXCLUDE)
    if pat is None:
        pat, pat_label = row_values(lines, SHORT_PAT_RX, PAT_EXCLUDE)
    if pat and pat_label and re.match(r"(?:restated\s+)?(?:net\s+)?loss", pat_label, re.I) and all(v is None or v >= 0 for v in pat):
        pat = [None if v is None else -v for v in pat]  # a "Loss for the year" row printed without brackets
        probs.append(("note", "'Loss for the year' row read as negative profit"))
    ebitda, _ = row_values(lines, EBITDA_RX, EBITDA_EXCLUDE)
    eps, _ = row_values(lines, EPS_ROW_RX)
    year_cols = [c for c in cols if c != "stub"]
    if not year_cols:
        probs.append(("HEADER_NOT_FOUND", "no fiscal-year header; assumed latest year first"))
    years: dict[int, dict[str, float | None]] = {}

    def put(name: str, vals: list[float | None] | None) -> None:
        if not vals:
            return
        if cols:  # a row that does not line up with the header is left out rather than guessed
            for column, value in zip(cols, _align(vals, cols) or [], strict=False):
                if column != "stub":
                    years.setdefault(column, {})[name] = value
            return
        # no header at all: latest year first; with 4 or more values the first is usually a part-year
        full_years = vals[1:] if len(vals) >= 4 else vals
        for key, value in zip(range(len(full_years), 0, -1), full_years, strict=True):
            years.setdefault(key, {})[name] = value

    for name, vals in (("revenue", rev), ("pat", pat), ("ebitda", ebitda), ("eps", eps)):
        put(name, vals)
    if not any(row.get("revenue") is not None for row in years.values()):
        return None, [("HEADER_NOT_FOUND", "the year headings do not line up with the revenue row")]
    if pat is None:
        probs.append(("ROW_NOT_FOUND", "no profit / (loss) for the year row"))
    real_years = all(isinstance(k, int) and k >= 10 for k in years)
    return ({"basis": basis, "unit_factor": factor, "unit": unit_word, "years": years, "labels_known": real_years,
             "columns": cols, "revenue_values": _align(rev, cols) or [],
             "revenue_label": (rev_label or "").lower()}, probs)


# the title line of a restated statement: "SUMMARY OF RESTATED CONSOLIDATED STATEMENT OF PROFIT AND LOSS"
_STATEMENT_RX = re.compile(r"^\W*(?:annexure[^\n]{0,20}\W\s*)?(?:summary|restated)[^\n]{0,60}statements?\s+of\s+profit\s+(?:and|&)\s+loss[^\n]{0,40}$",
                           re.I | re.M)
CHUNK_CHARS = 9000
MAX_HEADINGS = 60


def _statements(text: str) -> list[tuple[str, str]]:
    """(title line, text up to the next title or the end of the page) for every restated statement of profit and loss."""
    found = []
    for page in text.split("\f"):
        titles = list(_STATEMENT_RX.finditer(page))
        ends = [title.start() for title in titles[1:]] + [len(page)]
        for title, end in zip(titles, ends, strict=False):  # a page without a title still has an end
            chunk = page[title.start(): end]
            if TOTAL_INCOME_RX.search(chunk) or REV_RX.search(chunk):
                found.append((title.group(0), chunk))
    return found


def _basis(heading: str) -> str:
    heading = heading.lower()
    return "consolidated" if "consolidated" in heading else "standalone" if "standalone" in heading else "unspecified"


def _add_ebitda(table: dict[str, Any], text: str) -> None:
    """EBITDA is not in the statement itself. It is taken from a key-indicator table on a page that repeats the same revenue."""
    columns, revenue = table["columns"], table["revenue_values"]
    if any(row.get("ebitda") is not None for row in table["years"].values()) or not columns or len(columns) != len(revenue):
        return
    for page in text.split("\f"):
        if not EBITDA_RX.search(page):
            continue
        lines = [" ".join(line.split()) for line in page.splitlines() if line.strip()]
        repeated, _ = row_values(lines, REV_RX)
        ebitda, _ = row_values(lines, EBITDA_RX, EBITDA_EXCLUDE)
        if not repeated or not ebitda or len(repeated) != len(revenue) or len(ebitda) != len(revenue):
            continue
        if all(a is not None and b is not None and abs(a - b) <= 0.001 * abs(b) for a, b in zip(repeated, revenue, strict=True)):
            for column, value in zip(columns, ebitda, strict=True):
                if column != "stub":
                    table["years"][column]["ebitda"] = value
            return


def extract_financials(text: str, diag: Diagnostics) -> dict[str, Any] | None:
    """Best restated table: consolidated preferred over standalone, more complete over less, earlier over later."""
    candidates = [(_basis(title), chunk) for title, chunk in _statements(text)]
    if not candidates:
        found = list(FIN_SECTION_RX.finditer(text))[:MAX_HEADINGS]
        if not found:
            diag.bad("financials", "SECTION_NOT_FOUND", "no restated statement of profit and loss")
            return None
        candidates = [(_basis(text[max(0, m.start() - 120): m.end() + 200]), text[m.start(): m.start() + CHUNK_CHARS]) for m in found]
    best, best_key = None, None
    problems: list[tuple[str, str]] = []
    for basis, chunk in candidates:
        table, chunk_problems = parse_fin_chunk(chunk, basis)
        if not table:
            problems += chunk_problems
            continue
        complete = sum(1 for row in table["years"].values() if row.get("pat") is not None and row.get("revenue") is not None)
        key = (min(complete, 3), {"consolidated": 2, "unspecified": 1, "standalone": 0}[basis], table["unit_factor"] is not None)
        if best_key is None or key > best_key:
            best, best_key, best_problems = table, key, chunk_problems
    if best is None:
        code, detail = next(((c, d) for c, d in problems if c != "note"), ("ROW_NOT_FOUND", "rows not found"))
        diag.bad("financials", code, detail)
        return None
    for code, detail in best_problems:
        if code == "note":
            diag.note("financials", "OK", detail)
    _add_ebitda(best, text)
    return best


def scrr_plausible(issue_cr: float, mcap_est_cr: float) -> bool:
    """Is an issue of `issue_cr` consistent with a company worth about `mcap_est_cr` at the upper band?
    Uses SCRR Rule 19(2)(b) minimum public offer (25% up to Rs 1,600 cr; Rs 400 cr up to Rs 4,000 cr; 10% up to
    Rs 1 lakh cr; smaller above) with 20% slack, because the estimate uses pre-issue EPS."""
    if mcap_est_cr <= 0 or issue_cr <= 0 or issue_cr > 1.25 * mcap_est_cr:
        return False
    frac = issue_cr / mcap_est_cr
    if mcap_est_cr <= 1600:
        return frac >= 0.20
    if mcap_est_cr <= 4000:
        return issue_cr >= 320
    if mcap_est_cr <= 50_000:
        return frac >= 0.08
    if mcap_est_cr <= 100_000:
        return frac >= 0.04
    return frac >= 0.02


def resolve_units(fin: dict[str, Any], eps: float | None, upper_band: float | None, issue_cr: float | None,
                  mcap_cr: float | None, diag: Diagnostics) -> float | None:
    """Unit factor to crore. A stated unit is checked against EPS and offer size, never changed; an unstated one is inferred."""
    yrs = fin["years"]
    latest = max((k for k in yrs if yrs[k].get("pat") not in (None, 0)), default=None)
    pat_raw = yrs[latest]["pat"] if latest is not None else None

    # A misread market cap must not "correct" a unit that is right, so it counts only when the offer size fits it.
    trusted_mcap = mcap_cr if mcap_cr and (not issue_cr or scrr_plausible(issue_cr, mcap_cr)) else None

    def pe_gap(f: float) -> float | None:
        if not (pat_raw and pat_raw > 0 and eps and eps > 0 and upper_band):
            return None
        pe_eps = upper_band / eps
        if trusted_mcap:
            return abs(math.log((trusted_mcap / (pat_raw * f)) / pe_eps))
        if issue_cr:  # SCRR 19(2)(b): the offer must be a minimum share of the post-issue company
            mcap_est = pat_raw * f * pe_eps
            return 0.0 if scrr_plausible(issue_cr, mcap_est) else math.log(3)
        return None

    stated = fin.get("unit_factor")
    if stated is not None:
        gap = pe_gap(stated)
        if gap is not None and gap > MAX_PE_GAP:  # a wrong row or a wrong unit: either way the numbers cannot be used
            diag.bad("financials", "SANITY_REJECTED", f"profit, EPS and offer size do not fit together in Rs {fin.get('unit')}")
            return None
        return stated
    scores = {f: pe_gap(f) for f in (1.0, 0.1, 0.01)}
    good = [f for f, g in scores.items() if g is not None and g < MAX_PE_GAP]
    if len(good) == 1:
        diag.note("financials", "UNIT_INFERRED", {1.0: "crore", 0.1: "million", 0.01: "lakh"}[good[0]])
        return good[0]
    diag.bad("financials", "UNIT_UNKNOWN", "no '(₹ in lakh / million / crore)' line and EPS / issue size could not settle it"
             if not good else "two units fit equally well")
    return None


def _year_label(key: int, latest: int, labels_known: bool) -> str:
    if labels_known:
        return f"FY{key:02d}"
    return "latest" if key == latest else f"latest-{latest - key}"


def build_financials(fin: dict[str, Any], factor: float, diag: Diagnostics) -> tuple[list[FinancialYear] | None, list[dict[str, Any]]]:
    """(years with both revenue and profit, oldest first; every row found). The first is None when a check fails."""
    def crore(value: float | None) -> float | None:
        return None if value is None else round(value * factor, 4)

    latest = max(fin["years"])
    table = [{"year": _year_label(key, latest, fin["labels_known"]), "revenue_cr": crore(row.get("revenue")),
              "ebitda_cr": crore(row.get("ebitda")), "pat_cr": crore(row.get("pat")), "eps": row.get("eps")}
             for key, row in sorted(fin["years"].items())]
    full = [row for row in table if row["revenue_cr"] is not None and row["pat_cr"] is not None]
    if not full:
        diag.bad("financials", "ROW_NOT_FOUND", "revenue found but no profit row")
        return None, table
    if any(row["revenue_cr"] <= 0 for row in full):
        diag.bad("financials", "SANITY_REJECTED", "revenue is zero or negative in a year")
        return None, table
    if any(row["pat_cr"] > row["revenue_cr"] * MAX_PROFIT_TO_REVENUE for row in full):
        diag.bad("financials", "SANITY_REJECTED", "profit larger than revenue: columns or rows misread")
        return None, table
    years = [FinancialYear(label=row["year"], revenue_cr=row["revenue_cr"], pat_cr=row["pat_cr"],
                           ebitda_cr=row["ebitda_cr"], eps=row["eps"]) for row in full]
    diag.ok("financials", f"{len(years)} year(s), {fin['basis']}, unit {fin.get('unit') or 'inferred'}")
    return years, table
