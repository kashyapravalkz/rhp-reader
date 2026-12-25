# Changelog

## 0.2.0 (25 December 2026)

Reworked after running 0.1.0 on 10 real RHPs from the SEBI site.

- Reads every page with pypdfium2 instead of pypdf. A 542-page RHP without bookmarks took 10 minutes and now takes about 2 seconds, and pages are no longer skipped because of wrong bookmarks.
- EPS is found in all 10 files.
- Peer names and values that wrap over several lines are read, and the table is checked against the highest, lowest and average P/E the RHP states.
- Revenue split into lines (lenders), wrapped year headings, "₹ in millions" and part-year columns are read correctly.
- EBITDA is taken from the key-indicator table whose revenue matches the restated statement.
- Share counts are returned when the RHP prints an amount as `[●]`.
- Fixed: associates' profit could be taken for the company's profit, and the stated unit was then changed to fit it. A stated unit is now never changed; numbers that contradict each other are rejected.
- Market cap is reported as `NOT_STATED` for RHPs, which are filed before the price is fixed.

## 0.1.0 (25 December 2026)

First release, split out of a private IPO research project.

- Reads offer size, basic EPS, P/E, restated financials, peer P/E and market cap from an RHP, and allottees from an anchor allocation notice.
- Gives a status code and reason for every field that could not be read.
- Fixed while splitting: a misread market cap could change correctly stated units, making every year 10 times too large.
