"""Whole documents: PDFs, zips, scans, partial reads, anchors and the command line."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from rhp_reader import __version__, parse_text, read_anchor_allocation, read_rhp
from rhp_reader.cli import format_rhp, main

COMPANY = "Example Engineering Limited"


def zipped(**files: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name.replace("_", "."), data)
    return buffer.getvalue()


def test_full_read_from_pdf(pdf, rhp_text):
    result = read_rhp(pdf(rhp_text), COMPANY, 200)
    assert set(result.fields) == {"document", "offer", "peers", "eps", "financials", "market_cap"}
    assert set(result.fields.values()) == {"OK"} and result.reason == "Read."
    assert result.offer.total_cr == 400.0 and result.market_cap_cr == 900.0 and result.pe_at_upper_band == 17.86
    assert [(y.label, y.revenue_cr, y.pat_cr) for y in result.financials] == [
        ("FY24", 290.0, 29.61), ("FY25", 342.01, 37.12), ("FY26", 405.02, 44.83)]
    assert [p.name for p in result.peers] == ["Alpha Forgings Limited", "Beta Gears Limited"] and result.peer_median_pe == 28.1
    assert all(check["ok"] for check in result.checks) and len(result.checks) == 2


def test_path_and_zip_give_the_same_result(pdf, rhp_text, tmp_path):
    data = pdf(rhp_text)
    path = tmp_path / "rhp.pdf"
    path.write_bytes(data)
    expected = read_rhp(data, COMPANY, 200).offer
    assert read_rhp(path, COMPANY, 200).offer == expected
    assert read_rhp(zipped(cover_pdf=pdf("short"), rhp_pdf=data, notes_txt=b"x"), COMPANY, 200).offer == expected


def test_tables_deep_in_a_long_document_are_found(pdf, rhp_text):
    """Bookmarks were once used to skip pages; real RHPs often have none, or have wrong ones."""
    pages = ["cover"] * 5 + ["filler text " * 20] * 200 + [rhp_text] + ["filler text " * 20] * 50
    result = read_rhp(pdf("\f".join(pages), {0: "BASIS FOR OFFER PRICE"}), COMPANY, 200)
    assert result.document["pages_read"] == 256 and result.eps_basic == 11.2 and len(result.financials) == 3


@pytest.mark.parametrize("data, code", [
    (b"<!DOCTYPE html><html><body>Access denied</body></html>", "NOT_A_PDF"),
    (b"", "BAD_PDF"),
    (b"\x00\x01\x02 not a document", "BAD_PDF"),
    (b"%PDF-1.7 truncated", "BAD_PDF"),
    (zipped(readme_txt=b"no pdf here"), "BAD_PDF"),
])
def test_unreadable_files_say_why(data, code):
    result = read_rhp(data)
    assert result.fields == {"document": code} and result.reason.startswith("Not read. Document:")


def test_scanned_pdf_needs_ocr(pdf, rhp_text):
    scan = pdf("\f")
    assert read_rhp(scan).fields == {"document": "SCANNED_NO_TEXT"}
    result = read_rhp(scan, COMPANY, 200, ocr=lambda data, pages: rhp_text)
    assert result.document["ocr"] is True and result.eps_basic == 11.2
    assert read_rhp(scan, ocr=lambda data, pages: None).fields == {"document": "SCANNED_NO_TEXT"}


def test_one_missing_table_does_not_lose_the_others(rhp_text):
    without_profit = "\n".join(line for line in rhp_text.splitlines() if not line.startswith("Restated profit"))
    result = parse_text(without_profit, COMPANY, 200)
    assert result.fields["financials"] == "ROW_NOT_FOUND" and result.financials == []
    assert [row["revenue_cr"] for row in result.unverified_table] == [290.0, 342.01, 405.02]
    assert result.fields["peers"] == result.fields["eps"] == "OK" and result.reason.startswith("Partly read. Financials:")


def test_misread_market_cap_is_dropped_and_does_not_change_the_units(rhp_text):
    """A market cap read 10 times too large once turned Rs million into Rs crore for every year."""
    result = parse_text(rhp_text.replace("₹ 900.00 crore", "₹ 9,000.00 crore"), COMPANY, 200)
    assert result.market_cap_cr is None and result.fields["market_cap"] == "SANITY_REJECTED"
    assert result.financials[-1].revenue_cr == 405.02 and result.fields["financials"] == "OK"


def test_empty_text_reads_nothing_and_does_not_crash():
    result = parse_text("")
    assert "OK" not in result.fields.values() and result.offer.total_cr is None and result.peer_median_pe is None


def test_unpriced_rhp_gives_the_share_count_and_says_what_is_missing():
    result = parse_text("AN OFFER FOR SALE OF UP TO 86,418,887 EQUITY SHARES AGGREGATING UP TO ₹ [●] MILLION BY THE PROMOTER")
    assert result.offer.ofs_shares == 86_418_887 and result.offer.total_cr is None
    assert result.fields["offer"] == "NEEDS_UPPER_BAND" and result.fields["market_cap"] == "NOT_STATED"
    assert "Offer: needs the upper price band" in result.reason and "Market cap" not in result.reason
    assert "86,418,887 shares" in format_rhp(result)


def test_anchor_notice(pdf, anchor_text):
    book = read_anchor_allocation(pdf(anchor_text))
    assert book.price == 200 and len(book.entries) == 4 and book.total_cr == 60.0
    wrong_amount = anchor_text.replace("20,00,00,000", "99,00,00,000")
    assert len(read_anchor_allocation(pdf(wrong_amount)).entries) == 3
    assert read_anchor_allocation(pdf("nothing to see here")) is None


def test_command_line(pdf, rhp_text, anchor_text, tmp_path, capsys):
    rhp, anchor = tmp_path / "rhp.pdf", tmp_path / "anchor.pdf"
    rhp.write_bytes(pdf(rhp_text))
    anchor.write_bytes(pdf(anchor_text))
    options = ["--company", COMPANY, "--upper-band", "200"]
    assert main([str(rhp), *options, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["market_cap_cr"] == 900.0
    assert main([str(rhp), *options]) == 0
    assert "Rs 400.00 cr" in capsys.readouterr().out
    assert main([str(anchor), "--anchor"]) == 0
    assert "4 anchors, Rs 60.00 cr" in capsys.readouterr().out
    assert main([str(tmp_path / "missing.pdf")]) == 2
    with pytest.raises(SystemExit):
        main([str(rhp), "--upper-band", "-5"])
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out
