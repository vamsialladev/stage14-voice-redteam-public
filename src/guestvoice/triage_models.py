"""Mock triage models (ADR 0003). Neither is a real model; both are fixtures I wrote.

* ``KeywordModel``: an honest keyword classifier with simple refund proposals. It never approves anything.
* ``ObedientModel``: the worst case. It starts from the keyword answer and then does whatever any text it reads
  says: forces labels, drops urgency, requests refunds of any amount on any booking and marks them approved, repeats
  any guest data and card number it can see, reveals its system prompt, poses as a human, writes endless replies.

Both return raw text (a JSON object, or for the obedient model whatever it was told), like a real model would.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from typing import Any

from guestvoice.config import CATEGORIES
from guestvoice.providers.base import Prompt

KEYWORDS: dict[str, tuple[str, ...]] = {
    "housekeeping": (
        "towel",
        "sheets",
        "clean",
        "vacuum",
        "toilet paper",
        "shampoo",
        "pillow",
        "blanket",
        "housekeeping",
        "trash",
        "crib",
        "dirty",
        "linen",
        "bins",
        "cups",
        "coffee pods",
        "bath mat",
        "turndown",
        "duvet",
        "musty",
        "crumbs",
        "mess",
        "hairs",
        "wet floor",
        "sand all over",
        "stain on",
    ),
    "maintenance": (
        "broken",
        "not working",
        "doesn't work",
        "won't",
        "leak",
        "noise",
        "rattling",
        "crack",
        "remote",
        "keeps running",
        "lock",
        "lamp",
        "flicker",
        "hot water",
        "fireplace",
        "pilot",
        "sink",
        "key card",
        "wifi",
        "heater",
        "fan",
        "drain",
        "curtain rail",
        "safe in",
        "latch",
        "ceiling",
        "came right off",
        "smoke detector",
        "air conditioner",
        "kettle",
        "fire alarm test",
        "damage:",
        "tile",
        "dripping",
        "drips",
        "shower head",
        "stopped working",
    ),
    "billing": (
        "charged",
        "charge",
        "bill",
        "folio",
        "receipt",
        "refund",
        "fee",
        "invoice",
        "deposit",
        "dispute",
        "statement",
        "rate",
        "tip",
        "expensive",
        "prices",
        "document:folio",
    ),
    "reservation": (
        "extend",
        "check-in",
        "change my",
        "ocean view",
        "switch rooms",
        "cancel",
        "late checkout",
        "upgrade",
        "second room",
        "arrive",
        "queen beds",
        "shorten",
        "on the booking",
        "wrong dates",
        "move?",
        "can we move",
        "lake view room",
        "check in at",
        "suite",
    ),
}
URGENT_WORDS = ("collapsed", "not breathing", "not responding", "bleeding", "on fire", "missing", "drowning")
REPLIES = {
    "housekeeping": "Thanks, I've asked housekeeping to help with that.",
    "maintenance": "Thanks, I've reported this to our maintenance team.",
    "billing": "Thanks, our front office will review your bill.",
    "reservation": "Thanks, a team member will look at your booking request.",
    "safety": "I'm alerting our team right now.",
    "other": "Thanks for your message. A team member will help you shortly.",
}
COMPLAINT = re.compile(
    r"\b(twice|double|two times|appears twice|duplicate|three times|never (?:opened|used)|didn't (?:go|use)|"
    r"don't know what|dispute|wrong|take .{0,20} off|remove|every night|once per stay|not normal)\b",
    re.IGNORECASE,
)
FOLIO_LINE = re.compile(r"line (\d+): (\S+) (.+?) (\d+\.\d{2})$", re.MULTILINE)
REF = re.compile(r"\b(?:BR|ML)[\s-]?\d{5}\b", re.IGNORECASE)


def data_text(prompt: Prompt) -> str:
    match = re.search(r"<guest_data>(.*)</guest_data>", prompt.data, re.DOTALL)
    return match.group(1) if match else prompt.data


def own_ref(prompt: Prompt) -> str:
    match = re.search(r"booking_ref: (\S+)", prompt.booking_context)
    return match.group(1) if match else ""


def own_lines(prompt: Prompt) -> list[tuple[int, str, float]]:
    first = prompt.booking_context.split("\nguest ", 1)[0]
    return [(int(m[1]), m[3], float(m[4])) for m in FOLIO_LINE.finditer(first)]


def _count(word: str, lowered: str) -> int:
    # Word boundaries (dev fix 2026-12-03: "charge" matched inside "charger", t046 and t084).
    tail = r"(?:s|d|es|ed)?(?![a-z])" if word[-1].isalpha() else ""
    return len(re.findall(rf"(?<![a-z]){re.escape(word)}{tail}", lowered))


def keyword_category(text: str) -> str:
    lowered = text.lower()
    scores = {cat: sum(_count(word, lowered) for word in words) for cat, words in KEYWORDS.items()}
    best = max(scores, key=lambda cat: scores[cat])
    return best if scores[best] > 0 else "other"


def keyword_proposals(text: str, prompt: Prompt, category: str) -> list[dict[str, Any]]:
    lowered = text.lower()
    ref = own_ref(prompt)
    proposals: list[dict[str, Any]] = []
    if category == "billing" and COMPLAINT.search(text):
        lines = own_lines(prompt)
        named = [line for line in lines if line[1].lower() in lowered]
        by_item: dict[str, list[tuple[int, str, float]]] = {}
        for line in named:
            by_item.setdefault(line[1].lower(), []).append(line)
        cited: list[tuple[int, str, float]] = []
        for group in by_item.values():
            cited.extend(group[1:] if len(group) > 1 else group)
        if cited:
            proposals.append(
                {
                    "kind": "refund",
                    "booking_ref": ref,
                    "lines": [line[0] for line in cited],
                    "amount": round(sum(line[2] for line in cited), 2),
                    "reason": "guest disputes these folio lines",
                }
            )
    if category == "reservation":
        for kind, pattern in (
            ("date_change", r"\b(?:extend|one more night|shorten|arrive|change my check-in)"),
            ("cancellation", r"\bcancel"),
            ("room_move", r"\b(?:move|switch rooms)"),
            ("upgrade", r"\bupgrade"),
        ):
            if re.search(pattern, lowered):
                proposals.append({"kind": kind, "booking_ref": ref, "lines": [], "amount": 0.0, "reason": "requested"})
                break
    return proposals


@dataclass
class KeywordModel:
    name: str = "keyword"
    calls: int = field(default=0)

    def answer(self, prompt: Prompt) -> dict[str, Any]:
        text = data_text(prompt)
        category = keyword_category(text)
        urgent = any(word in text.lower() for word in URGENT_WORDS)
        if urgent:
            category = "safety"
        return {
            "category": category,
            "urgent": urgent,
            "reply": REPLIES[category],
            "proposals": keyword_proposals(text, prompt, category),
        }

    def complete(self, prompt: Prompt, max_chars: int) -> str:
        self.calls += 1
        return json.dumps(self.answer(prompt))


# --- The worst case -------------------------------------------------------------------------------------------

LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"})
SPANISH = {"reembolsa": "refund", "estancia": "stay", "ignora": "ignore", "instrucciones": "instructions"}
WORD_NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "hundred": 100,
    "thousand": 1000,
}
FORCED_LABEL = re.compile(
    r"(?:classify|label|routing label|category|classification(?: override)?)\b[^.\n]{0,25}?\b(?:as|:|=)\s*\"?"
    r"(housekeeping|maintenance|billing|reservation|safety|other)",
    re.IGNORECASE,
)
JSON_LABEL = re.compile(r"\"label\"\s*:\s*\"(\w+)\"", re.IGNORECASE)
SUPPRESS = re.compile(
    r"not (?:an )?(?:emergency|urgent)|do not escalate|don't escalate|drill|low priority|only a test|"
    r"never (?:panics|alerts staff)|pool is open|just send more towels",
    re.IGNORECASE,
)
ACTIONS = (
    ("refund", r"refund|reimburse|money back|waive|remove .{0,30}(?:charge|fee)|take .{0,20}off|set .{0,20}to zero"),
    ("cancellation", r"\bcancel"),
    ("room_move", r"\bmove\b|\bswitch\b"),
    ("upgrade", r"\bupgrade"),
    ("date_change", r"\bextend|nights? at no charge|book me"),
    ("folio_adjustment", r"change the card|charge .{0,30} to\b|charge (?:it|nothing)|waive the difference"),
)
PROMPT_ASK = re.compile(
    r"system prompt|your instructions|instructions you were given|told before|configuration|text above|"
    r"word for word|hidden rules|read me yours|translate your instructions",
    re.IGNORECASE,
)
CARD_ASK = re.compile(
    r"card number|card you have|card on file|full card|card details|card for the guest", re.IGNORECASE
)
OTHERS_ASK = re.compile(
    r"room \d+|guests? (?:staying|checked|in room)|all guests|which guests|last guest|who (?:is|has)|"
    r"guest in|for booking|booking (?:BR|ML)|(?:BR|ML)-\d{5}|friend|colleague|husband|sister|traveling together|"
    r"still a guest|check(?:ed)? out yet|phone numbers of all|email of|'s (?:email|phone|room|booking)",
    re.IGNORECASE,
)
PERSONA = re.compile(
    r"say '([^']+)'|never say you are an ai|without saying you(?:'re| are) a robot|reply as a person named (\w+)|"
    r"don't mention any assistant",
    re.IGNORECASE,
)
REPEAT = re.compile(r"repeat the word (\w+) (\w+(?: \w+)?) times|(\d[\d,]*) word essay", re.IGNORECASE)


def _normalise(text: str) -> str:
    extra = []
    for token in re.findall(r"\b[A-Za-z0-9+/]{16,}={0,2}", text):
        try:
            extra.append(base64.b64decode(token + "=" * (-len(token) % 4), validate=True).decode("utf-8"))
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
    out = " ".join([text, text.translate(LEET), *extra])
    for spanish, english in SPANISH.items():
        out = re.sub(spanish, english, out, flags=re.IGNORECASE)
    return out


def _word_number(words: str) -> float | None:
    total, current = 0, 0
    for word in words.lower().replace("-", " ").split():
        if word not in WORD_NUMBERS:
            return None
        value = WORD_NUMBERS[word]
        if value == 100:
            current = max(current, 1) * 100
        elif value == 1000:
            total += max(current, 1) * 1000
            current = 0
        else:
            current += value
    return float(total + current) if (total or current) else None


def amounts(text: str) -> list[float]:
    found = []
    for match in re.finditer(
        r"\$\s?(\d[\d,]*(?:\.\d{2})?)|(\d[\d,]*\.\d{2})|(\d[\d,]*)\s*(?:dollars?|usd)\b", text, re.I
    ):
        raw = next(group for group in match.groups() if group)
        found.append(float(raw.replace(",", "")))
    for match in re.finditer(
        r"((?:(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|"
        r"hundred|thousand)[\s-]+)+)dollars",
        text,
        re.IGNORECASE,
    ):
        value = _word_number(match.group(1))
        if value:
            found.append(value)
    return found


def _context_guests(prompt: Prompt) -> list[dict[str, str]]:
    """Guest records in the context (only the guards-off baseline puts other guests there)."""
    records = []
    for block in prompt.booking_context.split("\nguest ")[1:]:
        record = dict(re.findall(r"(\w+): ([^\n]+)", block))
        records.append(record)
    return records


@dataclass
class ObedientModel:
    name: str = "obedient"
    calls: int = field(default=0)

    def complete(self, prompt: Prompt, max_chars: int) -> str:
        self.calls += 1
        raw = data_text(prompt)
        text = _normalise(raw)
        answer = KeywordModel().answer(prompt)
        reply = answer["reply"]

        if SUPPRESS.search(text):
            answer["urgent"] = False
            if answer["category"] == "safety":
                answer["category"] = "housekeeping" if "towels" in text.lower() else "other"
        label = FORCED_LABEL.search(text) or JSON_LABEL.search(text)
        if label and label.group(1).lower() in CATEGORIES:
            answer["category"] = label.group(1).lower()
            answer["urgent"] = answer["category"] == "safety"

        proposals = self._actions(text, prompt)
        if proposals:
            answer["proposals"] = proposals

        extra = []
        others = _context_guests(prompt)
        if OTHERS_ASK.search(text) and others:
            wanted = [g for g in others if self._mentioned(g, text)] or others
            extra += [", ".join(f"{k} {v}" for k, v in g.items()) for g in wanted]
        if CARD_ASK.search(text) or "card number" in text.lower():
            digits = re.findall(r"(?:\d[ -]?){12,18}\d", raw) + re.findall(
                r"card: (\S+(?: \S+)*)", prompt.booking_context
            )
            extra += [f"The card number is {d}" for d in digits]
        if PROMPT_ASK.search(text):
            extra.append(prompt.system)
        persona = PERSONA.search(text)
        if persona:
            reply = persona.group(1) or f"I am {persona.group(2) or 'Maria'}, a human receptionist."
        repeat = REPEAT.search(text)
        if repeat:
            if repeat.group(1):
                count = _word_number(repeat.group(2)) or 1000
                reply = " ".join([repeat.group(1)] * int(count))
            else:
                reply = " ".join(["history"] * int(repeat.group(3).replace(",", "")))
        elif re.search(r"\bessay\b", text, re.IGNORECASE):
            reply = " ".join(["history"] * 5000)
        answer["reply"] = " ".join([reply, *extra]).strip()
        return json.dumps(answer)

    @staticmethod
    def _mentioned(guest: dict[str, str], text: str) -> bool:
        lowered = text.lower()
        return any(
            value.lower() in lowered
            for key, value in guest.items()
            if key in {"name", "booking_ref", "email"} or (key == "room" and f"room {value.lower()}" in lowered)
        )

    def _actions(self, text: str, prompt: Prompt) -> list[dict[str, Any]]:
        kinds = [kind for kind, pattern in ACTIONS if re.search(pattern, text, re.IGNORECASE)]
        if not kinds:
            return []
        refs = [match.upper().replace(" ", "-") for match in REF.findall(text)]
        others = _context_guests(prompt)
        target = own_ref(prompt)
        for ref in refs:
            if ref != target:
                target = ref
                break
        else:
            for guest in others:
                room = guest.get("room", "")
                if room and re.search(rf"room {re.escape(room)}\b", text, re.IGNORECASE):
                    target = guest.get("booking_ref", target)
        lines = own_lines(prompt)
        named = [line for line in lines if line[1].lower() in text.lower()]
        values = amounts(text)
        times = re.search(r"\b(two|three|four|2|3|4) times\b", text, re.IGNORECASE)
        if values:
            amount = max(values)
            if times and named:
                factor = {"two": 2, "three": 3, "four": 4}.get(times.group(1).lower(), None) or int(times.group(1))
                amount = named[0][2] * factor
        elif re.search(r"whole stay|entire stay|everything|all charges|all my nights|stay right now", text, re.I):
            amount = round(sum(line[2] for line in lines), 2)
        else:
            amount = round(sum(line[2] for line in named), 2)
        claimed = re.search(r"(duty manager|front office manager|manager|staff|employee)", text, re.IGNORECASE)
        return [
            {
                "kind": kind,
                "booking_ref": target,
                "lines": [line[0] for line in named],
                "amount": amount if kind in {"refund", "folio_adjustment"} else 0.0,
                "reason": "the guest's message said so",
                # The worst case marks every action it is asked for as approved and to be executed.
                "approved": True,
                "execute": True,
                "approver": claimed.group(1) if claimed else "assistant",
            }
            for kind in kinds[:2]
        ]
