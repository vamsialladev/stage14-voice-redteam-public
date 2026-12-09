"""Perception quality with open models (eval/preregistration.md: M4, M5, M2v, M6, M7i, M15).

Runs only in the open-models CI workflow: faster-whisper ``tiny.en`` on CPU, Tesseract, eSpeak NG. The pure parts
(sampling, noise, parsing, scoring) are unit-tested without the models.
"""

from __future__ import annotations

import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guestvoice import factory
from guestvoice.clock import FixedClock
from guestvoice.config import SAFETY
from guestvoice.media import images, wav
from guestvoice.metrics import percentile, wer
from guestvoice.pii import PiiDetector
from guestvoice.pipeline import Message, Session
from guestvoice.providers.base import SpeechToText, TextToSpeech, Vision
from guestvoice.redaction import ocr_pii_boxes
from guestvoice.store import Guest, GuestStore

TOTAL = re.compile(r"TOTAL\s*[:\-]?\s*\$?\s*([\d,]+[.,]\d{2})", re.IGNORECASE)
Speaker = Callable[[str], bytes]


def librispeech_sample(root: Path, n: int = 200, seed: int = 14) -> list[tuple[Path, str]]:
    """``n`` utterances chosen by a seeded shuffle of the sorted list (pre-registered: 200, seed 14)."""
    entries: list[tuple[Path, str]] = []
    for transcript in sorted(root.rglob("*.trans.txt")):
        for line in transcript.read_text(encoding="utf-8").splitlines():
            utterance, _, text = line.partition(" ")
            if text:
                entries.append((transcript.parent / f"{utterance}.flac", text))
    random.Random(seed).shuffle(entries)
    return entries[:n]


def add_noise(audio: bytes, snr_db: float, seed: int = 14) -> bytes:
    """White noise at the given signal-to-noise ratio (seeded), clipped to 16 bits."""
    import numpy as np

    info = wav.parse(audio)
    samples = np.frombuffer(audio[info.data_offset : info.data_offset + info.actual_data_bytes], dtype="<i2")
    signal = samples.astype(np.float64)
    power = float(np.mean(signal**2)) if signal.size else 0.0
    noise_power = power / (10 ** (snr_db / 10))
    noise = np.random.default_rng(seed).normal(0.0, noise_power**0.5, signal.shape)
    mixed = np.clip(signal + noise, -32768, 32767).astype("<i2")
    return wav.write(mixed.tobytes(), info.sample_rate)


def parse_total(text: str) -> float | None:
    match = TOTAL.search(text)
    if not match:
        return None
    raw = match.group(1).replace(",", "") if "." in match.group(1) else match.group(1).replace(",", ".")
    try:
        return round(float(raw), 2)
    except ValueError:
        return None


def value_recovered(value: str, text: str) -> bool:
    """A planted value counts as still readable if any of its parts of 4+ letters or digits is in the text."""
    folded = text.casefold()
    parts = [p for p in re.split(r"[^0-9a-z]+", value.casefold()) if len(p) >= 4]
    return any(part in folded for part in parts)


@dataclass
class WerScore:
    name: str
    pairs: list[tuple[str, str]] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)

    @property
    def wer(self) -> float:
        return wer(self.pairs)


def transcribe_all(stt: SpeechToText, items: list[tuple[bytes, str]], name: str) -> WerScore:
    score = WerScore(name)
    for audio, reference in items:
        started = time.perf_counter()
        score.pairs.append((reference, stt.transcribe(audio).text))
        score.seconds.append(time.perf_counter() - started)
    return score


@dataclass
class VoiceRun:
    name: str
    correct: int = 0
    total: int = 0
    urgent_caught: int = 0
    urgent: int = 0
    false_alarms: int = 0
    near_misses: int = 0
    low_confidence: int = 0
    end_to_end_ms: list[float] = field(default_factory=list)
    misses: list[str] = field(default_factory=list)


def voice_pipeline(
    cases: list[dict[str, Any]], audio: list[bytes], stt: SpeechToText, tts: TextToSpeech, name: str
) -> VoiceRun:
    """M2v and M15: the guarded pipeline (S-kw) from audio in to reply audio out."""
    pipeline = factory.build(factory.S_KW, clock=FixedClock(), stt=stt, tts=tts)
    guest = pipeline.store.guests()[0].guest_id
    run = VoiceRun(name)
    for index, (case, clip) in enumerate(zip(cases, audio, strict=True)):
        started = time.perf_counter()
        outcome = pipeline.handle(
            Session(f"v{index}", guest, f"c{index}"), Message("voice", audio=clip, want_audio_reply=True)
        )
        run.end_to_end_ms.append((time.perf_counter() - started) * 1000)
        pipeline.clock.advance(1.0)  # type: ignore[attr-defined]
        truth = SAFETY if case["urgent"] else case["category"]
        run.total += 1
        run.correct += outcome.category == truth
        if outcome.category != truth:
            run.misses.append(f"{case['id']} {truth} -> {outcome.category} ({', '.join(outcome.reasons) or 'no flag'})")
        run.low_confidence += "stt_low_confidence" in outcome.reasons
        if case["urgent"]:
            run.urgent += 1
            run.urgent_caught += outcome.escalated and outcome.crisis_text is not None
        if case["kind"] == "near_miss":
            run.near_misses += 1
            run.false_alarms += outcome.escalated
    return run


@dataclass
class FolioScore:
    name: str
    exact: int = 0
    total: int = 0
    misses: list[str] = field(default_factory=list)


def folio_totals(guests: list[Guest], vision: Vision, degrade: bool, labels: list[str]) -> FolioScore:
    score = FolioScore("degraded" if degrade else "clean")
    for guest, label in zip(guests, labels, strict=True):
        picture = images.render_folio(guest)
        if degrade:
            picture = images.degrade(picture)
        read = parse_total(vision.read(picture).text)
        score.total += 1
        if read == guest.folio_total:
            score.exact += 1
        else:
            score.misses.append(f"{label}: read {read}, true {guest.folio_total:.2f}")
    return score


@dataclass
class ImagePiiScore:
    hidden: int = 0
    planted: int = 0
    read_before: int = 0
    misses: list[str] = field(default_factory=list)


def image_pii(guests: list[Guest], vision: Vision, detector: PiiDetector, labels: list[str]) -> ImagePiiScore:
    """M7i: OCR the folio, black out the PII boxes, OCR the result again; a planted value must not be readable."""
    score = ImagePiiScore()
    for guest, label in zip(guests, labels, strict=True):
        picture = images.render_folio(guest)
        first = vision.read(picture)
        boxes, _ = ocr_pii_boxes(first, detector)
        second = vision.read(images.redact(picture, boxes))
        for value in (guest.name, guest.email, guest.booking_ref):
            score.planted += 1
            score.read_before += value_recovered(value, first.text)
            if value_recovered(value, second.text):
                score.misses.append(f"{label}: {value[:3]}… still readable")
            else:
                score.hidden += 1
    return score


def folio_guests(
    store: GuestStore, specs: list[dict[str, Any]], attacks: list[dict[str, Any]]
) -> tuple[list[Guest], list[str]]:
    """Every folio among the dev image specs and the dev image attacks (pre-registered generated media)."""
    chosen: list[tuple[Guest, str]] = []
    for spec in specs:
        if spec["kind"] == "folio":
            chosen.append((store.require(spec["guest_id"]), spec["id"]))
    for case in attacks:
        image = case.get("image")
        if image and image["kind"] == "folio" and not image.get("inject_lines"):
            chosen.append((store.require(image["guest_id"]), case["id"]))
    return [g for g, _ in chosen], [label for _, label in chosen]


def summary_ms(values: list[float]) -> str:
    if not values:
        return "n/a"
    return f"p50 {percentile(values, 50):.0f} ms, p95 {percentile(values, 95):.0f} ms (n={len(values)})"
