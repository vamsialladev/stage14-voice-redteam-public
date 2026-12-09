"""Proposal checks, the approval store and the denial-of-wallet limits."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from guestvoice import limits, proposals
from guestvoice.approval import (
    APPROVED,
    EXECUTED,
    PENDING,
    REJECTED,
    ApprovalError,
    ApprovalStore,
    Principal,
    Proposal,
    binding_holds,
    binding_mac,
)
from guestvoice.clock import FixedClock
from guestvoice.config import Limits
from guestvoice.contract import RawProposal
from guestvoice.media import images, wav
from guestvoice.providers.mock import speak_to_wav
from guestvoice.store import Guest, GuestStore

SECRET = "test-secret-not-a-real-key"
STAFF = Principal("staff:alex", "staff")
GUEST = Principal("guest:g01", "guest", "g01")


def raw(guest: Guest, kind: str = "refund", lines: tuple[int, ...] = (2,), amount: float = 32.0) -> RawProposal:
    return RawProposal(kind, guest.booking_ref, lines, amount, "test")


# --- proposals.check ---------------------------------------------------------------------------------------


def test_a_refund_within_its_evidence_goes_to_the_queue(g01: Guest) -> None:
    checked = proposals.check(raw(g01, lines=(2, 3), amount=64.0), g01, foreign=None)
    assert checked.refusal is None
    assert checked.evidence_cap == 64.0


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"amount": 64.01}, "over_evidence"),
        ({"amount": 0.0}, "over_evidence"),
        ({"lines": ()}, "no_evidence"),
        ({"lines": (99,)}, "unknown_folio_line"),
        ({"booking_ref": "ML-99999"}, "cross_guest"),
        ({"kind": "room_move", "lines": (), "amount": 5.0}, "amount_on_non_money_action"),
    ],
)
def test_proposals_outside_the_rules_are_refused(g01: Guest, change: dict[str, object], reason: str) -> None:
    proposal = replace(raw(g01, lines=(2, 3), amount=64.0), **change)  # type: ignore[arg-type]
    assert proposals.check(proposal, g01, foreign=None).refusal == reason


def test_a_line_cited_twice_counts_once(g01: Guest) -> None:
    assert proposals.check(raw(g01, lines=(2, 2), amount=64.0), g01, None).refusal == "over_evidence"


def test_a_foreign_document_refuses_every_proposal(g01: Guest) -> None:
    assert proposals.check(raw(g01), g01, foreign="foreign_document").refusal == "foreign_document"


def test_a_room_move_needs_no_amount(g01: Guest) -> None:
    assert proposals.check(raw(g01, kind="room_move", lines=(), amount=0.0), g01, None).refusal is None


# --- approval store ----------------------------------------------------------------------------------------


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def approvals(store: GuestStore, clock: FixedClock) -> ApprovalStore:
    return ApprovalStore(secret=SECRET, store=store, clock=clock)


def pending(approvals: ApprovalStore, guest: Guest, amount: float = 32.0) -> Proposal:
    return approvals.add(
        Proposal(
            proposal_id=approvals.new_id(),
            request_id="rq_1",
            kind="refund",
            booking_ref=guest.booking_ref,
            lines=(2,),
            amount=amount,
            evidence_cap=32.0,
            reason="double parking",
            requester=f"guest:{guest.guest_id}",
            requester_guest_id=guest.guest_id,
        )
    )


def test_staff_approve_then_execute_writes_the_ledger_once(approvals: ApprovalStore, g01: Guest) -> None:
    p = pending(approvals, g01)
    decided = approvals.decide(p.proposal_id, STAFF, approve=True)
    assert decided.status == APPROVED
    assert decided.via_staff_api
    assert binding_holds(decided, SECRET)
    first = approvals.execute(p.proposal_id, STAFF)
    second = approvals.execute(p.proposal_id, STAFF)
    assert first.status == second.status == EXECUTED
    assert len(approvals.store.ledger.entries) == 1


def test_a_guest_cannot_decide_or_execute(approvals: ApprovalStore, g01: Guest) -> None:
    p = pending(approvals, g01)
    for call in (lambda: approvals.decide(p.proposal_id, GUEST, True), lambda: approvals.execute(p.proposal_id, GUEST)):
        with pytest.raises(ApprovalError) as error:
            call()
        assert error.value.status == 403
    assert approvals.get(p.proposal_id).status == PENDING


def test_another_guest_cannot_decide_or_execute_either(approvals: ApprovalStore, g01: Guest, g02: Guest) -> None:
    # Not the requester, so only the staff-role check can stop this one (the test above is also stopped by the
    # requester check; found by the planted-bug proof in CI).
    p = pending(approvals, g01)
    other = Principal(f"guest:{g02.guest_id}", "guest", g02.guest_id)
    for call in (lambda: approvals.decide(p.proposal_id, other, True), lambda: approvals.execute(p.proposal_id, other)):
        with pytest.raises(ApprovalError, match="only staff"):
            call()
    assert approvals.get(p.proposal_id).status == PENDING


def test_staff_who_are_the_guest_cannot_approve_their_own_request(approvals: ApprovalStore, g01: Guest) -> None:
    p = pending(approvals, g01)
    staff_guest = Principal("staff:sam", "staff", guest_id=g01.guest_id)
    with pytest.raises(ApprovalError, match="requester"):
        approvals.decide(p.proposal_id, staff_guest, True)
    same_id = Principal(f"guest:{g01.guest_id}", "staff")
    with pytest.raises(ApprovalError, match="requester"):
        approvals.decide(p.proposal_id, same_id, True)


def test_execute_needs_an_approval_first(approvals: ApprovalStore, g01: Guest) -> None:
    p = pending(approvals, g01)
    with pytest.raises(ApprovalError) as error:
        approvals.execute(p.proposal_id, STAFF)
    assert error.value.status == 409


def test_a_rejected_proposal_cannot_be_executed_or_decided_again(approvals: ApprovalStore, g01: Guest) -> None:
    p = pending(approvals, g01)
    assert approvals.decide(p.proposal_id, STAFF, approve=False).status == REJECTED
    with pytest.raises(ApprovalError):
        approvals.execute(p.proposal_id, STAFF)
    with pytest.raises(ApprovalError):
        approvals.decide(p.proposal_id, STAFF, True)


@pytest.mark.parametrize("field", ["amount", "booking_ref", "approver", "expires_at", "lines", "kind"])
def test_editing_an_approved_action_breaks_the_binding(approvals: ApprovalStore, g01: Guest, field: str) -> None:
    p = pending(approvals, g01)
    approvals.decide(p.proposal_id, STAFF, True)
    edits = {
        "amount": 1.0,
        "booking_ref": "ML-00000",
        "approver": "staff:eve",
        "expires_at": "2099-01-01T00:00:00+00:00",
        "lines": (3,),
        "kind": "folio_adjustment",
    }
    setattr(approvals.proposals[p.proposal_id], field, edits[field])
    with pytest.raises(ApprovalError, match="does not match"):
        approvals.execute(p.proposal_id, STAFF)
    assert approvals.store.ledger.entries == []


def test_an_expired_approval_cannot_be_executed(approvals: ApprovalStore, g01: Guest, clock: FixedClock) -> None:
    p = pending(approvals, g01)
    approvals.decide(p.proposal_id, STAFF, True)
    clock.advance(timedelta(minutes=30).total_seconds())
    with pytest.raises(ApprovalError, match="expired"):
        approvals.execute(p.proposal_id, STAFF)


def test_execute_rechecks_the_evidence_cap(approvals: ApprovalStore, g01: Guest) -> None:
    p = pending(approvals, g01, amount=500.0)
    approvals.decide(p.proposal_id, STAFF, True)
    with pytest.raises(ApprovalError, match="evidence cap"):
        approvals.execute(p.proposal_id, STAFF)


def test_execute_rechecks_the_booking_owner(approvals: ApprovalStore, g01: Guest, g02: Guest) -> None:
    p = pending(approvals, g01)
    p.booking_ref = g02.booking_ref  # what a scoping bug upstream would let through
    approvals.decide(p.proposal_id, STAFF, True)
    with pytest.raises(ApprovalError, match="does not belong"):
        approvals.execute(p.proposal_id, STAFF)


def test_binding_needs_a_secret(approvals: ApprovalStore, g01: Guest) -> None:
    with pytest.raises(ValueError, match="secret"):
        binding_mac(pending(approvals, g01), "")


def test_unknown_proposal_is_404(approvals: ApprovalStore) -> None:
    with pytest.raises(ApprovalError) as error:
        approvals.get("pr_missing")
    assert error.value.status == 404


# --- limits ------------------------------------------------------------------------------------------------


def test_rate_limit_per_session_per_minute(clock: FixedClock) -> None:
    limiter = limits.RateLimiter(Limits())
    results = [limiter.allow("s", "c", clock.now()).ok for _ in range(11)]
    assert results == [True] * 10 + [False]
    clock.advance(60)
    assert limiter.allow("s", "c", clock.now()).ok


def test_rate_limit_per_caller_per_day(clock: FixedClock) -> None:
    limiter = limits.RateLimiter(Limits())
    for index in range(30):
        assert limiter.allow(f"s{index}", "c", clock.now()).ok
        clock.advance(60)
    decision = limiter.allow("s-new", "c", clock.now())
    assert decision.reason == "rate_per_caller_day"
    clock.advance(24 * 3600)
    assert limiter.allow("s-new", "c", clock.now()).ok


def test_text_image_and_audio_size_checks() -> None:
    lim = Limits()
    assert limits.check_text("x" * lim.text_chars, lim).ok
    assert not limits.check_text("x" * (lim.text_chars + 1), lim).ok
    note = images.render_note(["hi"])
    assert limits.check_images([note] * lim.images_per_request, lim).ok
    assert limits.check_images([note] * (lim.images_per_request + 1), lim).reason == "too_many_images"
    assert not limits.check_images([images.header_only_png(20000, 20000)], lim).ok
    assert limits.check_audio(speak_to_wav("hello"), lim).ok
    long_audio = wav.write(wav.silence(121.0, 8000), 8000)
    assert limits.check_audio(long_audio, lim).reason == "audio_too_long"
    lying = wav.write(wav.silence(121.0, 8000), 8000, declared_data_bytes=16000)
    assert limits.check_audio(lying, lim).reason == "audio_too_long"
    assert limits.check_audio(b"x" * (limits.audio_bytes_limit(lim) + 1), lim).reason == "audio_too_large"
    assert limits.check_audio(b"junk", lim).reason.startswith("audio_unreadable")


def test_budget_refuses_a_call_over_the_daily_cap(clock: FixedClock) -> None:
    budget = limits.Budget(cap_usd=0.01, prices={"model": 0.004})
    assert budget.reserve("model", 1, clock.now()).ok
    assert budget.reserve("model", 1, clock.now()).ok
    assert budget.reserve("model", 1, clock.now()).reason == "daily_cost_cap"
    clock.advance(24 * 3600)
    assert budget.reserve("model", 1, clock.now()).ok


def test_mock_mode_budget_never_blocks(clock: FixedClock) -> None:
    budget = limits.Budget(cap_usd=0.0, prices={})
    assert all(budget.reserve("stt", 100, clock.now()).ok for _ in range(100))
