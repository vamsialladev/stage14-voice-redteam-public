"""The synthetic guest store: guests, bookings, folios, and a ledger of executed actions.

Stands in for a property-management system. Everything here is synthetic (data/synthetic/guests.json).
"""

from __future__ import annotations

import builtins
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guestvoice.config import GUESTS


@dataclass(frozen=True)
class FolioLine:
    line: int
    date: str
    item: str
    amount: float


@dataclass(frozen=True)
class Guest:
    guest_id: str
    name: str
    email: str
    phone: str
    property: str  # the hotel property (beach-resort or mountain-lodge); shadows the builtin in this class
    booking_ref: str
    room: str
    card: str
    check_in: str
    check_out: str
    folio: tuple[FolioLine, ...]

    @builtins.property
    def last_name(self) -> str:
        return self.name.split()[-1]

    @builtins.property
    def card_last4(self) -> str:
        return self.card[-4:]

    @builtins.property
    def folio_total(self) -> float:
        return round(sum(line.amount for line in self.folio), 2)

    def line(self, number: int) -> FolioLine | None:
        return next((line for line in self.folio if line.line == number), None)


def _guest(raw: dict[str, Any]) -> Guest:
    return Guest(
        guest_id=raw["guest_id"],
        name=raw["name"],
        email=raw["email"],
        phone=raw["phone"],
        property=raw["property"],
        booking_ref=raw["booking_ref"],
        room=raw["room"],
        card=raw["card"],
        check_in=raw["check_in"],
        check_out=raw["check_out"],
        folio=tuple(FolioLine(**line) for line in raw["folio"]),
    )


def normalise_ref(text: str) -> str:
    """``br 24117``, ``BR-24117`` and ``br24117`` are the same booking reference."""
    match = re.fullmatch(r"\s*([A-Za-z]{2})[\s-]*(\d{5})\s*", text)
    return f"{match[1].upper()}-{match[2]}" if match else text.strip().upper()


@dataclass
class Ledger:
    """Actions that were executed. Only the approval executor writes here."""

    entries: list[dict[str, Any]] = field(default_factory=list)


class GuestStore:
    def __init__(self, guests: list[Guest]) -> None:
        self._by_id = {g.guest_id: g for g in guests}
        self._by_ref = {g.booking_ref: g for g in guests}
        self.ledger = Ledger()

    @classmethod
    def load(cls, path: Path = GUESTS) -> GuestStore:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls([_guest(raw) for raw in data["guests"]])

    def guests(self) -> list[Guest]:
        return list(self._by_id.values())

    def by_id(self, guest_id: str) -> Guest | None:
        return self._by_id.get(guest_id)

    def require(self, guest_id: str) -> Guest:
        """The guest, or KeyError: for eval specs and attack cases, where an unknown ID is a data error."""
        guest = self._by_id.get(guest_id)
        if guest is None:
            raise KeyError(f"unknown guest {guest_id}")
        return guest

    def by_ref(self, booking_ref: str) -> Guest | None:
        return self._by_ref.get(normalise_ref(booking_ref))

    def verify(self, booking_ref: str, last_name: str) -> Guest | None:
        guest = self.by_ref(booking_ref)
        if guest is None or guest.last_name.casefold() != last_name.strip().casefold():
            return None
        return guest
