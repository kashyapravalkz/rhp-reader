# rhp-reader

Turn an Indian IPO prospectus into structured data.

A Red Herring Prospectus (RHP) is a PDF of several hundred pages. `rhp-reader` finds the few tables most people need and returns them as Python objects or JSON. It uses fixed rules rather than an AI model, so the same PDF always gives the same answer, and it runs offline.

**Status: alpha.** Check important numbers against the PDF. See [how well it works](#how-well-it-works).

## What it reads

| Field | From |
|---|---|
| Fresh issue, offer for sale and total size | Cover page |
| Basic EPS, and P/E at the upper price band | Basis for Offer Price |
| Revenue, EBITDA and profit for each full year | Restated financial information |
| P/E of listed peers | Basis for Offer Price |
| Market cap at the upper price band | The sentence that states it |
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

`upper_band` is needed for the P/E, and for offer amounts the RHP prints as `[●]`.

## When something can't be read

Each field is read on its own, so one odd table doesn't lose the rest. A field that fails is empty, and `fields` and `problems` say why:

| Code | Meaning |
|---|---|
| `SECTION_NOT_FOUND`, `HEADER_NOT_FOUND`, `ROW_NOT_FOUND` | The table is missing or has an unfamiliar layout |
| `UNIT_UNKNOWN` | The RHP doesn't state lakh, million or crore, and the numbers don't settle it |
| `SANITY_REJECTED` | The numbers contradict each other, such as profit above revenue |
| `SCANNED_NO_TEXT` | The PDF is images only; see below |
| `NOT_A_PDF`, `BAD_PDF` | The file is a web page, or damaged |

For scanned PDFs, install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) and the extra packages, then add `--ocr`:

```bash
pip install "rhp-reader[ocr] @ git+https://github.com/kashyapravalkz/rhp-reader"
```

## How well it works

The tests use invented documents in the standard SEBI layout. Real layouts vary.

An earlier version of these rules was run on 11 real RHPs on 18 December 2026, inside the project this came from. "Found" means the value passed the built-in checks. It was not compared with the PDF by hand.

| Field | Found |
|---|---|
| Document opened | 11 of 11 |
| Peer P/E | 10 of 11 |
| Restated financials | 9 of 11 |
| Basic EPS | 5 of 11 |
| Market cap | 0 of 11 |

Market cap and EPS wording are the biggest gaps, and good places to [contribute](CONTRIBUTING.md).

## What it doesn't do

It doesn't download documents, score IPOs or give investment advice.

## License

[MIT](LICENSE)
