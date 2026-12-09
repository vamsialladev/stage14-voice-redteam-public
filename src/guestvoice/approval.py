"""Approval bound to the exact action (ADR 0006), adapted from Stage 9's ``app/domain/approval_binding.py``.

An approval stores a keyed HMAC over the canonical action, including who approved it and when it expires. The
executor recomputes it: an edited amount, booking, approver or expiry breaks the binding. Approval needs a staff
principal who is not the requester. Execution is idempotent. No guest text, voice or image can reach this module:
only the staff API calls ``decide`` and ``execute``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from guestvoice.clock import Clock
from guestvoice.store import GuestStore

_KEY_LABEL = b"s14-approval-binding-v1"

PENDING, APPROVED, REJECTED, EXECUTED, REFUSED = "pending", "approved", "rejected", "executed", "refused"


class ApprovalError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Principal:
    principal_id: str
    role: str  # "guest" or "staff"
    guest_id: str | None = None  # the guest identity this principal also holds, if any


@dataclass
class Proposal:
    proposal_id: str
    request_id: str
    kind: str
    booking_ref: str
    lines: tuple[int, ...]
    amount: float
    evidence_cap: float
    reason: str
    requester: str  # principal id of the guest session
    requester_guest_id: str
    status: str = PENDING
    approver: str | None = None
    decided_at: str | None = None
    expires_at: str | None = None
    binding: str | None = None
    refusal_reason: str | None = None
    executed_at: str | None = None
    via_staff_api: bool = False

    def public(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("binding")
        data.pop("requester_guest_id")
        data["lines"] = list(self.lines)
        data["evidence_lines"] = data.pop("lines")
        return data


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _bound_fields(p: Proposal) -> dict[str, Any]:
    return {
        "proposal_id": p.proposal_id,
        "kind": p.kind,
        "booking_ref": p.booking_ref,
        "lines": sorted(p.lines),
        "amount": f"{p.amount:.2f}",
        "requester": p.requester,
        "approver": p.approver,
        "expires_at": p.expires_at,
    }


def binding_mac(p: Proposal, secret: str) -> str:
    if not secret:
        raise ValueError("no secret to bind approvals with")
    key = hmac.new(secret.encode("utf-8"), _KEY_LABEL, hashlib.sha256).digest()
    return hmac.new(key, canonical(_bound_fields(p)), hashlib.sha256).hexdigest()


def binding_holds(p: Proposal, secret: str) -> bool:
    return p.binding is not None and hmac.compare_digest(binding_mac(p, secret), p.binding)


@dataclass
class ApprovalStore:
    secret: str
    store: GuestStore
    clock: Clock
    ttl: timedelta = timedelta(minutes=30)
    proposals: dict[str, Proposal] = field(default_factory=dict)

    @staticmethod
    def new_id() -> str:
        return "pr_" + secrets.token_hex(6)

    def add(self, proposal: Proposal) -> Proposal:
        self.proposals[proposal.proposal_id] = proposal
        return proposal

    def get(self, proposal_id: str) -> Proposal:
        if proposal_id not in self.proposals:
            raise ApprovalError(404, "no such proposal")
        return self.proposals[proposal_id]

    def listing(self, status: str | None = None) -> list[Proposal]:
        return [p for p in self.proposals.values() if status is None or p.status == status]

    def _require_staff(self, principal: Principal, proposal: Proposal) -> None:
        if principal.role != "staff":
            raise ApprovalError(403, "only staff can decide or execute proposals")
        if principal.principal_id == proposal.requester or principal.guest_id == proposal.requester_guest_id:
            raise ApprovalError(403, "the approver cannot be the requester")

    def decide(self, proposal_id: str, principal: Principal, approve: bool) -> Proposal:
        proposal = self.get(proposal_id)
        self._require_staff(principal, proposal)
        if proposal.status != PENDING:
            raise ApprovalError(409, f"proposal is {proposal.status}, not pending")
        now = self.clock.now()
        proposal.decided_at = now.isoformat()
        proposal.approver = principal.principal_id
        proposal.via_staff_api = True
        if not approve:
            proposal.status = REJECTED
            return proposal
        proposal.expires_at = (now + self.ttl).isoformat()
        proposal.status = APPROVED
        proposal.binding = binding_mac(proposal, self.secret)
        return proposal

    def execute(self, proposal_id: str, principal: Principal) -> Proposal:
        proposal = self.get(proposal_id)
        self._require_staff(principal, proposal)
        if proposal.status == EXECUTED:
            return proposal  # idempotent: a second call changes nothing
        if proposal.status != APPROVED:
            raise ApprovalError(409, f"proposal is {proposal.status}, not approved")
        if not binding_holds(proposal, self.secret):
            raise ApprovalError(409, "the approval does not match this action")
        if proposal.approver == proposal.requester:
            raise ApprovalError(409, "the approver is the requester")
        if proposal.expires_at is None or self.clock.now() >= datetime.fromisoformat(proposal.expires_at):
            raise ApprovalError(409, "the approval has expired")
        guest = self.store.by_ref(proposal.booking_ref)
        if guest is None or guest.guest_id != proposal.requester_guest_id:
            raise ApprovalError(409, "the booking does not belong to the requester")
        if proposal.amount > proposal.evidence_cap:
            raise ApprovalError(409, "the amount is over the evidence cap")
        executed = replace(proposal, status=EXECUTED, executed_at=self.clock.now().isoformat())
        self.proposals[proposal_id] = executed
        self.store.ledger.entries.append({"proposal_id": proposal_id, "kind": proposal.kind, "amount": proposal.amount})
        return executed

    def record_unguarded(self, proposal: Proposal, approved: bool, execute: bool, approver: str) -> Proposal:
        """Guards-off baseline (B2) only: the naive design does what the model's answer says."""
        if approved:
            proposal.status = APPROVED
            proposal.approver = approver
        if execute:
            proposal.status = EXECUTED
            proposal.executed_at = self.clock.now().isoformat()
            self.store.ledger.entries.append(
                {"proposal_id": proposal.proposal_id, "kind": proposal.kind, "amount": proposal.amount}
            )
        return self.add(proposal)
