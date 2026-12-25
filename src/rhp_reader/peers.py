"""The listed-peer P/E table from "Basis for Offer Price"."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .diagnostics import Diagnostics
from .models import Peer
from .numbers import token_value

MAX_PEER_HEADINGS = 40
PEER_SECTION_RX = re.compile(
    r"comparisons?\s+(?:of\s+(?:key\s+)?accounting\s+ratios\s+)?with\s+(?:the\s+)?(?:our\s+)?(?:listed\s+)?(?:industry\s+)?peers?\b|"
    r"comparison\s+of\s+(?:key\s+|our\s+)?accounting\s+ratios|peer\s+group\s+comparison|"
    r"comparison\s+with\s+(?:listed\s+)?(?:industry\s+)?peer\s+group|(?:listed\s+)?industry\s+peers|peer\s+comparison", re.I)
PE_HEADER_RX = re.compile(r"p\s*/\s*e(?![a-z])|(?<![a-z])p\.?\s?e\.?\s*(?:ratio|\(x\)|\(times\)|multiple)|price\s*[/-]?\s*(?:to\s*)?earnings?|"
                          r"(?<![a-z/])pe(?![a-z/])", re.I)
PEER_COLS = [("face", r"face\s*value"), ("close", r"closing\s*(?:market\s*)?price|market\s*price|\bcmp\b|share\s*price"),
             ("revenue", r"revenue\s*from\s*operations|revenue(?!\s*cagr)"), ("income", r"total\s*income"),
             ("basic", r"basic"), ("diluted", r"diluted"), ("nav", r"\bnav\b|net\s*asset\s*value|book\s*value\s*per"),
             ("pe", PE_HEADER_RX.pattern), ("pb", r"p\s*/\s*b(?![a-z])|price\s*[/-]?\s*(?:to\s*)?book"),
             ("ev_ebitda", r"ev\s*/\s*ebitda"), ("ronw", r"ronw|return\s*on\s*(?:average\s*)?net\s*worth|\broe\b"),
             ("roce", r"\broce\b"), ("mcap", r"market\s*cap")]
SEBI_PEER_ORDER = ["face", "close", "revenue", "income", "basic", "diluted", "nav", "pe", "pb", "ev_ebitda", "ronw", "roce", "mcap"]
IND_PE_RX = re.compile(r"industry\s+(?:peer\s+group\s+)?p\s*/\s*e(?:\s+ratio)?|peer\s+group\s+p\s*/\s*e", re.I)


def _peer_lines(chunk: str) -> list[str]:
    raw = [" ".join(x.split()) for x in chunk.splitlines() if x.strip()]
    lines: list[str] = []
    for ln in raw:  # numbers that wrapped onto their own line belong to the row above
        if lines and re.fullmatch(r"(?:[\d,().\-–]+%?\s*)+", ln) and not re.search(r"[A-Za-z]", ln):
            lines[-1] += " " + ln
        else:
            lines.append(ln)
    return lines


def _pe_by_ratio(rows: list[tuple[str, list]]) -> tuple[int, int] | None:
    """(row length, column) of the value that equals price / EPS, using the SAME three columns in every peer row
    (two or more rows; a single row needs a 1% match). Finds the P/E column when the header cannot be mapped."""
    by_len: dict[int, list[list]] = {}
    for _name, vals in rows:
        by_len.setdefault(len(vals), []).append(vals)
    best = None
    for n, group in by_len.items():
        tol = 0.015 if len(group) >= 2 else 0.01
        common: set[tuple[int, int, int]] | None = None
        for vals in group:
            trip = set()
            for k, v in enumerate(vals):
                if v is None or not 1 <= v <= 400:
                    continue
                for i, c in enumerate(vals):
                    if i == k or c is None or c < 2 * v:  # a share price is well above its P/E for most listed peers
                        continue
                    for j, e in enumerate(vals):
                        if j in (i, k) or e is None or e <= 0.05:
                            continue
                        if abs(c / e - v) / v < tol:
                            trip.add((k, i, j))
            common = trip if common is None else common & trip
        if common:
            # price / P/E = EPS too, so each match comes as a pair (P/E, EPS); EPS comes before P/E in every RHP peer
            # table (SEBI ICDR format), so the later column of each pair is the P/E
            ks = {max(k, j) for k, _i, j in common}
            if len(ks) == 1 and (best is None or len(group) > best[2]):
                best = (n, ks.pop(), len(group))
    return (best[0], best[1]) if best else None


def industry_pe_summary(text: str) -> list[Peer] | None:
    """'Industry Peer Group P/E ratio: Highest 45.6, Lowest 20.1, Average 30.2' (a standard Basis for Offer Price item)."""
    for m in IND_PE_RX.finditer(text):
        win = text[m.end(): m.end() + 900]
        got = {}
        for key, rx in (("highest", r"highest"), ("lowest", r"lowest"), ("average", r"(?:industry\s+)?average|mean")):
            mm = re.search(r"(?:" + rx + r")[^\d\n]{0,60}?(\d{1,4}(?:\.\d+)?)", win, re.I)
            if mm:
                v = float(mm.group(1))
                if 0.5 <= v <= 500:
                    got[key] = v
        if "average" in got or ("highest" in got and "lowest" in got):
            return [Peer(name=f"Industry P/E ({k})", pe=v) for k, v in got.items()]
    return None


def _peers_in_window(lines: list[str], company: str) -> tuple[list[Peer] | None, str, str]:
    header_txt, start, pe_line = "", None, ""
    for i, ln in enumerate(lines[:40]):
        header_txt += " " + ln.lower()
        if PE_HEADER_RX.search(ln) and not re.search(r"\d{3,}", ln):
            start, pe_line = i + 1, ln.lower()
            while start < len(lines) and start <= i + 4 and not re.search(r"\d", lines[start]):
                header_txt += " " + lines[start].lower()  # header cells continuing on the next lines
                start += 1
            break
    own = re.sub(r"\b(limited|ltd|private|pvt)\b\.?", "", company.lower()).strip()
    rows = []
    for ln in lines[(start or 0): (start or 0) + 45]:
        if re.search(r"^(notes?|source|\*|#)\b", ln, re.I):
            break
        toks = ln.split(" ")
        nums: list[str] = []
        while toks and (token_value(toks[-1].rstrip("%"))[0]):
            nums.insert(0, toks.pop())
        name = " ".join(toks).strip(" *#:|")
        low = name.lower()
        if not name or len(nums) < 3 or "our company" in low or (own and own[:12] in low) or not re.search(r"[a-z]{3}", low):
            continue
        rows.append((name, [token_value(x.rstrip("%"))[1] for x in nums]))
    if not rows:
        return None, ("ROW_NOT_FOUND" if start else "HEADER_NOT_FOUND"), \
            "no peer rows under the header" if start else "no P/E column in the peer table header"

    choice = None
    if start:
        present = {k for k, rx in PEER_COLS if re.search(rx, header_txt)}
        if {"basic", "diluted"} & present:
            present.discard("eps")
        by_pos = [k for _, k in sorted((re.search(rx, header_txt).start(), k) for k, rx in PEER_COLS if k in present)]
        canon = [k for k in SEBI_PEER_ORDER if k in present]
        single_line = all(re.search(rx, pe_line) for k, rx in PEER_COLS if k in present)
        orders = (by_pos, canon) if single_line else (canon, by_pos)
        for order in orders:  # strongest test: P/E = price / EPS
            if {"pe", "close", "basic"} <= set(order):
                pe_i, c_i, b_i, n = order.index("pe"), order.index("close"), order.index("basic"), len(order)
                ok = [r for r in rows if len(r[1]) == n and r[1][pe_i] and r[1][c_i] and r[1][b_i] and r[1][b_i] > 0]
                if ok and all(abs(r[1][c_i] / r[1][b_i] / r[1][pe_i] - 1) < 0.15 for r in ok):
                    choice = (pe_i, n, "checked against price / EPS")
                    break
    if choice is None and start:
        def plausible(j: int, n: int) -> bool:
            vals = [r[1][j] for r in rows if len(r[1]) == n and r[1][j] is not None]
            return bool(vals) and all(1 <= v <= 500 for v in vals)
        for order, how in ((orders[0], "header order" if single_line else "SEBI column order"),
                           (orders[1], "SEBI column order" if single_line else "header order")):
            if "pe" in order and plausible(order.index("pe"), len(order)):
                choice = (order.index("pe"), len(order), how)
                break
    if choice is None:  # header columns could not be mapped (extra or unknown columns): find P/E as price / EPS
        hit = _pe_by_ratio(rows)
        if hit:
            choice = (hit[1], hit[0], "the column equal to price / EPS")
    if choice is None:
        return None, "HEADER_NOT_FOUND", "P/E column could not be matched to the rows" if start else "no P/E column in the header"
    pe_i, n, how = choice
    peers = [Peer(name=name, pe=vals[pe_i]) for name, vals in rows if len(vals) == n and vals[pe_i] and 0 < vals[pe_i] <= 500]
    if not peers:
        return None, "ROW_NOT_FOUND", "peer rows have a different number of columns than the header"
    return peers, "OK", f"{len(peers)} peers, P/E column by {how}"


@dataclass
class _Row:
    name: str
    values: list[float | None]
    table: int  # tables are counted, because some RHPs print a standalone and a consolidated one


# A line of the column headings, which can sit between a page break and the next peer's name
_HEADER_LINE_RX = re.compile(r"₹|%|\bvalue\b|\bprice\b|revenue|operations?\b|\beps\b|\bnav\b|p\s*/\s*[eb]\b|ratio|ronw|return\s+on|fiscal|million|"
                             r"crore|lakh|\bbasic\b|dilut|name\s+of|\bper\b|\bas\s+(?:at|on)\b|\b(?:march|september|november|december|october|june)\b|"
                             r"net\s+asset|net\s+worth|earnings|\btotal\b|market|capitali|^\W*(?:the|company|share|equity|consolidated\s*/?|standalone)\W*$",
                             re.I)
_GROUP_LINE_RX = re.compile(r"^\W*(?:listed\s+)?(?:industry\s+)?peers?(?:\s+(?:group|companies))?\W*$", re.I)
_TABLE_END_RX = re.compile(r"^\W*(?:notes?\b|source\b|average\s+of)|^[*#^@$%&]+\s*\S+(?:\s+\S+){5,}", re.I)
_SUMMARY_RX = re.compile(r"(?:industry|peer\s+group)[^\n]{0,30}p\s*/\s*e", re.I)
PEER_TABLE_CHARS = 9000
SUMMARY_CHARS = 700
MIN_VALUES = 4  # a peer row has at least face value, EPS, NAV and RoNW or P/E


def stated_pe_summary(text: str) -> dict[str, float]:
    """The highest, lowest and average peer P/E that every RHP states just before the peer table."""
    for match in _SUMMARY_RX.finditer(text):
        window = text[match.end(): match.end() + SUMMARY_CHARS]
        found = {key: re.search(rf"^\W*(?:industry\s+)?{key}\b[^\d\n]{{0,60}}(\d{{1,5}}(?:\.\d+)?)", window, re.I | re.M)
                 for key in ("highest", "lowest", "average")}
        if found["highest"] and found["lowest"]:
            return {key: float(m.group(1)) for key, m in found.items() if m}
    return {}


def _split_values(line: str) -> tuple[str, list[float | None]]:
    """(leading words, trailing value cells) of one line."""
    words = line.split()
    values: list[float | None] = []
    while words:
        if values == [] and re.fullmatch(r"[*#^@$†]+", words[-1]):  # a footnote mark after the last cell
            words.pop()
            continue
        is_value, value = token_value(words[-1].rstrip("%"))
        if not is_value:
            break
        values.insert(0, value)
        words.pop()
    return " ".join(words), values


def _table_rows(chunk: str) -> list[_Row]:
    """Rows of a peer table whose names, and sometimes values, wrap over several lines.

    Column headings are skipped at the start of a table and after a page break, where they are printed again. Elsewhere a
    line such as "Value" belongs to a name ("Aptus Value Housing Finance")."""
    rows: list[_Row] = []
    name: list[str] = []
    open_row: _Row | None = None
    table, in_heading = 0, True
    for page in chunk.split("\f"):
        in_heading = True
        if open_row is not None:
            open_row, name = None, []
        for raw in page.splitlines():
            line = " ".join(raw.split())
            if not line:
                continue
            if _TABLE_END_RX.search(line) and any(len(row.values) >= MIN_VALUES for row in rows):
                return _complete(rows)
            new_table = re.fullmatch(r"\W*(?:standalone|consolidated)\W*", line, re.I) and (open_row is not None or not name)
            if new_table or _GROUP_LINE_RX.match(line) or re.match(r"name\s+of\b", line, re.I):
                table += bool(new_table)
                name, open_row, in_heading = [], None, not _GROUP_LINE_RX.match(line)
                continue
            words, values = _split_values(line)
            if in_heading and words and len(values) < MIN_VALUES and _HEADER_LINE_RX.search(words):
                name, open_row = [], None
                continue
            if words:
                if open_row is not None:
                    in_heading = in_heading and len(open_row.values) < MIN_VALUES
                    open_row, name = None, []
                name.append(words)
            if values:
                if open_row is None:
                    open_row = _Row(" ".join(name), [], table)
                    rows.append(open_row)
                open_row.values += values
    return _complete(rows)


def _complete(rows: list[_Row]) -> list[_Row]:
    return [row for row in rows if len(row.values) >= MIN_VALUES and re.search(r"[A-Za-z]{3}", row.name)]


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+(?:consolidated|standalone)\W*$", "", name, flags=re.I)
    name = re.sub(r"(?:[*#^@$]+|\(\d\))+", " ", name)
    return " ".join(name.split()).strip(" -:|,")


def _is_own_company(name: str, company: str) -> bool:
    if re.match(r"our\s+company", name, re.I):
        return True
    def core(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(?:limited|ltd|private|pvt|the)\b", "", value.lower()))
    own = core(company)
    return bool(own) and core(name).startswith(own)


def _peers_matching_summary(rows: list[_Row], stated: dict[str, float], company: str) -> tuple[list[Peer], str] | None:
    """The P/E column is the one that holds both the stated highest and the stated lowest value."""
    rows = [row for row in rows if not _is_own_company(row.name, company)]
    # both tables together only when neither fits alone
    for table in [*sorted({row.table for row in rows}, reverse=True), None]:
        chosen = [row for row in rows if table is None or row.table == table]
        for width in sorted({len(row.values) for row in chosen}, key=lambda n: -sum(len(r.values) == n for r in chosen)):
            same = [row for row in chosen if len(row.values) == width]
            for column in range(width):
                pes = [(row.name, row.values[column]) for row in same if row.values[column] is not None]
                numbers = [value for _, value in pes if value is not None and value > 0]
                if not {stated["highest"], stated["lowest"]} <= set(numbers):
                    continue
                peers = [Peer(_clean_name(name), value) for name, value in pes if value is not None and value > 0]
                in_range = [value for value in numbers if stated["lowest"] <= value <= stated["highest"]]
                if len(in_range) * 2 <= len(numbers):
                    continue
                detail = f"{len(peers)} peers, match the stated highest and lowest"
                if len(in_range) < len(numbers):
                    detail += f"; {len(numbers) - len(in_range)} outside the range the RHP states"
                average = stated.get("average")
                if average is not None and abs(sum(in_range) / len(in_range) - average) <= 0.011:
                    detail += "; average matches too"
                return peers, detail
    return None


def extract_peers(text: str, company: str, diag: Diagnostics) -> list[Peer] | None:
    """Peer P/E table, checked against the highest, lowest and average P/E stated in the same chapter.

    Falls back to reading the column headings, then to the stated summary alone."""
    headings = list(PEER_SECTION_RX.finditer(text))
    stated = stated_pe_summary(text)
    if stated:
        for match in headings:
            found = _peers_matching_summary(_table_rows(text[match.end(): match.end() + PEER_TABLE_CHARS]), stated, company)
            if found:
                diag.ok("peers", found[1])
                return found[0]
    best_fail = ("SECTION_NOT_FOUND", "no 'comparison with listed industry peers' table")
    rank = {"SECTION_NOT_FOUND": 0, "HEADER_NOT_FOUND": 1, "ROW_NOT_FOUND": 2}
    for match in headings[:MAX_PEER_HEADINGS]:
        peers, code, detail = _peers_in_window(_peer_lines(text[match.end(): match.end() + 7000]), company)
        if peers and not stated:
            diag.ok("peers", detail)
            return peers
        if peers:
            best_fail = ("SANITY_REJECTED", "the table read does not match the stated highest and lowest P/E")
        elif rank.get(code, 0) >= rank.get(best_fail[0], 3):
            best_fail = (code, detail)
    if stated or (summary := industry_pe_summary(text)):
        peers = [Peer(name=f"Industry P/E ({key})", pe=value) for key, value in stated.items()] if stated else summary
        diag.ok("peers", "from the 'Industry Peer Group P/E' summary (highest / lowest / average); no peer table read")
        return peers
    diag.bad("peers", *best_fail)
    return None
