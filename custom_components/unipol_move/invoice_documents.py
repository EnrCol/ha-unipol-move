"""Metadata derived from official invoice PDFs."""
from __future__ import annotations

import re
from datetime import date
from io import BytesIO

from pypdf import PdfReader

_DUE = re.compile(
    r"\b(?:DATA\s+(?:DI\s+)?SCAD(?:ENZA)?\.?|SCADENZA\s+PAGAMENTO)"
    r"\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}[/.]\d{2}[/.]\d{4})\b",
    re.IGNORECASE,
)


def invoice_due_date(pdf: bytes) -> date | None:
    """Use only explicitly labelled, unambiguous payment deadlines."""
    pages = PdfReader(BytesIO(pdf)).pages
    if not pages:
        return None
    dates = set()
    for match in _DUE.finditer(pages[0].extract_text() or ""):
        value = match[1]
        if "/" in value or "." in value:
            day, month, year = re.split(r"[/.]", value)
            value = f"{year}-{month}-{day}"
        try:
            dates.add(date.fromisoformat(value))
        except ValueError:
            return None
    return next(iter(dates)) if len(dates) == 1 else None
