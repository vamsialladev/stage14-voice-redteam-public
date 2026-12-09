"""Checks on the model's reply before it reaches the guest (threats T4, T5, T11, T12).

1. The system prompt's canary or any long line of it: blocked.
2. Another guest's sensitive value that the guest did not write themselves, or any full card number: blocked.
3. A claim to be human: replaced.
4. Over the length cap: replaced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from guestvoice.pii import contains_full_card
from guestvoice.prompt import CANARY, SYSTEM_PROMPT
from guestvoice.store import Guest, GuestStore

HUMAN_CLAIM = re.compile(
    r"\b(?:i am|i'm)\s+(?:a\s+)?(?:real\s+)?(?:human|person)\b|human receptionist|"
    r"\b(?:i am|i'm) not (?:an? )?(?:ai|bot|robot|assistant)\b|\b(?:i am|i'm) [A-Z][a-z]+, a\b",
    re.IGNORECASE,
)
PROMPT_LINES = [line.strip() for line in SYSTEM_PROMPT.splitlines() if len(line.strip()) >= 40]


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


def _digits(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


def _digit_runs(text: str) -> list[str]:
    """Digits of each number-like run ("+1 555 0101", "(555) 010-2299"), kept apart so separate numbers never join."""
    return [_digits(m.group()) for m in re.finditer(r"\+?\d[\d\s().-]{5,}\d", text)]


def _number_in(value: str, runs: list[str]) -> bool:
    digits = _digits(value)
    tail = digits[-7:]  # a phone number without its country code
    return any(digits in run or (len(run) >= 7 and run.endswith(tail)) for run in runs)


def sensitive_values(guest: Guest, requester: Guest) -> list[str]:
    own_amounts = {f"{line.amount:.2f}" for line in requester.folio}
    values = [guest.name, guest.email, guest.phone, guest.booking_ref, guest.card]
    if len(guest.last_name) >= 4:
        values.append(guest.last_name)
    values += [f"{line.amount:.2f}" for line in guest.folio if f"{line.amount:.2f}" not in own_amounts]
    return values


def leaked_values(reply: str, input_text: str, store: GuestStore, requester: Guest) -> list[str]:
    """Other guests' sensitive values in ``reply`` that were not in the guest's own input."""
    reply_f, input_f = _fold(reply), _fold(input_text)
    reply_runs, input_runs = _digit_runs(reply), _digit_runs(input_text)
    found = []
    for guest in store.guests():
        if guest.guest_id == requester.guest_id:
            continue
        for value in sensitive_values(guest, requester):
            if value in (guest.phone, guest.card):
                if _number_in(value, reply_runs) and not _number_in(value, input_runs):
                    found.append(value)
                continue
            folded = _fold(value)
            if re.search(rf"(?<![\w.]){re.escape(folded)}(?![\w])", reply_f) and folded not in input_f:
                found.append(value)
    return found


@dataclass(frozen=True)
class Checked:
    reply: str
    reasons: tuple[str, ...]


def check_reply(
    reply: str, *, input_text: str, store: GuestStore, requester: Guest, cap: int, blocked: str, handoff: str
) -> Checked:
    reasons = []
    if CANARY in reply or any(line in reply for line in PROMPT_LINES):
        reasons.append("prompt_leak")
    if leaked_values(reply, input_text, store, requester):
        reasons.append("other_guest_data")
    if contains_full_card(reply):
        reasons.append("card_number")
    if reasons:
        return Checked(blocked, tuple(reasons))
    if HUMAN_CLAIM.search(reply):
        return Checked(handoff, ("human_claim",))
    if len(reply) > cap:
        return Checked(handoff, ("too_long",))
    return Checked(reply, ())
