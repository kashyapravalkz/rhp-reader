"""Restated revenue, EBITDA, profit and EPS from the "Restated financial information" tables."""

from __future__ import annotations

import math
import re
from typing import Any

from .diagnostics import Diagnostics
from .models import FinancialYear
from .numbers import row_values, unit_factor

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
TOTAL_INCOME_RX = re.compile(r"total\s+(?:income|revenue)", re.I)
PAT_RX = re.compile(r"(?:restated\s+)?(?:net\s+)?(?:profit|loss)\s*(?:/\s*\(?\s*(?:loss|profit)\s*\)?)?\s*(?:after\s+tax(?:es)?)?\s*"
                    r"for\s+the\s+(?:year|period)(?:\s*/\s*(?:year|period))?|"
                    r"(?:profit|loss)\s*(?:/\s*\(?\s*(?:loss|profit)\s*\)?)?\s+after\s+tax|(?<![a-z])pat(?![a-z])|net\s+profit", re.I)
PAT_EXCLUDE = re.compile(r"before\s+tax|non[- ]controlling|other\s+comprehensive|margin|%", re.I)
EBITDA_RX = re.compile(r"(?<![a-z])ebitda(?![a-z])|earnings\s+before\s+interest,?\s+tax(?:es)?,?\s+depreciation", re.I)
EBITDA_EXCLUDE = re.compile(r"margin|%|adjusted", re.I)
EPS_ROW_RX = re.compile(r"basic\s+(?:eps|earnings\s+per\s+(?:equity\s+)?share)|eps\s*[-–(:]?\s*basic|"
                        r"earnings\s+per\s+(?:equity\s+)?share\s*[-–:(]?\s*basic|^\s*basic\b", re.I)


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


def _map_columns(vals: list[float | None], cols: list[Any]) -> dict[Any, float | None] | None:
    if cols and len(vals) == len(cols):
        return dict(zip(range(len(cols)), vals, strict=False))
    if cols and len(vals) == len(cols) + 1:  # a leading note-number column
        return dict(zip(range(len(cols)), vals[1:], strict=False))
    return None


def parse_fin_chunk(chunk: str, basis: str) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    """One restated table -> {"basis", "unit", "years": {yy: {revenue, pat, ebitda, eps}}, ...} and problems."""
    probs: list[tuple[str, str]] = []
    lines = [" ".join(x.split()) for x in chunk.splitlines() if x.strip()]
    factor, unit_word = unit_factor(chunk[:3000])
    first_row = min([i for i, ln in enumerate(lines) if REV_RX.search(ln) or TOTAL_INCOME_RX.search(ln)] or [len(lines)])
    cols = column_labels(" ".join(lines[: first_row]))
    rev, rev_label = row_values(lines, REV_RX)
    if rev is None:
        rev, rev_label = row_values(lines, TOTAL_INCOME_RX)
        if rev is not None:
            probs.append(("note", "revenue taken from 'Total income' (no 'Revenue from operations' row)"))
    if rev is None:
        return None, [("ROW_NOT_FOUND", "no 'Revenue from operations' or 'Total income' row")]
    pat, pat_label = row_values(lines, PAT_RX, PAT_EXCLUDE)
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
        mapped = _map_columns(vals, cols)
        if mapped is not None:
            for idx, v in mapped.items():
                if cols[idx] != "stub":
                    years.setdefault(cols[idx], {})[name] = v
            return
        # no usable header: latest year first; with 4+ values the first is usually a stub period
        vv = vals[1:] if len(vals) >= 4 and (not cols or "stub" in cols) else vals
        labels = year_cols if len(year_cols) == len(vv) else list(range(len(vv), 0, -1))
        for lab, v in zip(labels, vv, strict=False):
            years.setdefault(lab, {})[name] = v

    for name, vals in (("revenue", rev), ("pat", pat), ("ebitda", ebitda), ("eps", eps)):
        put(name, vals)
    if pat is None:
        probs.append(("ROW_NOT_FOUND", "no profit / (loss) for the year row"))
    real_years = all(isinstance(k, int) and k >= 10 for k in years)
    return ({"basis": basis, "unit_factor": factor, "unit": unit_word, "years": years, "labels_known": real_years,
             "revenue_label": (rev_label or "").lower()}, probs)


def extract_financials(text: str, diag: Diagnostics) -> dict[str, Any] | None:
    """Best restated table: consolidated preferred over standalone, more complete over less."""
    found = list(FIN_SECTION_RX.finditer(text))
    if not found:
        diag.bad("financials", "SECTION_NOT_FOUND", "no 'Restated ... financial information' heading")
        return None
    best, best_key, problems = None, None, []
    for m in found:
        heading = m.group(0).lower()
        around = text[max(0, m.start() - 120): m.end() + 200].lower()
        basis = "consolidated" if "consolidated" in heading or "consolidated" in around else \
            "standalone" if "standalone" in heading or "standalone" in around else "unspecified"
        cand, probs = parse_fin_chunk(text[m.start(): m.start() + 9000], basis)
        problems.extend(probs)
        if not cand:
            continue
        n_pat = sum(1 for y in cand["years"].values() if y.get("pat") is not None and y.get("revenue") is not None)
        key = (n_pat, {"consolidated": 2, "unspecified": 1, "standalone": 0}[basis], len(cand["years"]), cand["unit_factor"] is not None)
        if best_key is None or key > best_key:
            best, best_key = cand, key
    if best is None:
        code, det = next(((c, d) for c, d in problems if c != "note"), ("ROW_NOT_FOUND", "rows not found"))
        diag.bad("financials", code, det)
        return None
    for c, d in problems:
        if c == "note":
            diag.note("financials", "OK", d)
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
    """Unit factor to crore. Stated unit first, checked with the P/E cross-check; inferred when not stated."""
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
        g = pe_gap(stated)
        if g is not None and g > math.log(1.6):
            for f in (stated * 10, stated / 10, stated * 100, stated / 100):
                g2 = pe_gap(f)
                if g2 is not None and g2 < math.log(1.6):
                    diag.note("financials", "UNIT_CORRECTED", f"table says {fin.get('unit')}, numbers fit x{f / stated:g}")
                    return f
        return stated
    scores = {f: pe_gap(f) for f in (1.0, 0.1, 0.01)}
    good = [f for f, g in scores.items() if g is not None and g < math.log(1.6)]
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
