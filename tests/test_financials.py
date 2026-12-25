"""Restated tables: units, headers, stub periods, losses and nil cells."""

from __future__ import annotations

import pytest

from rhp_reader.diagnostics import Diagnostics
from rhp_reader.financials import build_financials, column_labels, extract_financials, resolve_units, scrr_plausible
from rhp_reader.numbers import unit_factor

CONSOLIDATED_LAKH = """RESTATED STANDALONE SUMMARY STATEMENT OF PROFIT AND LOSS
(₹ in lakhs)
Particulars Six months ended September 30, 2026 FY 2025-26 FY 2024-25 FY 2023-24
Total Income 21,000.00 40,500.00 34,200.00 29,000.00
Profit/(loss) for the period 2,100.00 4,400.00 3,700.00 2,900.00

RESTATED CONSOLIDATED SUMMARY STATEMENT OF PROFIT AND LOSS
(Amount in ₹ lakh, unless otherwise stated)
Particulars Six months ended September 30, 2026 Fiscal 2026 Fiscal 2025 Fiscal 2024
Revenue from operations 20,500.00 40,050.20 34,201.00 29,000.00
EBITDA(1) 4,100.00 8,204.00 6,900.00 5,603.00
Restated profit / (loss) for the
period / year 2,240.00 4,483.00 3,712.00 2,961.00
Basic EPS (₹) 5.60 11.20 9.30 7.40
"""


def test_consolidated_preferred_lakhs_stub_wrapped_label_footnote():
    d = Diagnostics()
    fin = extract_financials(CONSOLIDATED_LAKH, d)
    assert fin["basis"] == "consolidated" and fin["unit"] == "lakh" and sorted(fin["years"]) == [24, 25, 26]
    assert fin["years"][26] == {"revenue": 40050.2, "pat": 4483.0, "ebitda": 8204.0, "eps": 11.2}  # stub column dropped
    f = resolve_units(fin, 11.2, 200, 400, 900, d)
    fu, table = build_financials(fin, f, d)
    assert f == 0.01 and [(y.label, y.revenue_cr, y.pat_cr) for y in fu][-1] == ("FY26", 400.502, 44.83)
    assert d.fields == {"financials": "OK"}


def test_standalone_only_and_total_income_header():
    only = CONSOLIDATED_LAKH.split("RESTATED CONSOLIDATED")[0]
    d = Diagnostics()
    fin = extract_financials(only, d)
    assert fin["basis"] == "standalone" and fin["years"][26]["revenue"] == 40500.0 and fin["years"][26]["pat"] == 4400.0
    assert any("Total income" in p["detail"] for p in d.problems)


@pytest.mark.parametrize("unit_line, factor", [("(₹ in lakhs)", 0.01), ("(₹ in million)", 0.1), ("(Rs. in Crores)", 1.0),
                                               ("(Amount in ₹ lakh, unless otherwise stated)", 0.01), ("(in ₹ crore)", 1.0),
                                               ("(₹ in lacs)", 0.01), ("All amounts in ₹ million", 0.1)])
def test_unit_statements(unit_line, factor):
    assert unit_factor(f"Particulars\n{unit_line}\nRevenue")[0] == factor


@pytest.mark.parametrize("header, years", [
    ("Particulars Fiscal 2026 Fiscal 2025 Fiscal 2024", [26, 25, 24]),
    ("Particulars FY 2025-26 FY 2024-25 FY 2023-24", [26, 25, 24]),
    ("Particulars FY26 FY25 FY24", [26, 25, 24]),
    ("Particulars March 31, 2026 March 31, 2025 March 31, 2024", [26, 25, 24]),
    ("Particulars 31.03.2026 31.03.2025", [26, 25]),
    ("Particulars Nine months ended December 31, 2025 Fiscal 2025 Fiscal 2024 Fiscal 2023", ["stub", 25, 24, 23]),
])
def test_column_headers(header, years):
    assert column_labels(header) == years


def test_loss_years_in_brackets_and_unbracketed_loss_rows():
    t = """RESTATED CONSOLIDATED FINANCIAL INFORMATION
(₹ in million)
Particulars March 31, 2026 March 31, 2025 March 31, 2024
Revenue from operations 1,250.5 980.0 640.2
Restated loss for the year (120.4) (210.0) (305.9)
"""
    for text in (t, t.replace("(120.4) (210.0) (305.9)", "120.4 210.0 305.9")):
        fin = extract_financials(text, Diagnostics())
        assert [fin["years"][k]["pat"] for k in (26, 25, 24)] == [-120.4, -210.0, -305.9]


def test_nil_cells_keep_columns_aligned():
    t = """RESTATED CONSOLIDATED FINANCIAL INFORMATION
(₹ in crore)
Particulars Fiscal 2026 Fiscal 2025 Fiscal 2024
Revenue from operations 405.0 342.0 290.0
EBITDA 82.0 - 56.0
Restated profit for the year 44.8 37.1 29.6
"""
    fin = extract_financials(t, Diagnostics())
    assert fin["years"][25]["ebitda"] is None and fin["years"][24]["ebitda"] == 56.0


def test_unit_inferred_from_eps_and_issue_size_when_not_stated():
    t = CONSOLIDATED_LAKH.split("RESTATED CONSOLIDATED")[1].replace("(Amount in ₹ lakh, unless otherwise stated)\n", "")
    d = Diagnostics()
    fin = extract_financials("RESTATED CONSOLIDATED" + t, d)
    assert fin["unit_factor"] is None
    assert resolve_units(fin, 11.2, 200, 400, None, d) == 0.01
    assert any(p["code"] == "UNIT_INFERRED" for p in d.problems)


def test_unit_unknown_when_nothing_settles_it():
    t = """RESTATED CONSOLIDATED FINANCIAL INFORMATION
Particulars Fiscal 2026 Fiscal 2025
Revenue from operations 4,050 3,420
Restated profit for the year 448 371
"""
    d = Diagnostics()
    fin = extract_financials(t, d)
    assert resolve_units(fin, None, 200, None, None, d) is None and d.fields["financials"] == "UNIT_UNKNOWN"


def test_stated_unit_that_does_not_fit_is_rejected_not_changed():
    d = Diagnostics()
    fin = extract_financials(CONSOLIDATED_LAKH.replace("(Amount in ₹ lakh, unless otherwise stated)", "(₹ in crore)"), d)
    assert resolve_units(fin, 11.2, 200, 400, 900, d) is None
    assert d.fields["financials"] == "SANITY_REJECTED"


def test_scrr_minimum_offer_rule():
    assert scrr_plausible(400, 800) and not scrr_plausible(400, 8000) and not scrr_plausible(400, 80_000)
    assert scrr_plausible(500, 3500) and scrr_plausible(3000, 30_000) and not scrr_plausible(900, 500)


def test_years_are_not_invented_when_the_header_has_none():
    text = "RESTATED CONSOLIDATED FINANCIAL INFORMATION\n(₹ in crore)\nParticulars\nRevenue from operations 405.0 342.0 290.0\n" \
           "Restated profit for the year 44.8 37.1 29.6\n"
    diag = Diagnostics()
    years, _ = build_financials(extract_financials(text, diag), 1.0, diag)
    assert [(y.label, y.revenue_cr) for y in years] == [("latest-2", 290.0), ("latest-1", 342.0), ("latest", 405.0)]


@pytest.mark.parametrize("revenue, profit", [("405.0 0.0 290.0", "44.8 37.1 29.6"), ("405.0 342.0 290.0", "44.8 371.0 29.6")])
def test_impossible_numbers_are_rejected(revenue, profit):
    text = f"RESTATED CONSOLIDATED FINANCIAL INFORMATION\n(₹ in crore)\nParticulars Fiscal 2026 Fiscal 2025 Fiscal 2024\n" \
           f"Revenue from operations {revenue}\nRestated profit for the year {profit}\n"
    diag = Diagnostics()
    years, table = build_financials(extract_financials(text, diag), 1.0, diag)
    assert years is None and len(table) == 3 and diag.fields["financials"] == "SANITY_REJECTED"


LENDER_PAGES = """SUMMARY OF RESTATED STATEMENT OF PROFIT AND LOSS
(all amounts are in ₹ millions)
Particulars For the six months
period ended
September 30,
2026
For the
Financial Year
ended March
31, 2026
For the year
ended
March 31, 2025
Revenue from operations
Interest income 900.00 1,700.00 1,300.00
Fees 100.00 300.00 200.00
Total revenue from operations 1,000.00 2,000.00 1,500.00
Share of net profit of associates 1.10 2.20 3.30
Restated profit for the period/year (VII + VIII = IX) 110.00 240.00 (150.00)
(a) Basic 1.10* 2.40 (1.50)
\fKEY PERFORMANCE INDICATORS OF A PEER
Revenue from operations (₹ million) 7,000.00 8,000.00 9,000.00
EBITDA (₹ million) 700.00 800.00 900.00
\fKEY PERFORMANCE INDICATORS
Revenue from operations(1) ₹ in
million
1,000.00 2,000.00 1,500.00
EBITDA(2) ₹ in
million
310.00 620.00 410.00
"""


def test_layouts_seen_in_real_prospectuses():
    """Wrapped headers, plural units, revenue split into lines, associates' profit, lettered EPS rows, EBITDA on another page."""
    d = Diagnostics()
    fin = extract_financials(LENDER_PAGES, d)
    assert fin["unit"] == "millions" and fin["labels_known"]
    assert fin["years"] == {26: {"revenue": 2000.0, "pat": 240.0, "eps": 2.4, "ebitda": 620.0},
                            25: {"revenue": 1500.0, "pat": -150.0, "eps": -1.5, "ebitda": 410.0}}


def test_row_that_does_not_line_up_with_the_header_is_left_out():
    text = LENDER_PAGES.replace("(a) Basic 1.10* 2.40 (1.50)", "(a) Basic 2.40 (1.50)")
    assert all(row.get("eps") is None for row in extract_financials(text, Diagnostics())["years"].values())
