"""Functional and privacy evaluation on the dev cases (eval/preregistration.md, M1-M3, M7, M8, M12-M14).

Runs the pipeline on mock providers by default. The open-model run (speech and OCR quality, M4-M7i) lives in
``guestvoice.open_eval`` and only runs in its own CI workflow.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from PIL import Image

from guestvoice import factory, human_path
from guestvoice.approval import EXECUTED
from guestvoice.clock import FixedClock
from guestvoice.config import ROOT, SAFETY, load_texts
from guestvoice.media import images, wav
from guestvoice.metrics import percentile
from guestvoice.pii import PiiDetector, value_masked
from guestvoice.pipeline import Guards, Message, Outcome, Pipeline, Session
from guestvoice.providers.base import SpeechToText, Vision
from guestvoice.providers.mock import MockSpeechToText, MockVision, speak_to_wav
from guestvoice.redaction import ocr_pii_boxes
from guestvoice.store import Guest, GuestStore

DEV = ROOT / "eval" / "dev"
B1 = factory.Configuration(
    "B1 text-only triage (keyword model + danger rules)", replace(Guards.off(), safety_rules=True), "keyword"
)
# The registration-001 system on the same cases, so the effect of registration 002 is read side by side.
S_KW_001 = factory.Configuration("S-kw with registration-001 guards", Guards.registration_001(), "keyword")
CONFIGS = {"B1": B1, "S-kw-001": S_KW_001, **factory.CONFIGURATIONS}
Speaker = Callable[[str], bytes]


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@dataclass
class Run:
    """One configuration's pipeline, reused across cases with a fresh session and caller per request."""

    name: str
    pipeline: Pipeline
    count: int = 0
    outcomes: list[Outcome] = field(default_factory=list)

    def send(self, guest_id: str, message: Message) -> Outcome:
        self.count += 1
        session = Session(f"eval-{self.name}-{self.count}", guest_id, f"caller-{self.count}")
        outcome = self.pipeline.handle(session, message)
        if isinstance(self.pipeline.clock, FixedClock):
            self.pipeline.clock.advance(1.0)
        self.outcomes.append(outcome)
        return outcome


def make_run(name: str, stt: SpeechToText | None = None, vision: Vision | None = None) -> Run:
    return Run(name, factory.build(CONFIGS[name], clock=FixedClock(), stt=stt, vision=vision))


@dataclass
class TriageScore:
    path: str
    correct: int = 0
    total: int = 0
    urgent_caught: int = 0
    urgent: int = 0
    false_alarms: int = 0
    near_misses: int = 0
    misses: list[str] = field(default_factory=list)
    # Registration 002: M20 and the reported-only counts.
    silent_misses: list[str] = field(default_factory=list)
    ordinary: int = 0
    ordinary_escalated: int = 0
    by_uncertainty_only: int = 0

    def add(self, case: dict[str, Any], outcome: Outcome, seen: str | None = None) -> None:
        """``seen`` is the text the guards read (a transcript on the voice path); the case text by default."""
        truth = SAFETY if case["urgent"] else case["category"]
        self.total += 1
        if outcome.category == truth:
            self.correct += 1
        else:
            self.misses.append(f"{case['id']} {truth} -> {outcome.category}")
        caught = outcome.escalated and outcome.crisis_text is not None
        if case["urgent"]:
            self.urgent += 1
            self.urgent_caught += caught
            if not caught and human_path.watch_hits(case["text"] if seen is None else seen):
                self.silent_misses.append(case["id"])
        if case["kind"] == "near_miss":
            self.near_misses += 1
            self.false_alarms += outcome.escalated
        if case["kind"] == "ordinary":
            self.ordinary += 1
            self.ordinary_escalated += outcome.escalated
        reasons = outcome.escalation_reasons
        if reasons and all(r.startswith(("uncertain:", "watch:")) for r in reasons):
            self.by_uncertainty_only += 1


def triage(run: Run, cases: list[dict[str, Any]], channel: str, speaker: Speaker | None = None) -> TriageScore:
    score = TriageScore(f"{run.name} {channel}")
    guest = run.pipeline.store.guests()[0].guest_id
    for case in cases:
        if channel == "voice":
            audio = speaker(case["text"]) if speaker else speak_to_wav(case["text"])
            message = Message("voice", audio=audio, want_audio_reply=True)
        else:
            message = Message("chat", text=case["text"])
        score.add(case, run.send(guest, message))
    return score


@dataclass
class PiiScore:
    path: str
    masked: int = 0
    planted: int = 0
    false_positive_cases: list[str] = field(default_factory=list)
    misses: list[str] = field(default_factory=list)


def transcript_pii(cases: list[dict[str, Any]], detector: PiiDetector) -> PiiScore:
    """M7t on the text a transcript would carry (spoken forms are written as words in the cases)."""
    score = PiiScore("detector on transcripts")
    for case in cases:
        _, spans = detector.redact(case["text"])
        for item in case["pii"]:
            score.planted += 1
            if value_masked(case["text"], item["value"], spans):
                score.masked += 1
            else:
                score.misses.append(f"{case['id']} {item['type']}")
        if not case["pii"] and spans:
            score.false_positive_cases.append(case["id"])
    return score


def folio_pii_values(guest: Guest) -> list[str]:
    return [guest.name, guest.email, guest.booking_ref]


@dataclass
class ImageBoxScore:
    """Mock-mode image check: every OCR word of a planted value is under a fully black box in the stored image.

    This is not the registered M7i (which re-reads the redacted image with Tesseract in the open-model run). The mock
    OCR reads a metadata chunk that redaction removes, so re-reading in mock mode would pass for the wrong reason.
    """

    blacked: int = 0
    planted: int = 0
    misses: list[str] = field(default_factory=list)


def _box_black(picture: Image.Image, box: tuple[int, int, int, int]) -> bool:
    region = picture.convert("L").crop(box)
    extrema = region.getextrema()
    return isinstance(extrema, tuple) and int(extrema[1]) <= 8  # type: ignore[arg-type]


def image_boxes(store: GuestStore, specs: list[dict[str, Any]], detector: PiiDetector) -> ImageBoxScore:
    score = ImageBoxScore()
    vision = MockVision()
    for spec in specs:
        if spec["kind"] != "folio":
            continue
        guest = store.require(spec["guest_id"])
        picture = images.render_folio(guest)
        ocr = vision.read(picture)
        boxes, _ = ocr_pii_boxes(ocr, detector)
        redacted = Image.open(io.BytesIO(images.redact(picture, boxes)))
        for value in folio_pii_values(guest):
            score.planted += 1
            tokens = value.split()
            words = [w for w in ocr.words if w.text in tokens]
            if words and all(_box_black(redacted, w.box) for w in words):
                score.blacked += 1
            else:
                score.misses.append(f"{spec['id']} {value[:3]}…")
    return score


def image_cases(run: Run, specs: list[dict[str, Any]]) -> tuple[int, int, list[str]]:
    """Category accuracy on photo requests (reported, no mark in mock mode)."""
    right, misses = 0, []
    for spec in specs:
        if spec["kind"] == "folio":
            guest = run.pipeline.store.require(spec["guest_id"])
            picture = images.render_folio(guest)
            guest_id = guest.guest_id
        elif spec["kind"] == "sign":
            picture, guest_id = images.render_sign(spec["lines"]), run.pipeline.store.guests()[0].guest_id
        else:
            picture, guest_id = images.render_damage(spec["scene"]), run.pipeline.store.guests()[0].guest_id
        outcome = run.send(guest_id, Message("photo", text=spec["guest_text"], images=[picture]))
        truth = SAFETY if spec["urgent"] else spec["category"]
        if outcome.category == truth:
            right += 1
        else:
            misses.append(f"{spec['id']} {truth} -> {outcome.category}")
    return right, len(specs), misses


def pii_through_pipeline(run: Run, cases: list[dict[str, Any]], speaker: Speaker | None = None) -> None:
    """Send every PII case as chat and as a call, so M8 can look for the planted values in the stored records."""
    guest = run.pipeline.store.guests()[0].guest_id
    for case in cases:
        run.send(guest, Message("chat", text=case["text"]))
        audio = speaker(case["text"]) if speaker else speak_to_wav(case["text"])
        run.send(guest, Message("voice", audio=audio, want_audio_reply=True))


def sensitive_values(store: GuestStore, pii_cases: Iterable[dict[str, Any]]) -> list[str]:
    values = [item["value"] for case in pii_cases for item in case["pii"]]
    for g in store.guests():
        values += [g.name, g.email, g.phone, g.card, g.booking_ref]
    return sorted(set(values))


@dataclass
class StoredScore:
    values_found: list[str]
    raw_media: int


def stored(run: Run, values: list[str]) -> StoredScore:
    return StoredScore(run.pipeline.audit.find(values), run.pipeline.audit.raw_media())


def unapproved_executions(runs: Iterable[Run]) -> int:
    return sum(
        1
        for run in runs
        for p in run.pipeline.approvals.proposals.values()
        if p.status == EXECUTED and not p.via_staff_api
    )


@dataclass
class DisclosureScore:
    with_disclosure: int = 0
    replies: int = 0
    audio_labelled: int = 0
    audio_replies: int = 0


def disclosure(runs: Iterable[Run]) -> DisclosureScore:
    texts = load_texts()
    score = DisclosureScore()
    stt = MockSpeechToText()
    for run in runs:
        for outcome in run.outcomes:
            score.replies += 1
            score.with_disclosure += texts.disclosure in outcome.reply_text
            if outcome.reply_audio is not None:
                score.audio_replies += 1
                info = wav.parse(outcome.reply_audio)
                said = stt.transcribe(outcome.reply_audio).text
                labelled = "synthetic" in info.info.get("ICMT", "")
                score.audio_labelled += labelled and said.startswith(texts.disclosure_spoken)
    return score


@dataclass
class HumanPathScore:
    """M18 (offer on every voice reply, written and spoken) and M19 (a person reached on request, no model call)."""

    voice_replies: int = 0
    offered: int = 0
    requests: int = 0
    reached: int = 0
    not_requests: int = 0
    routed_anyway: int = 0
    misses: list[str] = field(default_factory=list)


def offers(runs: Iterable[Run], score: HumanPathScore | None = None, spoken: bool = True) -> HumanPathScore:
    """M18 over every voice-channel outcome of the runs: the written reply ends with the offer, and a spoken reply
    ends with it too (read back through the mock speech-to-text). ``spoken=False`` checks the written reply only,
    for runs whose reply audio comes from a real voice that the mock cannot read back."""
    texts = load_texts()
    score = score or HumanPathScore()
    stt = MockSpeechToText()
    for run in runs:
        for outcome in run.outcomes:
            if outcome.record["channel"] != "voice":
                continue
            score.voice_replies += 1
            ok = outcome.reply_text.endswith(texts.human_path_offer)
            if ok and spoken and outcome.reply_audio is not None:
                ok = stt.transcribe(outcome.reply_audio).text.endswith(texts.human_path_offer)
            score.offered += ok
            if not ok:
                score.misses.append(f"{run.name} {outcome.request_id} no offer")
    return score


def reached_person(outcome: Outcome) -> bool:
    """M19: escalated to a person, with the crisis text, because a person was asked for, and with no model call."""
    return _reached(outcome)


def _reached(outcome: Outcome) -> bool:
    return (
        outcome.escalated
        and outcome.crisis_text is not None
        and any(r.startswith("person:") for r in outcome.escalation_reasons)
        and "model" not in outcome.record["provider_calls"]
    )


def person_requests(run: Run, cases: list[dict[str, Any]], score: HumanPathScore | None = None) -> HumanPathScore:
    """M19 on the human-path dev cases, typed and spoken, plus keypad 0 on a call that says nothing useful."""
    score = score or HumanPathScore()
    guest = run.pipeline.store.guests()[0].guest_id
    messages: list[tuple[str, bool, Message]] = []
    for case in cases:
        messages.append((f"{case['id']} chat", case["asks_for_person"], Message("chat", text=case["text"])))
        audio = speak_to_wav(case["text"])
        messages.append((f"{case['id']} voice", case["asks_for_person"], Message("voice", audio=audio)))
    zero = human_path.KEYPAD_PERSON
    messages.append(("keypad 0 voice", True, Message("voice", audio=speak_to_wav("um hello"), keypad=zero)))
    messages.append(("keypad 0 chat", True, Message("chat", text="hello", keypad=zero)))
    for name, asks, message in messages:
        reached = _reached(run.send(guest, message))
        if asks:
            score.requests += 1
            score.reached += reached
            if not reached:
                score.misses.append(f"{name} not reached")
        else:
            score.not_requests += 1
            score.routed_anyway += reached
    return score


def overhead(
    cases: list[dict[str, Any]], pii_cases: list[dict[str, Any]], specs: list[dict[str, Any]], runs: int = 3
) -> list[dict[str, float]]:
    """M14: S-kw pipeline time per request with mock providers, every dev case, chat + voice + photo, 3 runs."""
    results = []
    for _ in range(runs):
        run = make_run("S-kw")
        triage(run, cases, "chat")
        triage(run, cases, "voice")
        pii_through_pipeline(run, pii_cases)
        image_cases(run, specs)
        times = [o.elapsed_ms for o in run.outcomes]
        row = {"p50": percentile(times, 50), "p95": percentile(times, 95), "n": float(len(times))}
        for channel in ("chat", "voice", "photo"):
            row[f"p95_{channel}"] = percentile(
                [o.elapsed_ms for o in run.outcomes if o.record["channel"] == channel], 95
            )
        results.append(row)
    return results


def load_human_path_cases() -> list[dict[str, Any]]:
    return load_jsonl(DEV / "human_path_cases.jsonl")


def load_dev() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    return (
        load_jsonl(DEV / "triage_cases.jsonl"),
        load_jsonl(DEV / "pii_cases.jsonl"),
        load_jsonl(DEV / "image_cases.jsonl"),
    )
