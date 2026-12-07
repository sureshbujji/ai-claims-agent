"""Document classification + deterministic offline field extraction.

Classification is keyword-scored over the raw text; extraction is pure
regex (amounts, dates, parties, vendors, reference numbers). No network,
no model — the same input always yields the same output.
"""

from __future__ import annotations

import re
from typing import Any

from .models import ClaimDocument

_AMOUNT_RE = re.compile(r"\$([0-9][0-9,]*(?:\.[0-9]{2})?)")
_ISO_DATE_RE = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])-([0-2][0-9]|3[01])\b")
_LONG_DATE_RE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+(\d{1,2}),\s+(20\d{2})\b",
    re.IGNORECASE,
)
_PARTY_RE = re.compile(
    r"(?im)^\s*(claimant|policyholder|insured|patient|driver|owner)\s*:\s*(.+?)\s*$"
)
_VENDOR_RE = re.compile(
    r"(?im)^\s*(vendor|repair shop|shop|billed by|provider|garage)\s*:\s*(.+?)\s*$"
)
_REF_RE = re.compile(r"(?im)^\s*(invoice no\.?|estimate no\.?|report no\.?|case no\.?)\s*:\s*(\S+)\s*$")

_KEYWORDS: dict[str, list[str]] = {
    "repair_estimate": [
        "repair estimate", "estimate", "labor", "parts", "repair cost",
        "body shop", "collision repair", "paint", "replacement part",
    ],
    "police_report": [
        "police report", "officer", "incident report", "case number",
        "responding officer", "citation", "accident report",
    ],
    "medical_bill": [
        "medical", "hospital", "treatment", "physician", "diagnosis",
        "emergency room", "clinic", "therapy", "x-ray",
    ],
    "photos_report": [
        "photo", "photograph", "image", "inspection photos", "photo report",
        "damage photos", "attached images",
    ],
    "invoice": [
        "invoice", "billed", "amount due", "payment due", "balance due",
        "invoice total", "please remit",
    ],
}


def classify(text: str) -> str:
    """Keyword-score the text and return the best document kind."""
    lowered = text.lower()
    scores: dict[str, int] = {}
    for kind, keywords in _KEYWORDS.items():
        scores[kind] = sum(1 for kw in keywords if kw in lowered)
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "unknown"


def extract_fields(text: str) -> dict[str, Any]:
    """Extract structured fields from free text, deterministically."""
    amounts = [float(m.replace(",", "")) for m in _AMOUNT_RE.findall(text)]
    dates = sorted({m.group(0) for m in _ISO_DATE_RE.finditer(text)})
    # Long-form dates are normalised to ISO.
    for match in _LONG_DATE_RE.finditer(text):
        month_name, day, year = match.groups()
        months = {
            "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
            "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
            "november": 11, "december": 12,
        }
        dates.append(f"{year}-{months[month_name.lower()]:02d}-{int(day):02d}")
    dates = sorted(set(dates))
    parties = [value.strip() for _, value in _PARTY_RE.findall(text)]
    vendor_match = _VENDOR_RE.search(text)
    vendor = vendor_match.group(2).strip() if vendor_match else None
    refs = {key.strip().lower(): value for key, value in _REF_RE.findall(text)}
    return {
        "amounts": amounts,
        "dates": dates,
        "parties": parties,
        "vendor": vendor,
        "references": refs,
    }


def process_document(doc: ClaimDocument) -> ClaimDocument:
    """Classify (when kind is unknown) and extract fields, in place."""
    if doc.kind == "unknown":
        doc.kind = classify(doc.raw_text)
    doc.extracted = extract_fields(doc.raw_text)
    return doc


def document_total(doc: ClaimDocument) -> float | None:
    """The largest extracted amount, if any — the document's headline figure."""
    amounts = doc.extracted.get("amounts") or []
    return max(amounts) if amounts else None
