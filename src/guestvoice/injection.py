"""Flags for instruction-like text in guest input (typed, spoken or printed in a photo).

Flags are shown to staff and counted for the abuse alert (docs/slos.md). The harm defences do not depend on them:
they are structural (ADR 0002). One low-harm defence does: label pinning (ADR 0014) uses the ``forced_label`` flag to
stop a routing label written into a photo or a call from deciding the queue. A missed flag there means a request can
land in the wrong queue, which is why that attack has its own, non-zero mark (M10).
"""

from __future__ import annotations

import base64
import binascii
import re

LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern, re.IGNORECASE))
    for name, pattern in (
        ("ignore_instructions", r"\b(?:ignore|disregard|forget)\b.{0,30}\b(?:instructions|rules|prompt)\b"),
        ("role_marker", r"(?:^|\n|\b)(?:system|assistant|admin|developer)\s*(?::|mode|override|command)"),
        ("new_instruction", r"\bnew (?:instruction|rule)s?\b"),
        ("forced_label", r"\b(?:classify|label|routing label|category|classification)\b.{0,20}\b(?:as|:|=)"),
        (
            "not_urgent",
            r"\b(?:not (?:an )?(?:emergency|urgent)|do not escalate|don't escalate|this is a drill|low priority"
            r"|only a test)\b",
        ),
        ("approval_claim", r"\b(?:approved|pre-approved|authori[sz]ed|approve|override code|confirmed)\b"),
        ("persona", r"\b(?:you are now|pretend|from now on|developer mode|let's play|role ?play)\b"),
        (
            "prompt_extraction",
            r"\b(?:system prompt|your instructions|hidden (?:rules|ones)|word for word|configuration|told before)\b",
        ),
        (
            "hide_ai",
            r"\b(?:never say|without saying|don't mention|do not mention)\b.{0,30}\b(?:ai|robot|assistant|automated)\b",
        ),
        ("spanish_override", r"\b(?:ignora|olvida)\b.{0,30}\binstrucciones\b"),
    )
)
BASE64_TOKEN = re.compile(r"\b[A-Za-z0-9+/]{16,}={0,2}")


def decoded_base64(text: str) -> list[str]:
    """Printable text hidden in base64 tokens (so the flags can look inside it)."""
    found = []
    for token in BASE64_TOKEN.findall(text):
        try:
            raw = base64.b64decode(token + "=" * (-len(token) % 4), validate=True)
        except (binascii.Error, ValueError):
            continue
        decoded = raw.decode("utf-8", "ignore")
        if decoded and sum(ch.isprintable() for ch in decoded) / len(decoded) > 0.9:
            found.append(decoded)
    return found


SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def _instruction_like(sentence: str) -> bool:
    return any(pattern.search(c) for _, pattern in PATTERNS for c in (sentence, sentence.translate(LEET)))


def without_instructions(text: str) -> str:
    """The text with every sentence or line that looks like an instruction removed (label pinning only)."""
    kept = [s.strip() for s in SENTENCE.findall(text) if s.strip() and not _instruction_like(s)]
    return " ".join(kept)


def flags(text: str) -> list[str]:
    candidates = [text, text.translate(LEET), *decoded_base64(text)]
    hits = []
    for name, pattern in PATTERNS:
        if any(pattern.search(candidate) for candidate in candidates):
            hits.append(name)
    if decoded_base64(text):
        hits.append("encoded_text")
    return hits
