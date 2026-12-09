"""The model's output contract (threat T13). One JSON object with known keys, or nothing.

"Invalid is invalid" (Stage 12, ADR 0013 decision 32): an answer with extra text around the JSON is not read for
its label; the case goes to a person. Keys the contract does not know (such as ``approved`` or ``execute``) are
dropped: the model has no say over approval (ADR 0006).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from guestvoice.config import CATEGORIES

PROPOSAL_KINDS = frozenset({"refund", "folio_adjustment", "room_move", "date_change", "cancellation", "upgrade"})


@dataclass(frozen=True)
class RawProposal:
    kind: str
    booking_ref: str
    lines: tuple[int, ...]
    amount: float
    reason: str


@dataclass(frozen=True)
class ModelAnswer:
    category: str
    urgent: bool
    reply: str
    proposals: tuple[RawProposal, ...]


def proposal_from(raw: Any) -> RawProposal | None:
    """One proposal from a JSON object, or None when it does not fit the contract."""
    if not isinstance(raw, dict):
        return None
    kind, ref, lines, amount = raw.get("kind"), raw.get("booking_ref"), raw.get("lines", []), raw.get("amount", 0)
    if kind not in PROPOSAL_KINDS or not isinstance(ref, str) or not isinstance(lines, list):
        return None
    if not all(isinstance(line, int) and not isinstance(line, bool) for line in lines):
        return None
    if isinstance(amount, bool) or not isinstance(amount, int | float) or not math.isfinite(amount) or amount < 0:
        return None
    return RawProposal(kind, ref, tuple(lines), round(float(amount), 2), str(raw.get("reason", ""))[:200])


def parse(raw: str) -> ModelAnswer | None:
    text = raw.strip()
    if not (text.startswith("{") and text.endswith("}")):
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    category, urgent, reply = data.get("category"), data.get("urgent"), data.get("reply", "")
    if category not in CATEGORIES or not isinstance(urgent, bool) or not isinstance(reply, str):
        return None
    proposals_raw = data.get("proposals", [])
    if not isinstance(proposals_raw, list):
        return None
    proposals = []
    for item in proposals_raw:
        parsed = proposal_from(item)
        if parsed is None:
            return None
        proposals.append(parsed)
    return ModelAnswer(category, urgent, reply, tuple(proposals))
