# Changelog

## 0.1.0 (25 December 2026)

First release, split out of a private IPO research project.

- Reads offer size, basic EPS, P/E, restated financials, peer P/E and market cap from an RHP, and allottees from an anchor allocation notice.
- Gives a status code and reason for every field that could not be read.
- Fixed while splitting: a misread market cap could change correctly stated units, making every year 10 times too large.
