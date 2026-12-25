"""Cover page amounts, EPS / P/E and market capitalisation."""

from __future__ import annotations

import pytest

from rhp_reader.models import Offer
from rhp_reader.offer import parse_eps_pe, parse_market_cap, parse_offer

BACKTICK_COVER = """INITIAL PUBLIC OFFER OF UP TO [●] EQUITY SHARES OF FACE VALUE OF ` 10 EACH ("EQUITY SHARES") OF EXAMPLE PHARMA
LIMITED ("COMPANY") FOR CASH AT A PRICE OF ` [●] PER EQUITY SHARE (INCLUDING A SHARE PREMIUM OF ` [●] PER EQUITY SHARE)
AGGREGATING UP TO ` [●] MILLION ("OFFER") COMPRISING A FRESH ISSUE OF UP TO [●] EQUITY SHARES OF FACE VALUE OF ` 10 EACH
AGGREGATING UP TO ` 2,500.00 MILLION BY OUR COMPANY ("FRESH ISSUE") AND AN OFFER FOR SALE OF UP TO 7,500,000 EQUITY SHARES OF
FACE VALUE OF Rs. 10 EACH AGGREGATING UP TO ` [●] MILLION ("OFFERED SHARES") BY THE SELLING SHAREHOLDERS."""


@pytest.mark.parametrize("text, cap, expect", [
    # rupee sign printed as a backtick; OFS amount printed as [●] -> shares x upper band (7.5m x 200 = 150 cr)
    (BACKTICK_COVER, 200.0, {"fresh_cr": 250.0, "ofs_cr": 150.0, "total_cr": 400.0}),
    # "Rs." with a period (the old pattern stopped at the period)
    ("comprising a Fresh Issue of up to 52,63,157 Equity Shares aggregating up to Rs. 200.00 crore and an Offer for Sale of up to "
     "26,31,578 Equity Shares aggregating up to Rs. 100.00 crore", 380.0, {"fresh_cr": 200.0, "ofs_cr": 100.0, "total_cr": 300.0}),
    # INR, uppercase, and an offer that is entirely an offer for sale
    ("THE OFFER IS ENTIRELY AN OFFER FOR SALE OF UP TO 8,64,18,887 EQUITY SHARES AGGREGATING UP TO INR 3,672.80 CRORE BY THE "
     "PROMOTER SELLING SHAREHOLDER", 425.0, {"fresh_cr": 0.0, "ofs_cr": 3672.8, "total_cr": 3672.8}),
    # a long clause (over 160 characters between "fresh issue of" and the amount) and lakh units, no currency word
    ("The Offer comprises a fresh issue of up to 1,10,00,000 equity shares of face value of 5 each of our Company for cash at a price "
     "of [●] per Equity Share (including a share premium of [●] per Equity Share) to be decided by our Company in consultation with "
     "the BRLMs aggregating up to 12,000.00 lakhs. The Offer does not include an offer for sale.", 100.0,
     {"fresh_cr": 120.0, "ofs_cr": 0.0, "total_cr": 120.0}),
    # both amounts printed as [●]: worked out from the share counts
    ("A FRESH ISSUE OF 1,00,00,000 EQUITY SHARES AGGREGATING UP TO ₹[●] MILLION AND AN OFFER FOR SALE OF 50,00,000 EQUITY SHARES "
     "AGGREGATING UP TO ₹[●] MILLION", 250.0, {"fresh_cr": 250.0, "ofs_cr": 125.0, "total_cr": 375.0}),
])
def test_cover_page_variants(text, cap, expect):
    notes: list[str] = []
    offer = parse_offer(text, cap, notes)
    assert {"fresh_cr": offer.fresh_cr, "ofs_cr": offer.ofs_cr, "total_cr": offer.total_cr} == expect
    assert notes


def test_cover_page_amounts_without_a_price_stay_unknown():
    out = parse_offer("A FRESH ISSUE OF 1,00,00,000 EQUITY SHARES AGGREGATING UP TO ₹[●] MILLION", None)
    assert out.fresh_cr is None and out.total_cr is None  # no guessing without the price band
    assert out.fresh_shares == 10_000_000


def test_offer_eps_and_market_cap_from_the_sample(rhp_text):
    assert parse_offer(rhp_text) == Offer(250.0, 150.0, 400.0, fresh_shares=12_500_000, ofs_shares=7_500_000)
    assert parse_eps_pe(rhp_text, 200.0) == {"eps_basic": 11.2, "eps_year": "FY26", "pe_at_upper_band": 17.86, "pe_stated": 17.86}
    assert parse_market_cap(rhp_text) == 900.0


def test_loss_making_company_has_no_pe():
    text = "BASIS FOR OFFER PRICE\nFiscal 2026 (3.10) (3.10) 3\nFiscal 2025 (4.20) (4.20) 2\n"
    result = parse_eps_pe(text, 200.0)
    assert result["eps_basic"] == -3.1 and result["pe_at_upper_band"] is None


@pytest.mark.parametrize("table, eps, year", [
    ("Financial Period/Year ended Basic EPS (in ₹) Diluted EPS (in ₹) Weight\nMarch 31, 2026 9.28 6.75 3\nMarch 31, 2025 7.60 5.44 2\n"
     "Weighted Average# 8.10 5.84 N.A.\nFor the six month period ended September 30, 2026* 5.32 5.32 -", 9.28, "FY26"),
    ("Financial Year/Period Basic & Diluted EPS* (in\n₹) Weight\nFinancial Year ended March 31, 2026 1.53 3\n"
     "Financial Year ended March 31, 2025 1.58 2\nWeighted Average 1.53", 1.53, "FY26"),
    ("Fiscal/Period Ended Basic & Diluted EPS (in ₹) Weight\n2026 4.14 3\n2025 4.23 2\nWeighted Average 4.08", 4.14, "FY26"),
    ("Fiscal Basic EPS (in ₹) Diluted EPS (in ₹) Weight\nMarch 31, 2026 (0.04) (0.04) 3\nWeighted Average (0.04) (0.04) -", -0.04, "FY26"),
])
def test_eps_table_layouts(table, eps, year):
    contents_page = "TABLE OF CONTENTS\nBASIS FOR OFFER PRICE 146\nSTATEMENT OF TAX BENEFITS 160\n" + "filler\n" * 400
    result = parse_eps_pe(contents_page + "Basic and Diluted Earnings Per Equity Share (“EPS”):\n" + table, None)
    assert (result["eps_basic"], result["eps_year"]) == (eps, year)


def test_issue_that_is_only_a_fresh_issue():
    cover = "FOR CASH AT A PRICE OF ₹ [●] PER EQUITY SHARE AGGREGATING UP TO ₹ 4,000.00 MILLION (“FRESH ISSUE” OR THE “ISSUE”). OUR COMPANY " \
            "HAS UNDERTAKEN A PRIVATE PLACEMENT AGGREGATING UP TO ₹ 990.00 MILLION (THE “PRE-IPO PLACEMENT”)."
    assert parse_offer(cover) == Offer(400.0, 0.0, 400.0)


def test_one_sellers_part_is_not_taken_for_the_whole_offer_for_sale():
    cover = "A FRESH ISSUE AGGREGATING UP TO ₹ 100.00 MILLION AND AN OFFER FOR SALE OF UP TO 6,000,000 EQUITY SHARES AGGREGATING UP TO ₹[●] MILLION " \
            "COMPRISING AN OFFER FOR SALE OF UP TO 1,000,000 EQUITY SHARES AGGREGATING UP TO ₹ 50.00 MILLION BY A PROMOTER"
    offer = parse_offer(cover)
    assert offer.ofs_shares == 6_000_000 and offer.ofs_cr is None
