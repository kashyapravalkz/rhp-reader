"""Peer P/E table: header variants, wrapped rows and the price / EPS check."""

from __future__ import annotations

import pytest

from rhp_reader.diagnostics import Diagnostics
from rhp_reader.peers import _pe_by_ratio, extract_peers

RISK_FIRST = """RISK FACTORS
Our EBITDA margin is lower than that of our listed industry peers, and we compete with them for raw materials.
TABLE OF CONTENTS
Comparison with listed industry peers ......................... 112
"""


def _table(pe_header: str, extra_header: str = "EV/EBITDA (x)") -> str:
    return f"""BASIS FOR OFFER PRICE
Comparison of accounting ratios with listed industry peers
Name of the
company
Face value
(₹ per share)
Closing price on
December 10, 2026 (₹)
Revenue from
operations (₹ million)
EPS (₹)
Basic
Diluted
NAV (₹ per share)
{pe_header}
{extra_header}
RoNW (%)
Example Pharma Limited 10 NA 4,050.2 11.20 11.20 61.40 NA NA 18.20
Alpha Drugs Limited 2 1,328.20 18,450.1 42.30 42.10 280.50 31.40 19.2 15.10
Beta Labs Limited 10 634.90 9,870.0 25.60 25.60 190.20 24.80 14.1 13.40
Notes: closing prices from NSE.
"""


@pytest.mark.parametrize("pe_header", ["P/E (x)", "P/E Ratio", "P / E", "PE", "Price Earnings Ratio", "Price to Earnings (x)",
                                       "P/E (times)", "Price/Earnings Ratio"])
def test_peer_pe_header_variants(pe_header):
    d = Diagnostics()
    v = extract_peers(RISK_FIRST + _table(pe_header), "Example Pharma Limited", d)
    assert v is not None, d.problems
    assert [(p.name, p.pe) for p in v] == [("Alpha Drugs Limited", 31.4), ("Beta Labs Limited", 24.8)]
    assert d.problems[-1]["code"] == "OK"


def test_unknown_extra_column_found_by_price_over_eps():
    d = Diagnostics()
    v = extract_peers(_table("P/E (x)", "Revenue CAGR FY24-26 (%)"), "Example Pharma Limited", d)
    assert [p.pe for p in v] == [31.4, 24.8] and "price / EPS" in d.problems[-1]["detail"]


def test_first_mention_in_risk_factors_is_skipped():
    """The first 'listed industry peers' mention is often a sentence in the risk factors."""
    d = Diagnostics()
    assert extract_peers(RISK_FIRST + _table("P/E (x)"), "Example Pharma Limited", d) is not None


def test_industry_pe_summary_is_used_when_no_table_is_readable():
    text = RISK_FIRST + """BASIS FOR OFFER PRICE
(c) Industry Peer Group P/E ratio
Particulars P/E Ratio Name of the company
Highest 45.60 Alpha Drugs Limited
Lowest 20.10 Gamma Pharma Limited
Industry Average 30.20
"""
    d = Diagnostics()
    v = extract_peers(text, "Example Pharma Limited", d)
    assert sorted(p.pe for p in v) == [20.1, 30.2, 45.6]
    assert "Industry Peer Group P/E" in d.problems[-1]["detail"]


def test_missing_table_still_reports_a_reason():
    d = Diagnostics()
    assert extract_peers("BASIS FOR OFFER PRICE\nThere are no listed companies in India comparable to our Company.", "X Ltd", d) is None
    assert d.problems[-1]["code"] == "SECTION_NOT_FOUND"
    d = Diagnostics()
    assert extract_peers(RISK_FIRST, "X Ltd", d) is None
    assert d.problems[-1]["code"] in ("HEADER_NOT_FOUND", "ROW_NOT_FOUND")


def test_a_lone_ratio_is_not_mistaken_for_pe():
    """price / EPS = P/E also means price / P/E = EPS; the later column of the pair is the P/E (SEBI order)."""
    rows = [("Alpha Drugs Limited", [2, 1328.20, 18450.1, 42.30, 42.10, 280.50, 31.40, 19.2, 15.10]),
            ("Beta Labs Limited", [10, 634.90, 9870.0, 25.60, 25.60, 190.20, 24.80, 14.1, 13.40])]
    assert _pe_by_ratio(rows) == (9, 6)
    assert _pe_by_ratio([("Solo Ltd", [10, 500.0, 25.0, 20.0])]) == (4, 3)
    assert _pe_by_ratio([("Odd Ltd", [10, 51.0, 7.0, 3.3])]) is None  # nothing divides cleanly


def test_peer_table_single_line_header_checked_against_price_over_eps():
    t = """Comparison with listed industry peers
Name of the company Face value Closing price Total income Basic EPS Diluted EPS NAV P/E RoNW (%)
Our Company 10 NA 412.0 11.2 11.2 61.4 [●] 18.2
Alpha Forgings Limited 2 1,328.2 1,845.0 42.3 42.1 280.5 31.4 15.1
Beta Gears Limited 10 634.9 987.0 25.6 25.6 190.2 24.8 13.4
"""
    d = Diagnostics()
    v = extract_peers(t, "Example Pharma Limited", d)
    assert [(p.name, p.pe) for p in v] == [("Alpha Forgings Limited", 31.4), ("Beta Gears Limited", 24.8)]
    assert "price / EPS" in d.problems[-1]["detail"]


def test_peer_numbers_wrapped_onto_next_line():
    t = """Comparison with listed industry peers
Name Face value Total income Basic Diluted NAV P/E RoNW
Alpha Forgings Limited
2 1,845.0 42.3 42.1 280.5 31.4 15.1
"""
    v = extract_peers(t, "X Limited", Diagnostics())
    assert v[0].pe == 31.4


def test_peer_header_without_pe_is_reported():
    d = Diagnostics()
    assert extract_peers("Comparison with listed industry peers\nName Face value EPS NAV\nA Ltd 1 2 3\n", "X", d) is None
    assert d.fields["peers"] == "HEADER_NOT_FOUND"


REAL_LAYOUT = """Industry Peer Group P/E ratio
Particulars Industry Peer P/E
Highest 229.89
Lowest 30.35
Average 119.99
Comparison with Listed Industry Peers
Name of the
company
Revenues from
operations
(₹ in million)
Face
value
Closing
price per
equity
share (₹)
P/E
ratio(2)
EPS
(Basic)(5)(₹)
RoNW
(%)(3)
Our Company 2,545.88 2.00 NA NA 0.61 19.47
Listed Peers
Alpha Patterns (India)
Limited
9,247.70 2.00 4,806.40 99.16 48.47 16.70
Beta Value
Housing
Limited
2,261.29 10.00 877.20 NA (3.90) (3.00)
Gamma Technologies
Limited
8,762.00 10.00 7,027.80 229.89 30.57 12.10
\fName of the
company
Revenues from
operations
(₹ in million)
RoNW
(%)(3)
Delta Dock
Shipbuilders Limited**
130,063.10
 
5.00 1,943.30 30.35 64.04
 
NA
Epsilon Electronics Limited 276,101.10 1.00 409.00 120.56 8.29 25.52 *
Note: All the financial information above is on a consolidated basis and comes from the results of the peer companies.
Zeta Limited 1.00 2.00 3.00 229.89 5.00 6.00
"""


def test_names_and_values_that_wrap_and_a_table_that_crosses_a_page():
    d = Diagnostics()
    peers = extract_peers(REAL_LAYOUT, "Example Limited", d)
    assert [(p.name, p.pe) for p in peers] == [("Alpha Patterns (India) Limited", 99.16), ("Gamma Technologies Limited", 229.89),
                                               ("Delta Dock Shipbuilders Limited", 30.35), ("Epsilon Electronics Limited", 120.56)]
    assert "average matches too" in d.problems[-1]["detail"]


def test_table_that_contradicts_the_stated_range_is_not_used():
    d = Diagnostics()
    peers = extract_peers(REAL_LAYOUT.replace("Lowest 30.35", "Lowest 12.00"), "Example Limited", d)
    assert [p.name for p in peers] == ["Industry P/E (highest)", "Industry P/E (lowest)", "Industry P/E (average)"]
