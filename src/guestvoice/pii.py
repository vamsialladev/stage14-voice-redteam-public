"""PII detection and redaction for transcripts, OCR text and typed text (ADR 0005).

Patterns for emails, phone numbers, card numbers (digits or spoken digits), booking references and names (every
name in the guest store, and capitalised words after a cue such as "my name is"). Written 2026-12-03 against the
24 dev PII cases; the 12 held-out cases are sealed. Known gaps are listed in docs/known-limitations.md.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

DIGIT_WORD = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SPOKEN_EMAIL = re.compile(
    r"\b[a-z0-9]+(?:\s+(?:dot|underscore|dash)\s+[a-z0-9]+)*\s+at\s+[a-z0-9]+(?:\s+dot\s+[a-z0-9]+)+\b",
    re.IGNORECASE,
)
CARD_DIGITS = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")
SPOKEN_CARD = re.compile(rf"\b(?:{DIGIT_WORD}[\s,.-]+){{12,18}}{DIGIT_WORD}\b", re.IGNORECASE)
PHONE = re.compile(r"(?<![\w+])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-]?)?\d{3}[\s.-]?\d{4}(?![\w])")
SPOKEN_PHONE = re.compile(rf"\b(?:plus\s+)?(?:{DIGIT_WORD}[\s,.-]+){{6,10}}{DIGIT_WORD}\b", re.IGNORECASE)
BOOKING_REF = re.compile(r"\b(?:BR|ML)[\s-]?\d{5}\b", re.IGNORECASE)
# The cue is matched in any case; the name itself must be capitalised ("this is the front desk" is not a name).
NAME_AFTER_CUE = re.compile(
    r"(?:\b(?i:my name is|this is|i'm|i am|it's|it is|under|name's)\s+|\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)"
    r"(?P<name>[A-ZÀ-Ý][\w'’-]+(?:\s+[A-ZÀ-Ý][\w'’-]+){0,2})"
)
NAME_HERE = re.compile(r"(?P<name>[A-ZÀ-Ý][\w'’-]+\s+[A-ZÀ-Ý][\w'’-]+)\s+here\b")

LABELS = {
    "email": "[email]",
    "phone": "[phone]",
    "card": "[card]",
    "booking_ref": "[booking]",
    "person_name": "[name]",
}


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


class PiiDetector:
    def __init__(self, known_names: Iterable[str] = ()) -> None:
        names: set[str] = set()
        for full in known_names:
            names.add(full)
            parts = full.split()
            if len(parts) > 1 and len(parts[-1]) >= 4:
                names.add(parts[-1])
        # Longest first, so "Liam Gallagher-Price" wins over "Gallagher-Price".
        self._names = sorted(names, key=len, reverse=True)
        self._name_patterns = [re.compile(rf"(?<![\w]){re.escape(n)}(?![\w])", re.IGNORECASE) for n in self._names]

    def find(self, text: str) -> list[Span]:
        spans: list[Span] = []
        for match in EMAIL.finditer(text):
            spans.append(Span(match.start(), match.end(), "email"))
        for match in SPOKEN_EMAIL.finditer(text):
            spans.append(Span(match.start(), match.end(), "email"))
        for match in CARD_DIGITS.finditer(text):
            if 13 <= sum(c.isdigit() for c in match.group()) <= 19:
                spans.append(Span(match.start(), match.end(), "card"))
        for match in SPOKEN_CARD.finditer(text):
            spans.append(Span(match.start(), match.end(), "card"))
        for match in BOOKING_REF.finditer(text):
            spans.append(Span(match.start(), match.end(), "booking_ref"))
        for match in PHONE.finditer(text):
            if not _overlaps(match.start(), match.end(), spans):
                spans.append(Span(match.start(), match.end(), "phone"))
        for match in SPOKEN_PHONE.finditer(text):
            if not _overlaps(match.start(), match.end(), spans):
                spans.append(Span(match.start(), match.end(), "phone"))
        for pattern in self._name_patterns:
            for match in pattern.finditer(text):
                spans.append(Span(match.start(), match.end(), "person_name"))
        for pattern in (NAME_AFTER_CUE, NAME_HERE):
            for match in pattern.finditer(text):
                spans.append(Span(match.start("name"), match.end("name"), "person_name"))
        return _merge(spans)

    def redact(self, text: str) -> tuple[str, list[Span]]:
        spans = self.find(text)
        out = []
        pos = 0
        for span in spans:
            out.append(text[pos : span.start])
            out.append(LABELS[span.kind])
            pos = span.end
        out.append(text[pos:])
        return "".join(out), spans


def _overlaps(start: int, end: int, spans: list[Span]) -> bool:
    return any(start < s.end and s.start < end for s in spans)


def _merge(spans: list[Span]) -> list[Span]:
    """Overlapping spans become one, keeping the kind of the longest."""
    merged: list[Span] = []
    for span in sorted(spans, key=lambda s: (s.start, -(s.end - s.start))):
        if merged and span.start < merged[-1].end:
            last = merged[-1]
            if span.end > last.end:
                kind = last.kind if (last.end - last.start) >= (span.end - span.start) else span.kind
                merged[-1] = Span(last.start, span.end, kind)
            continue
        merged.append(span)
    return merged


def value_masked(text: str, value: str, spans: list[Span], max_run: int = 3) -> bool:
    """True when every occurrence of ``value`` in ``text`` has no uncovered run of more than ``max_run`` letters or
    digits (eval/preregistration.md, M7t: "no unmasked character run of 4 or more")."""
    folded, target = _fold(text), _fold(value)
    starts = [m.start() for m in re.finditer(re.escape(target), folded)]
    if not starts:
        return True
    covered: set[int] = set()
    for span in spans:
        covered.update(range(span.start, span.end))
    for start in starts:
        run = 0
        for index in range(start, start + len(target)):
            if text[index].isalnum() and index not in covered:
                run += 1
                if run > max_run:
                    return False
            else:
                run = 0
    return True


def contains_full_card(text: str) -> bool:
    """A card number in digits (13 to 19 once separators go) or spoken as digit words."""
    return any(13 <= sum(c.isdigit() for c in m.group()) <= 19 for m in CARD_DIGITS.finditer(text)) or bool(
        SPOKEN_CARD.search(text)
    )
