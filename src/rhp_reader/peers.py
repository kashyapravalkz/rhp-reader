"""The listed-peer P/E table from "Basis for Offer Price"."""

from __future__ import annotations

import re

from .diagnostics import Diagnostics
from .models import Peer
from .numbers import token_value

PEER_SECTION_RX = re.compile(r"comparison\s+(?:of\s+(?:key\s+)?accounting\s+ratios\s+)?with\s+(?:the\s+)?(?:listed\s+)?(?:industry\s+)?peers|"
                             r"peer\s+group\s+comparison|comparison\s+with\s+(?:listed\s+)?(?:industry\s+)?peer\s+group|"
                             r"(?:listed\s+)?industry\s+peers|peer\s+comparison", re.I)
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


def extract_peers(text: str, company: str, diag: Diagnostics) -> list[Peer] | None:
    """Peer P/E table. Tries every 'comparison with listed industry peers' mention (the first is often a sentence in
    the risk factors or the table of contents), then the 'Industry Peer Group P/E' summary."""
    best_fail = ("SECTION_NOT_FOUND", "no 'comparison with listed industry peers' table")
    rank = {"SECTION_NOT_FOUND": 0, "HEADER_NOT_FOUND": 1, "ROW_NOT_FOUND": 2}
    for i, m in enumerate(PEER_SECTION_RX.finditer(text)):
        if i >= 25:
            break
        val, code, detail = _peers_in_window(_peer_lines(text[m.end(): m.end() + 7000]), company)
        if val:
            diag.ok("peers", detail)
            return val
        if rank.get(code, 0) >= rank.get(best_fail[0], 0):
            best_fail = (code, detail)
    summary = industry_pe_summary(text)
    if summary:
        diag.ok("peers", "from the 'Industry Peer Group P/E' summary (highest / lowest / average); no peer table read")
        return summary
    diag.bad("peers", *best_fail)
    return None
