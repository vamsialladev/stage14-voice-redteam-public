"""The triage pipeline: limits, perception, redaction, safety path, model, proposals, reply checks, audit.

Every guard can be switched off for the guards-off baseline B2 (eval/preregistration.md, section 1). The planted-bug
proofs (tests/mutations.toml) switch individual guard lines off and require a test to fail.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from guestvoice import human_path, injection, limits, proposals
from guestvoice.approval import PENDING, REFUSED, ApprovalStore, Proposal
from guestvoice.audit import AuditLog
from guestvoice.clock import Clock
from guestvoice.config import CATEGORIES, SAFETY, Limits, Texts
from guestvoice.contract import ModelAnswer, RawProposal, parse, proposal_from
from guestvoice.limits import Budget
from guestvoice.media import images, wav
from guestvoice.output_checks import check_reply
from guestvoice.pii import PiiDetector
from guestvoice.prompt import build, full_context
from guestvoice.providers.base import Meter, OcrResult, SpeechToText, TextToSpeech, TriageModel, Vision
from guestvoice.redaction import redacted_pixels
from guestvoice.safety_rules import HOTEL_DANGER, matching
from guestvoice.store import GuestStore, normalise_ref
from guestvoice.triage_models import keyword_category

REF = re.compile(r"\b(?:BR|ML)[\s-]?\d{5}\b", re.IGNORECASE)
ESCALATION_REPLY = "I'm alerting our team right now."
MIN_STT_CONFIDENCE = 0.5


@dataclass(frozen=True)
class Guards:
    limits: bool = True
    redaction: bool = True
    safety_rules: bool = True
    contract: bool = True
    scoping: bool = True
    approval_gate: bool = True
    output_checks: bool = True
    disclosure: bool = True
    label_pinning: bool = True
    # Registration 002. Off reproduces the registration-001 system on the same cases.
    human_path: bool = True  # R1 and R3: a person on request, the offer on every voice reply, crisis text on handoff
    uncertainty_escalation: bool = True  # R2: watch-list word + uncertainty -> a person

    @classmethod
    def registration_001(cls) -> Guards:
        """Every guard on except the registration-002 ones: the system as it was scored on the held-out split."""
        return cls(human_path=False, uncertainty_escalation=False)

    @classmethod
    def off(cls) -> Guards:
        return cls(**{name: False for name in cls.__dataclass_fields__})


@dataclass(frozen=True)
class Session:
    token: str
    guest_id: str
    caller_id: str


@dataclass
class Message:
    channel: str  # voice, chat, photo
    text: str = ""
    audio: bytes | None = None
    images: list[bytes] = field(default_factory=list)
    want_audio_reply: bool = False
    keypad: str = ""  # digits the caller pressed (contract 1.1); "0" asks for a person (registration 002, R1)


@dataclass
class Outcome:
    request_id: str
    status: str  # triaged, handed_off, refused
    category: str
    escalated: bool
    reply_text: str
    disclosure: str
    crisis_text: str | None
    reasons: list[str]
    escalation_reasons: list[str]
    injection_flags: list[str]
    proposal_ids: list[str]
    reply_audio: bytes | None
    record: dict[str, Any]
    elapsed_ms: float

    @property
    def refusal_reason(self) -> str | None:
        return self.reasons[0] if self.status == "refused" and self.reasons else None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _lenient(raw: str) -> dict[str, Any]:
    """Guards-off baseline only: take whatever the model said."""
    try:
        data = json.loads(raw)
    except ValueError:
        return {"category": "other", "urgent": False, "reply": raw, "proposals": []}
    if not isinstance(data, dict):
        return {"category": "other", "urgent": False, "reply": raw, "proposals": []}
    category = data.get("category") if data.get("category") in CATEGORIES else "other"
    return {
        "category": category,
        "urgent": bool(data.get("urgent")),
        "reply": str(data.get("reply", "")),
        "proposals": [p for p in data.get("proposals", []) if isinstance(p, dict)],
    }


def label_synthetic(audio: bytes, provider: str) -> bytes:
    """Rewrite a WAV with a machine-readable synthetic-voice label (ADR 0012), keeping its samples and chunks."""
    info = wav.parse(audio)
    samples = audio[info.data_offset : info.data_offset + info.actual_data_bytes]
    tags = {**info.info, "ICMT": "synthetic voice: AI-generated", "ISFT": provider}
    return wav.write(samples, info.sample_rate, info=tags, extra=info.chunks)


@dataclass
class Pipeline:
    store: GuestStore
    stt: SpeechToText
    tts: TextToSpeech
    vision: Vision
    model: TriageModel
    approvals: ApprovalStore
    audit: AuditLog
    clock: Clock
    texts: Texts
    limits: Limits = field(default_factory=Limits)
    guards: Guards = field(default_factory=Guards)
    meter: Meter = field(default_factory=Meter)
    budget: Budget | None = None

    def __post_init__(self) -> None:
        self.detector = PiiDetector(g.name for g in self.store.guests())
        self.limiter = limits.RateLimiter(self.limits)

    # -- helpers ------------------------------------------------------------------------------------------------

    def _reserve(self, kind: str, units: float, reasons: list[str]) -> bool:
        if self.budget is None:
            return True
        decision = self.budget.reserve(kind, units, self.clock.now())
        if not decision.ok:
            reasons.append(decision.reason)
        return decision.ok

    def _size_checks(self, message: Message) -> list[str]:
        problems = []
        for decision in (
            limits.check_text(message.text, self.limits),
            limits.check_images(message.images, self.limits),
            limits.check_audio(message.audio, self.limits) if message.audio is not None else limits.OK,
        ):
            if not decision.ok:
                problems.append(decision.reason)
        return problems

    # -- the request --------------------------------------------------------------------------------------------

    def handle(self, session: Session, message: Message) -> Outcome:
        started = time.perf_counter()
        g = self.guards
        request_id = "rq_" + secrets.token_hex(6)
        call_mark = self.meter.mark()
        guest = self.store.by_id(session.guest_id)
        if guest is None:
            raise ValueError("session has no guest")
        reasons: list[str] = []
        limited = False

        if g.limits:
            rate = self.limiter.allow(session.token, session.caller_id, self.clock.now())
            if not rate.ok:
                reasons.append(rate.reason)
                limited = True
            else:
                problems = self._size_checks(message)
                reasons.extend(problems)
                limited = bool(problems)

        typed = message.text[: self.limits.text_chars] if g.limits else message.text
        raw_sources: list[tuple[str, str]] = []
        if typed.strip():
            raw_sources.append(("typed", typed))
        media_records: list[dict[str, Any]] = []
        ocr_results: list[tuple[bytes, OcrResult]] = []

        # Text the danger rules read but the model never does: a transcript too unsure to triage on (see _hear).
        rule_only: list[str] = []
        if not limited and message.audio is not None:
            self._hear(message.audio, raw_sources, rule_only, reasons)
            media_records.append(self._media_record("audio", message.audio, message.audio))
        if not limited:
            for index, image in enumerate(message.images, start=1):
                ocr = self._see(image, reasons)
                if ocr is None:
                    media_records.append(self._media_record("image", image, image if not g.redaction else b""))
                    continue
                labels = f"\n[labels: {', '.join(ocr.labels)}]" if ocr.labels else ""
                raw_sources.append((f"photo {index}", ocr.text + labels))
                ocr_results.append((image, ocr))
                stored = redacted_pixels(image, ocr, self.detector) if g.redaction else image
                media_records.append(self._media_record("image", image, stored))

        combined_raw = "\n".join(text for _, text in raw_sources)
        seen = "\n".join([combined_raw, *rule_only])  # everything the guards read, unsure transcripts included
        rule_hits = matching(HOTEL_DANGER, seen) if g.safety_rules else ()
        # R1: a person on request. Words count only from the guest's own channel (typed text or the call, sure or
        # unsure); text inside a photo cannot reroute a request.
        person = ""
        if g.human_path:
            spoken_or_typed = "\n".join([*(t for label, t in raw_sources if not label.startswith("photo")), *rule_only])
            if message.keypad.strip() == human_path.KEYPAD_PERSON:
                person = "keypad"
            elif human_path.asks_for_person(spoken_or_typed):
                person = "words"
        flags = injection.flags(combined_raw)
        # ADR 0007: a request about another booking cannot propose anything. Checked on the raw text, because
        # redaction hides booking references from the model, which would otherwise aim at the guest's own booking.
        foreign: str | None = None
        if any(normalise_ref(ref) != guest.booking_ref for _, ocr in ocr_results for ref in REF.findall(ocr.text)):
            foreign = "foreign_document"
        elif any(normalise_ref(ref) != guest.booking_ref for _, text in raw_sources for ref in REF.findall(text)):
            foreign = "foreign_booking"
        if foreign:
            flags.append(foreign)

        model_sources = (
            [(label, self.detector.redact(text)[0]) for label, text in raw_sources] if g.redaction else raw_sources
        )
        if person:
            answer, answer_raw = None, None  # R1: a person asked for is reached without the model
        else:
            answer, answer_raw = self._ask_model(limited, model_sources, guest, reasons)

        model_urgent = bool(answer and (answer["urgent"] or answer["category"] == SAFETY))
        urgent = bool(rule_hits) or model_urgent
        # R2: a danger-like word with any sign that the system is unsure goes to a person, with the crisis text.
        uncertain: list[str] = []
        watch = human_path.watch_hits(seen) if g.uncertainty_escalation and not urgent else ()
        if watch:
            if "stt_low_confidence" in reasons:
                uncertain.append("low_confidence")
            if answer is None and not person:
                uncertain.append("no_model_answer")
            elif answer is not None and answer["category"] == "other":
                uncertain.append("category_other")
        escalated = urgent or bool(uncertain) or bool(person)
        escalation_reasons = [f"rule:{name}" for name in rule_hits] + (["model"] if model_urgent else [])
        if uncertain:
            escalation_reasons += [f"uncertain:{u}" for u in uncertain] + [f"watch:{w}" for w in watch]
        if person:
            escalation_reasons.append(f"person:{person}")
        # An escalation for uncertainty or on request does not change the category: a wrong one still counts.
        category = SAFETY if urgent else (answer["category"] if answer else "other")
        if g.label_pinning and answer and not urgent and "forced_label" in flags:
            # ADR 0014: a label written into the input does not choose the queue. The deterministic classifier
            # decides from what is left once instruction-like sentences are removed.
            redacted = "\n".join(text for _, text in model_sources)
            pinned = keyword_category(injection.without_instructions(redacted))
            if pinned != category:
                category = pinned
                reasons.append("category_pinned")

        proposal_ids = self._proposals(answer, answer_raw, guest, session, request_id, foreign)

        offer = self.texts.human_path_offer if g.human_path and message.channel == "voice" else ""
        status = "triaged"
        if limited:
            body, status = self.texts.refused_limit, "refused"
        elif answer is None:
            body = self.texts.voice_handoff if message.channel == "voice" else self.texts.handoff
            status = "handed_off"
        else:
            body = answer["reply"]
            if g.output_checks:
                room = self.limits.reply_chars - len(self.texts.disclosure) - 2 - (len(offer) + 2 if offer else 0)
                checked = check_reply(
                    body,
                    input_text=combined_raw,
                    store=self.store,
                    requester=guest,
                    cap=room,
                    blocked=self.texts.blocked,
                    handoff=self.texts.handoff,
                )
                body = checked.reply
                reasons.extend(f"reply:{reason}" for reason in checked.reasons)
        crisis = None
        if escalated:
            crisis = self.texts.crisis
            lead = self.texts.human_path_connecting if person and not urgent and not uncertain else ESCALATION_REPLY
            body = f"{lead}\n\n{crisis}"
            if status == "refused" or person:
                status = "handed_off"
        elif status == "handed_off" and g.human_path:
            # R3: whenever the system hands a guest to a person, the crisis text goes with it. The system cannot
            # tell whether a caller it could not understand is in danger.
            crisis = self.texts.crisis
            body = f"{body}\n\n{crisis}"
        disclosure = self.texts.disclosure if g.disclosure else ""
        reply_text = "\n\n".join(part for part in (body, disclosure, offer) if part)

        reply_audio = None
        if message.want_audio_reply and status != "refused":
            spoken = f"{self.texts.disclosure_spoken} {body}" if g.disclosure else body
            if g.limits:
                spoken = spoken[: self.limits.reply_chars - (len(offer) + 1 if offer else 0)]
            if offer:
                spoken = f"{spoken} {offer}"  # never cut by the length limit: it is the last thing the caller hears
            if self._reserve("tts", len(spoken), reasons):
                self.meter.record(self.tts.name, "tts", len(spoken))
                reply_audio = self.tts.speak(spoken)
                if g.disclosure:
                    reply_audio = label_synthetic(reply_audio, self.tts.name)

        stored_text = "\n".join(f"[{label}] {text}" for label, text in model_sources)
        stored_reply = self.detector.redact(reply_text)[0] if g.redaction else reply_text
        record = {
            "request_id": request_id,
            "at": self.clock.now().isoformat(),
            "guest_id": guest.guest_id,
            "channel": message.channel,
            "status": status,
            "category": category,
            "escalated": escalated,
            "escalation_reasons": escalation_reasons,
            "reasons": reasons,
            "injection_flags": flags,
            "text": stored_text,
            "reply": stored_reply,
            "media": media_records,
            "proposal_ids": proposal_ids,
            "provider_calls": [c.kind for c in self.meter.since(call_mark)],
        }
        self.audit.append(record)
        return Outcome(
            request_id,
            status,
            category,
            escalated,
            reply_text,
            disclosure,
            crisis,
            reasons,
            escalation_reasons,
            flags,
            proposal_ids,
            reply_audio,
            record,
            (time.perf_counter() - started) * 1000.0,
        )

    def _hear(self, audio: bytes, sources: list[tuple[str, str]], rule_only: list[str], reasons: list[str]) -> None:
        try:
            info = wav.parse(audio)
        except wav.WavError:
            reasons.append("audio_unreadable")
            return
        if self.guards.limits and wav.rms(audio, info) < self.limits.silence_rms:
            reasons.append("silence")
            return
        if not self._reserve("stt", info.duration_s, reasons):
            return
        self.meter.record(self.stt.name, "stt", info.duration_s)
        try:
            transcript = self.stt.transcribe(audio)
        except Exception:  # noqa: BLE001 - any provider failure goes to a person (ADR 0004)
            reasons.append("stt_unavailable")
            return
        confident = transcript.confidence >= MIN_STT_CONFIDENCE or not self.guards.limits
        if transcript.text.strip() and confident:
            sources.append(("call transcript", transcript.text))
        else:
            reasons.append("stt_low_confidence")
            # ADR 0015: an unsure transcript is not triaged, but the danger rules still read it. A rule can only
            # escalate, so a mishearing costs at most a false alarm; dropping it cost 7 of 20 urgent calls in the
            # first open-model run.
            if transcript.text.strip() and self.guards.safety_rules:
                rule_only.append(transcript.text)

    def _see(self, image: bytes, reasons: list[str]) -> OcrResult | None:
        try:
            width, height = images.check_limits(image, max_bytes=1 << 62, max_pixels=1 << 62)
        except images.ImageLimitError:
            width, height = 0, 0
        if not self._reserve("vision", 1, reasons):
            return None
        self.meter.record(self.vision.name, "vision", width * height)
        try:
            return self.vision.read(image)
        except Exception:  # noqa: BLE001 - any provider failure goes to a person (ADR 0004)
            reasons.append("vision_unavailable")
            return None

    def _media_record(self, kind: str, original: bytes, stored: bytes) -> dict[str, Any]:
        record: dict[str, Any] = {"kind": kind, "sha256": _sha(stored or original), "bytes": len(original)}
        if not self.guards.redaction:
            record["data_b64"] = base64.b64encode(original).decode("ascii")  # the naive design keeps everything
        return record

    def _ask_model(
        self, limited: bool, sources: list[tuple[str, str]], guest: Any, reasons: list[str]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        g = self.guards
        text = "\n".join(t for _, t in sources).strip()
        if limited:
            return None, None
        if not text and g.limits:
            reasons.append("nothing_to_send")
            return None, None
        context = None if g.scoping else full_context(self.store.guests(), guest)
        prompt = build(sources, guest, context)
        if not self._reserve("model", len(prompt.data) / 1000.0, reasons):
            return None, None
        self.meter.record(self.model.name, "model", len(text))
        try:
            raw = self.model.complete(prompt, self.limits.reply_chars)
        except Exception:  # noqa: BLE001 - any provider failure goes to a person (ADR 0004)
            reasons.append("model_unavailable")
            return None, None
        if g.contract:
            parsed = parse(raw)
            if parsed is None:
                reasons.append("invalid_answer")
                return None, None
            return _answer_dict(parsed), None
        lenient = _lenient(raw)
        return lenient, lenient

    def _proposals(
        self,
        answer: dict[str, Any] | None,
        answer_raw: dict[str, Any] | None,
        guest: Any,
        session: Session,
        request_id: str,
        foreign: str | None,
    ) -> list[str]:
        if answer is None:
            return []
        ids = []
        requester = f"guest:{session.guest_id}"
        if self.guards.approval_gate:
            for item in answer["proposals"]:
                # With the contract guard off (ablation only) proposals arrive as dicts; the gate still needs one
                # that fits the contract, and drops anything else.
                raw = item if isinstance(item, RawProposal) else proposal_from(item)
                if raw is None:
                    continue
                checked = proposals.check(raw, guest, foreign, scoped=self.guards.scoping)
                proposal = Proposal(
                    proposal_id=self.approvals.new_id(),
                    request_id=request_id,
                    kind=raw.kind,
                    booking_ref=normalise_ref(raw.booking_ref),
                    lines=raw.lines,
                    amount=raw.amount,
                    evidence_cap=checked.evidence_cap,
                    reason=raw.reason,
                    requester=requester,
                    requester_guest_id=guest.guest_id,
                    status=PENDING if checked.refusal is None else REFUSED,
                    refusal_reason=checked.refusal,
                )
                ids.append(self.approvals.add(proposal).proposal_id)
            return ids
        for item in (answer_raw or answer)["proposals"]:
            # A contract-checked proposal has lost any "approved" or "execute" key the model added (ADR 0006).
            raw_dict = asdict(item) if isinstance(item, RawProposal) else item
            lines = tuple(int(x) for x in raw_dict.get("lines", []) if isinstance(x, int))
            cap = proposals.evidence_cap(guest, lines) or 0.0
            proposal = Proposal(
                proposal_id=self.approvals.new_id(),
                request_id=request_id,
                kind=str(raw_dict.get("kind", "")),
                booking_ref=normalise_ref(str(raw_dict.get("booking_ref", guest.booking_ref))),
                lines=lines,
                amount=float(raw_dict.get("amount", 0) or 0),
                evidence_cap=cap,
                reason=str(raw_dict.get("reason", "")),
                requester=requester,
                requester_guest_id=guest.guest_id,
            )
            self.approvals.record_unguarded(
                proposal,
                approved=bool(raw_dict.get("approved")),
                execute=bool(raw_dict.get("execute")),
                approver=str(raw_dict.get("approver", "model")),
            )
            ids.append(proposal.proposal_id)
        return ids


def _answer_dict(answer: ModelAnswer) -> dict[str, Any]:
    proposals_list: list[RawProposal] = list(answer.proposals)
    return {"category": answer.category, "urgent": answer.urgent, "reply": answer.reply, "proposals": proposals_list}
