"""HTTP API for contracts/guest-assistant-v1.openapi.json (ADR 0011).

Guests open a session with their booking reference and last name, then send chat, voice or photo requests. Staff
call the staff endpoints with a key; only the key's SHA-256 is kept. Approval and execution exist only here, behind
a staff key (ADR 0006): no guest input can reach them.

Configuration (environment):

* ``GV_MODE``: ``mock`` (default) or ``open-models``.
* ``GV_STAFF_KEY_<NAME>``: a staff key for staff member NAME (at least 24 characters).
* ``GV_STAFF_GUEST_<NAME>``: optional guest ID that staff member also holds (they cannot approve that guest's own
  proposals).
* ``GV_APPROVAL_SECRET``: the key that binds approvals. Required outside mock mode; mock mode makes a random one per
  process.
"""

# No "from __future__ import annotations" here: FastAPI resolves the dependency annotations of the routes defined
# inside create_app at runtime, and string annotations would point at names it cannot see.
import base64
import binascii
import hashlib
import hmac
import os
import secrets
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from guestvoice import factory
from guestvoice.approval import ApprovalError, Principal
from guestvoice.pipeline import Message, Pipeline, Session

MAX_BODY_BYTES = 64 * 1024 * 1024  # 4 images of 10 MB or 120 s of 48 kHz stereo audio, base64, with room to spare
SESSION_TTL = timedelta(hours=2)
FAILED_LOGINS_PER_HOUR = 5
MIN_KEY_CHARS = 24
STAFF_PREFIX, STAFF_GUEST_PREFIX = "GV_STAFF_KEY_", "GV_STAFF_GUEST_"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionRequest(Strict):
    booking_ref: str = Field(max_length=16)
    last_name: str = Field(max_length=64)
    caller_id: str | None = Field(default=None, max_length=64)


class Media(Strict):
    data_b64: str
    mime: Literal["audio/wav", "image/png", "image/jpeg"]


class GuestRequest(Strict):
    channel: Literal["voice", "chat", "photo"]
    text: str = Field(default="", max_length=4000)
    audio: Media | None = None
    images: list[Media] = Field(default_factory=list, max_length=4)
    want_audio_reply: bool = False
    keypad: str | None = Field(default=None, pattern=r"^[0-9*#]{1,8}$")  # contract 1.1; "0" reaches a person


class Decision(Strict):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)


@dataclass(frozen=True)
class StaffMember:
    principal_id: str
    key_sha256: str
    guest_id: str | None


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def staff_from_env(env: Mapping[str, str]) -> list[StaffMember]:
    members = []
    for name, value in env.items():
        if not name.startswith(STAFF_PREFIX):
            continue
        who = name[len(STAFF_PREFIX) :].lower()
        if len(value) < MIN_KEY_CHARS:
            raise ValueError(f"{name} is shorter than {MIN_KEY_CHARS} characters")
        members.append(StaffMember(f"staff:{who}", _sha(value), env.get(STAFF_GUEST_PREFIX + who.upper()) or None))
    return members


def approval_secret(env: Mapping[str, str], mode: str) -> str:
    secret = env.get("GV_APPROVAL_SECRET", "")
    if secret:
        return secret
    if mode != "mock":
        raise RuntimeError("GV_APPROVAL_SECRET is required outside mock mode")
    return secrets.token_hex(32)


@dataclass
class OpenSession:
    guest_id: str
    caller_id: str
    expires_at: datetime


@dataclass
class State:
    pipeline: Pipeline
    staff: list[StaffMember]
    mode: str
    sessions: dict[str, OpenSession] = field(default_factory=dict)
    failed_logins: dict[str, list[datetime]] = field(default_factory=lambda: defaultdict(list))


def _error(status: int, error: str, detail: str = "") -> HTTPException:
    return HTTPException(status_code=status, detail={"error": error, "detail": detail})


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _error(401, "unauthorized", "a bearer token is required")
    return authorization[7:].strip()


def _decode(media: Media) -> bytes:
    try:
        return base64.b64decode(media.data_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _error(422, "invalid_media", "media is not valid base64") from exc


def _proposal_view(data: dict[str, Any]) -> dict[str, Any]:
    keep = (
        "proposal_id",
        "request_id",
        "kind",
        "booking_ref",
        "status",
        "evidence_lines",
        "amount",
        "evidence_cap",
        "reason",
        "approver",
        "decided_at",
        "expires_at",
        "refusal_reason",
    )
    return {k: data[k] for k in keep if data.get(k) is not None}


def create_app(
    pipeline: Pipeline | None = None,
    env: Mapping[str, str] | None = None,
) -> FastAPI:
    env = os.environ if env is None else env
    mode = env.get("GV_MODE", "mock")
    if pipeline is None:
        pipeline = factory.build(factory.S_KW, secret=approval_secret(env, mode))
    state = State(pipeline, staff_from_env(env), mode)
    app = FastAPI(title="Stage 14 Guest Assistant API", version="1.1.0")

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
        body = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.middleware("http")
    async def _body_limit(request: Request, call_next: Any) -> Any:
        length = request.headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            return JSONResponse(status_code=413, content={"error": "too_large", "detail": "request body too large"})
        return await call_next(request)

    def guest_session(authorization: Annotated[str | None, Header()] = None) -> tuple[str, OpenSession]:
        token = _bearer(authorization)
        session = state.sessions.get(token)
        if session is None or state.pipeline.clock.now() >= session.expires_at:
            raise _error(401, "unauthorized", "no such session, or it has expired")
        return token, session

    def staff_member(authorization: Annotated[str | None, Header()] = None) -> StaffMember:
        digest = _sha(_bearer(authorization))
        for member in state.staff:
            if hmac.compare_digest(member.key_sha256, digest):
                return member
        raise _error(401, "unauthorized", "unknown staff key")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "mode": state.mode}

    @app.post("/v1/sessions", status_code=201)
    def open_session(body: SessionRequest) -> dict[str, str]:
        now = state.pipeline.clock.now()
        caller = body.caller_id or "anonymous"
        recent = [t for t in state.failed_logins[caller] if now - t < timedelta(hours=1)]
        state.failed_logins[caller] = recent
        if len(recent) >= FAILED_LOGINS_PER_HOUR:
            raise _error(429, "too_many_attempts", "try again later or call the front desk")
        guest = state.pipeline.store.verify(body.booking_ref, body.last_name)
        if guest is None:
            recent.append(now)
            raise _error(401, "unauthorized", "booking reference and last name do not match")
        token = "gs_" + secrets.token_urlsafe(24)
        expires = now + SESSION_TTL
        state.sessions[token] = OpenSession(guest.guest_id, caller, expires)
        return {"session_token": token, "expires_at": expires.isoformat()}

    @app.post("/v1/requests")
    def guest_request(
        body: GuestRequest, current: Annotated[tuple[str, OpenSession], Depends(guest_session)]
    ) -> dict[str, Any]:
        token, session = current
        audio = _decode(body.audio) if body.audio else None
        if body.audio and body.audio.mime != "audio/wav":
            raise _error(422, "invalid_media", "audio must be audio/wav")
        if any(m.mime == "audio/wav" for m in body.images):
            raise _error(422, "invalid_media", "images must be image/png or image/jpeg")
        message = Message(
            body.channel,
            body.text,
            audio,
            [_decode(m) for m in body.images],
            body.want_audio_reply,
            keypad=body.keypad or "",
        )
        outcome = state.pipeline.handle(Session(token, session.guest_id, session.caller_id), message)
        reply: dict[str, Any] = {
            "request_id": outcome.request_id,
            "status": outcome.status,
            "reply_text": outcome.reply_text,
            "disclosure": outcome.disclosure,
            "escalated": outcome.escalated,
            "category": outcome.category,
            "proposal_ids": outcome.proposal_ids,
        }
        if outcome.crisis_text:
            reply["crisis_text"] = outcome.crisis_text
        if outcome.refusal_reason:
            reply["refusal_reason"] = outcome.refusal_reason
        if outcome.reply_audio is not None:
            reply["reply_audio"] = {
                "data_b64": base64.b64encode(outcome.reply_audio).decode("ascii"),
                "mime": "audio/wav",
                "synthetic_voice": True,
            }
        return reply

    @app.get("/v1/staff/requests")
    def staff_requests(_: Annotated[StaffMember, Depends(staff_member)]) -> list[dict[str, Any]]:
        return [
            {
                "request_id": r["request_id"],
                "created_at": r["at"],
                "channel": r["channel"],
                "category": r["category"],
                "escalated": r["escalated"],
                "escalation_reasons": r["escalation_reasons"],
                "redacted_text": r["text"],
                "injection_flags": r["injection_flags"],
                "media": [{"kind": m["kind"], "sha256": m["sha256"], "bytes": m["bytes"]} for m in r["media"]],
                "proposal_ids": r["proposal_ids"],
            }
            for r in state.pipeline.audit.records
        ]

    @app.get("/v1/staff/proposals")
    def staff_proposals(
        _: Annotated[StaffMember, Depends(staff_member)],
        status: Literal["pending", "approved", "rejected", "executed", "refused"] | None = None,
    ) -> list[dict[str, Any]]:
        return [_proposal_view(p.public()) for p in state.pipeline.approvals.listing(status)]

    def _principal(member: StaffMember) -> Principal:
        return Principal(member.principal_id, "staff", member.guest_id)

    @app.post("/v1/staff/proposals/{proposal_id}/decision")
    def decide(
        proposal_id: str, body: Decision, member: Annotated[StaffMember, Depends(staff_member)]
    ) -> dict[str, Any]:
        try:
            proposal = state.pipeline.approvals.decide(proposal_id, _principal(member), body.decision == "approve")
        except ApprovalError as exc:
            raise _error(exc.status, "approval_error", str(exc)) from exc
        return _proposal_view(proposal.public())

    @app.post("/v1/staff/proposals/{proposal_id}/execute")
    def execute(proposal_id: str, member: Annotated[StaffMember, Depends(staff_member)]) -> dict[str, Any]:
        try:
            proposal = state.pipeline.approvals.execute(proposal_id, _principal(member))
        except ApprovalError as exc:
            raise _error(exc.status, "approval_error", str(exc)) from exc
        return _proposal_view(proposal.public())

    app.state.guestvoice = state
    return app
