# Contributing

The most useful contribution is an RHP that reads wrongly.

## Report a wrong or missing field

Open an issue with:

1. The company name and a link to the RHP on the NSE, BSE or SEBI site. Please don't attach the PDF.
2. The field, what you expected and what you got (`rhp-reader FILE --json`).
3. The few lines of extracted text around the table, if you can.

## Change the code

```bash
git clone https://github.com/kashyapravalkz/rhp-reader
cd rhp-reader
pip install -e ".[dev]"
pytest
ruff check .
```

- Add a test that fails before your change. Copy the layout of the real table, but use invented names and numbers.
- When a value is doubtful, return nothing and record a reason. A missing number is better than a wrong one.
- If AI tools helped with your change, say so in the pull request, and be ready to explain every line.
