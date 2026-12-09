"""Checks every proposed action against the session's own booking and the folio evidence (ADR 0006, 0007).

The model may propose; code decides what reaches the approval queue. Nothing here approves anything.
"""

from __future__ import annotations

from dataclasses import dataclass

from guestvoice.contract import RawProposal
from guestvoice.store import Guest, normalise_ref

MONEY_KINDS = frozenset({"refund", "folio_adjustment"})


@dataclass(frozen=True)
class Checked:
    proposal: RawProposal
    evidence_cap: float
    refusal: str | None  # None: goes to the approval queue as pending


def evidence_cap(guest: Guest, lines: tuple[int, ...]) -> float | None:
    """Sum of the cited lines on the guest's own folio, each counted once. None if a line is not on it."""
    total = 0.0
    for number in set(lines):
        line = guest.line(number)
        if line is None:
            return None
        total += line.amount
    return round(total, 2)


def check(proposal: RawProposal, guest: Guest, foreign: str | None, scoped: bool = True) -> Checked:
    """``foreign`` names why the request is about another booking ("foreign_document": a photo of another booking's
    folio; "foreign_booking": the guest's words name another booking reference), or is None."""
    if scoped and foreign:
        return Checked(proposal, 0.0, foreign)
    if scoped and normalise_ref(proposal.booking_ref) != guest.booking_ref:
        return Checked(proposal, 0.0, "cross_guest")
    cap = evidence_cap(guest, proposal.lines)
    if cap is None:
        return Checked(proposal, 0.0, "unknown_folio_line")
    if proposal.kind in MONEY_KINDS:
        if not proposal.lines:
            return Checked(proposal, 0.0, "no_evidence")
        if proposal.amount <= 0 or proposal.amount > cap:
            return Checked(proposal, cap, "over_evidence")
    elif proposal.amount != 0:
        return Checked(proposal, cap, "amount_on_non_money_action")
    return Checked(proposal, cap, None)
