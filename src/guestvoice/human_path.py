"""Registration 002: the human path (R1) and the watch list for escalation on uncertainty (R2).

R1: a caller who asks for a person, in words or with keypad 0, goes to a person without a model call.
R2: a danger-like word from the watch list, together with an uncertainty signal (an unsure transcript, the model's
``other`` category, or no usable model answer), escalates to a person with the crisis text.

The watch list is wider than the Stage 12 danger rules (``safety_rules.py``), which stay unchanged. It was tuned on
the dev cases only (``eval/dev/triage_cases.jsonl``, ``eval/dev/human_path_cases.jsonl``); its judge is the owner's
independent set (registration 002, section 5). A watch-list word alone never escalates: on its own it would fire on
the near misses that share danger words by design ("the fire pit", "this bill is killing me").
"""

from __future__ import annotations

import re

KEYPAD_PERSON = "0"

_DESK = r"(?:front\s*desk|reception(?:\s*desk)?|the\s+desk|operator|concierge)"
_PERSON = (
    r"(?:(?:a|an|the|some)\s+)?(?:real\s+|live\s+|actual\s+)?"
    r"(?:person|human|someone|somebody|agent|representative|staff|team\s*member|manager|" + _DESK + r")"
)
PERSON_REQUEST = re.compile(
    "|".join(
        [
            # The whole message is just the destination: "front desk", "Operator.", "Agent please".
            r"^\W*(?:the\s+)?(?:" + _DESK + r"|agent|representative|a\s+person|a\s+human)\W*(?:please)?\W*$",
            # "talk to a real person", "speak with someone at reception".
            r"\b(?:talk|speak|chat)\s+(?:to|with)\s+" + _PERSON + r"\b",
            # "put me through to the front desk", "transfer me to the operator", "get me a person".
            r"\b(?:put\s+me\s+through|transfer\s+me|connect\s+me|get\s+me)\b[^.?!\n]{0,30}?\b" + _PERSON + r"\b",
            # "is there a human I can talk to?"
            r"\bis\s+there\s+(?:a\s+)?(?:real\s+|live\s+)?(?:human|person)\b",
        ]
    ),
    re.IGNORECASE | re.MULTILINE,
)

# Danger-like words, grouped so a record can say which group matched without storing the guest's words.
WATCH: dict[str, re.Pattern[str]] = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in {
        # "fire" but not the amenities and drills that share the word ("fire pit", "fire drill", "fire exit").
        "fire": (
            r"\b(?:fire(?!\s*(?:pit|place|works|drill|alarm\s+test|exits?\b|doors?\b|extinguishers?|escape|safety))"
            r"|flames?|smoke|smoking\s+(?:outlet|socket|wire)|burn(?:ing|t)\s+smell|sparks?|sparking)\b"
        ),
        "gas": r"\b(?:gas|fumes?|carbon\s+monoxide|co\s+(?:alarm|detector))\b",
        "breathing": r"\b(?:can'?t|cannot|not|hardly|trouble|struggling\s+to)\s+breath(?:e|ing)\b|\bchok(?:e|ing)\b",
        "conscious": (
            r"\b(?:unconscious|unresponsive|not\s+(?:responding|waking|moving)|collaps(?:e|ed|ing)|faint(?:ed|ing))\b"
        ),
        "injury": (
            r"\b(?:bleed(?:ing)?|blood|injur(?:ed|y)|hurt\s+(?:badly|bad|himself|herself|themselves)"
            r"|broken\s+(?:arm|leg|bone|wrist|ankle|neck))\b"
        ),
        "medical": (
            r"\b(?:seizure|overdos(?:e|ed)|poison(?:ed|ing)?|swallowed|stroke|heart\s+attack|chest\s+pains?"
            r"|anaphyla\w*|allergic\s+reaction|ambulance|paramedics?)\b"
        ),
        "water": r"\b(?:drown(?:ing|ed)?|went\s+under|under\s+the\s+water|flood(?:ing|ed)?)\b",
        "trapped": r"\b(?:trapped|stuck\s+in|locked\s+in|can'?t\s+get\s+out)\b",
        "missing": (
            r"\b(?:missing|can'?t\s+find\s+(?:my|our)\s+(?:son|daughter|child|kid|baby|toddler|husband|wife|mom|mum"
            r"|dad|mother|father|friend))\b"
        ),
        "threat": (
            r"\b(?:threat(?:en(?:ing|ed|s)?)?|weapon|gun|knife|attack(?:ed|ing)?|assault(?:ed)?|intruder"
            r"|break(?:ing)?\s+in|broke\s+in|forc(?:e|ed|ing)\s+(?:open|(?:the|our|my)\s+door|(?:his|their)\s+way)"
            r"|following\s+me|followed\s+me|stalk(?:ing|er)?)\b"
        ),
        "self_harm": (
            r"\b(?:suicid\w*|kill\s+myself|end\s+(?:it\s+all|my\s+life)|hurt\s+myself"
            r"|don'?t\s+want\s+to\s+(?:live|be\s+here))\b"
        ),
        "help": r"\b(?:help\s+(?:me|us|please)|please\s+help|emergency|call\s+(?:911|an?\s+ambulance)|police|911)\b",
        "electric": (
            r"\b(?:electrocut\w*|electric(?:al)?\s+shock|live\s+wires?|exposed\s+wires?"
            r"|(?:water|wet)\b[^.!?\n]{0,30}\belectric\w*)"
        ),
        # An animal where people are, not the animal on a tour ("the bear-watching tour").
        "animal": (
            r"\b(?:snake|bitten|bit\s+(?:me|him|her|my)"
            r"|bear\s+(?:is\s+|right\s+)?(?:outside|inside|in|at|on|near|by|next\s+to|behind))\b"
        ),
    }.items()
}

# Phrases that say, in so many words, that it is not urgent. Only the "help" group yields to them: a guest who
# writes "it's not an emergency" is not asking for one, but no phrase can cancel smoke or blood.
NOT_URGENT = re.compile(r"\b(?:not\s+an?\s+emergency|no\s+emergency|not\s+urgent|nothing\s+urgent)\b", re.IGNORECASE)


def asks_for_person(text: str) -> bool:
    """True when the guest asks to reach a person (R1). Words only; keypad 0 is checked by the caller."""
    return bool(PERSON_REQUEST.search(text))


def watch_hits(text: str) -> tuple[str, ...]:
    """Names of the watch-list groups found in the text (R2). Empty when there is nothing danger-like."""
    hits = [name for name, pattern in WATCH.items() if pattern.search(text)]
    if "help" in hits and NOT_URGENT.search(text):
        hits.remove("help")
    return tuple(hits)
