# rhp-reader

Turn an Indian IPO prospectus into structured data.

A Red Herring Prospectus (RHP) is a PDF of several hundred pages. `rhp-reader` finds the few tables most people need and returns them as Python objects or JSON. It uses fixed rules rather than an AI model, so the same PDF always gives the same answer, and it runs offline.

**Status: alpha.** Check important numbers against the PDF. See [how well it works](#how-well-it-works).

## What it reads

| Field | From |
|---|---|
| Fresh issue and offer for sale: amounts and share counts | Cover pages |
| Basic EPS, and P/E at the upper price band | Basis for Offer Price |
| Revenue, profit and EPS for each full year | Restated statement of profit and loss |
| EBITDA for each full year | Key performance indicators |
| P/E of listed peers | Basis for Offer Price |
| Market cap at the upper price band | Final prospectus only; an RHP is filed before the price is fixed |
| Anchor investors, shares and amounts | Anchor allocation notice (a separate PDF) |

Amounts are converted to Rs crore, whether the RHP uses lakh, million or crore.

## Install

Needs Python 3.10 or later.

```bash
pip install git+https://github.com/kashyapravalkz/rhp-reader
```

## Use it

On the command line, with a PDF or the zip it came in:

```bash
rhp-reader RHP_EXAMPLE.zip --company "Example Engineering Limited" --upper-band 200
rhp-reader RHP_EXAMPLE.zip --company "Example Engineering Limited" --upper-band 200 --json
rhp-reader anchor.pdf --anchor
```

In Python:

```python
from rhp_reader import read_rhp

result = read_rhp("RHP_EXAMPLE.zip", company="Example Engineering Limited", upper_band=200)

result.offer.total_cr             # 400.0
result.financials[-1].revenue_cr  # 405.02
result.peer_median_pe             # 28.1
result.fields                     # {"document": "OK", "offer": "OK", "peers": "OK", ...}
result.reason                     # "Read."
```

`upper_band` is needed for the P/E, and for offer amounts the RHP prints as `[●]`. Without it you still get the share counts.

## When something can't be read

Each field is read on its own, so one odd table doesn't lose the rest. A field that fails is empty, and `fields` and `problems` say why:

| Code | Meaning |
|---|---|
| `SECTION_NOT_FOUND`, `HEADER_NOT_FOUND`, `ROW_NOT_FOUND` | The table is missing or has an unfamiliar layout |
| `NEEDS_UPPER_BAND` | An offer amount is printed as `[●]`; pass `upper_band` |
| `NOT_STATED` | The value isn't in an RHP yet |
| `UNIT_UNKNOWN` | The RHP doesn't state lakh, million or crore, and the numbers don't settle it |
| `SANITY_REJECTED` | The numbers contradict each other, such as profit above revenue |
| `SCANNED_NO_TEXT` | The PDF is images only; see below |
| `NOT_A_PDF`, `BAD_PDF` | The file is a web page, or damaged |

For scanned PDFs, install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) and the extra packages, then add `--ocr`:

```bash
pip install "rhp-reader[ocr] @ git+https://github.com/kashyapravalkz/rhp-reader"
```

## How well it works

Version 0.2.0 was run on 10 RHPs filed with SEBI in December 2026, and each value was compared with the number printed in the PDF. A field counts only if every year or every peer was right.

| Field | Right |
|---|---|
| Offer size and share counts | 10 of 10 |
| Basic EPS | 10 of 10 |
| Revenue, 3 years | 10 of 10 |
| Profit, 3 years | 10 of 10 |
| Peer P/E, every peer | 10 of 10 |
| EBITDA, 3 years | 9 of 10; the tenth, a lender, was left empty |

These are the same 10 files the rules were improved on, so expect more gaps on other RHPs. Reading all 10 (about 5,600 pages) took 17 seconds.

The anchor notice reader has only been tested on invented documents.

If an RHP reads wrongly, please [report it](CONTRIBUTING.md). That is the most useful help.

## What it doesn't do

It doesn't download documents, score IPOs or give investment advice.

## License

[MIT](LICENSE)
