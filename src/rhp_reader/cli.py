"""Command line: rhp-reader FILE [--company NAME] [--upper-band RUPEES] [--json]"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .document import tesseract_ocr
from .models import AnchorBook, RhpResult
from .reader import read_anchor_allocation, read_rhp


def _show(value: float | None, prefix: str = "", suffix: str = "") -> str:
    return "not read" if value is None else f"{prefix}{value:,.2f}{suffix}"


def _part(amount: float | None, shares: int | None) -> str:
    return f"{shares:,} shares, amount not fixed" if amount is None and shares else _show(amount)


def format_rhp(result: RhpResult) -> str:
    offer = result.offer
    lines = [result.reason, "",
             f"Offer size      {_show(offer.total_cr, 'Rs ', ' cr')}  (fresh {_part(offer.fresh_cr, offer.fresh_shares)}, "
             f"offer for sale {_part(offer.ofs_cr, offer.ofs_shares)})",
             f"Basic EPS       {_show(result.eps_basic, 'Rs ')}" + (f"  ({result.eps_year})" if result.eps_year else ""),
             f"P/E, upper band {_show(result.pe_at_upper_band)}",
             "Market cap      " + ("not stated until the price is fixed" if result.fields.get("market_cap") == "NOT_STATED"
                                   else _show(result.market_cap_cr, "Rs ", " cr"))]
    if result.financials:
        lines += ["", f"Restated financials, Rs crore ({result.financials_basis})", f"  {'Year':<10}{'Revenue':>12}{'EBITDA':>12}{'PAT':>12}"]
        lines += [f"  {y.label:<10}{y.revenue_cr:>12,.2f}{'-' if y.ebitda_cr is None else format(y.ebitda_cr, ',.2f'):>12}{y.pat_cr:>12,.2f}"
                  for y in result.financials]
    if result.peers:
        lines += ["", f"Peer P/E (median {result.peer_median_pe})"] + [f"  {p.name:<44}{p.pe:>8.2f}" for p in result.peers]
    failed = [c for c in result.checks if not c["ok"]]
    if failed:
        lines += ["", "Checks that failed"] + [f"  {c['check']}: {c['detail']}" for c in failed]
    return "\n".join(lines)


def format_anchors(book: AnchorBook) -> str:
    rows = [f"  {e.name:<56}{e.shares:>14,}{e.amount_cr:>10.2f}" for e in book.entries]
    return "\n".join([f"{len(book.entries)} anchors, Rs {book.total_cr:,.2f} cr at Rs {book.price:,.2f} a share", *rows])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rhp-reader", description="Turn an Indian IPO prospectus (RHP) into structured data.")
    parser.add_argument("file", help="RHP as a PDF, or the zip it was downloaded in")
    parser.add_argument("--company", default="", help="issuer's name, so its own row is left out of the peer table")
    parser.add_argument("--upper-band", type=float, help="upper end of the price band, in rupees")
    parser.add_argument("--anchor", action="store_true", help="the file is an anchor investor allocation notice")
    parser.add_argument("--ocr", action="store_true", help="read scanned PDFs (needs rhp-reader[ocr] and Tesseract)")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--version", action="version", version=f"rhp-reader {__version__}")
    args = parser.parse_args(argv)
    if args.upper_band is not None and args.upper_band <= 0:
        parser.error("--upper-band must be more than 0")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to an encoding without the rupee sign
    try:
        if args.anchor:
            book = read_anchor_allocation(args.file, args.upper_band)
            if book is None:
                print("No reliable anchor rows found.", file=sys.stderr)
                return 1
            print(json.dumps(book.to_dict(), ensure_ascii=False, indent=2) if args.json else format_anchors(book))
            return 0
        result = read_rhp(args.file, args.company, args.upper_band, tesseract_ocr if args.ocr else None)
    except OSError as exc:
        print(f"Cannot open {args.file}: {exc.strerror or exc}", file=sys.stderr)
        return 2
    except ImportError as exc:
        print(f"OCR needs extra packages (pip install \"rhp-reader[ocr]\"): {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2) if args.json else format_rhp(result))
    return 0 if result.fields.get("document") == "OK" else 1
