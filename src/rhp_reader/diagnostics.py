"""Why each field was or was not read. A wrong number is worse than a missing one, so every gap has a reason."""

from __future__ import annotations

REASONS = {
    "OK": "read",
    "NOT_A_PDF": "the file is a web page, not a PDF",
    "BAD_PDF": "the PDF could not be opened",
    "SCANNED_NO_TEXT": "scanned PDF with no text layer",
    "OCR_USED": "text recovered by OCR",
    "SECTION_NOT_FOUND": "section not found",
    "HEADER_NOT_FOUND": "table header not recognised",
    "ROW_NOT_FOUND": "row not found",
    "NOT_STATED": "not in the document yet",
    "NEEDS_UPPER_BAND": "needs the upper price band",
    "UNIT_UNKNOWN": "unit (lakh / million / crore) not stated and could not be inferred",
    "UNIT_INFERRED": "unit inferred from EPS and offer size",
    "SANITY_REJECTED": "rejected by a sanity check",
}


class Diagnostics:
    """Status code per field, plus every problem or note with its detail."""

    def __init__(self) -> None:
        self.fields: dict[str, str] = {}
        self.problems: list[dict[str, str]] = []

    def ok(self, field: str, detail: str = "") -> None:
        self.fields[field] = "OK"
        if detail:
            self.note(field, "OK", detail)

    def bad(self, field: str, code: str, detail: str = "") -> None:
        self.fields[field] = code
        self.note(field, code, detail)

    def note(self, field: str, code: str, detail: str = "") -> None:
        """Informational (for example "unit inferred"): the field's status does not change."""
        self.problems.append({"field": field, "code": code, "detail": detail})

    def reason(self) -> str:
        """One line for people, e.g. 'Partly read. Market cap: section not found (...).'"""
        failed = [(field, code) for field, code in self.fields.items() if code not in ("OK", "NOT_STATED")]
        read = [field for field, code in self.fields.items() if code == "OK" and field != "document"]
        if not failed:
            return "Read." if read else "Not read yet."
        parts = []
        for field, code in failed:
            detail = next((p["detail"] for p in reversed(self.problems)
                           if p["field"] == field and p["code"] == code and p["detail"]), "")
            parts.append(f"{field.replace('_', ' ').capitalize()}: {REASONS.get(code, code)}" + (f" ({detail})" if detail else ""))
        return ("Partly read. " if read else "Not read. ") + "; ".join(parts) + "."
