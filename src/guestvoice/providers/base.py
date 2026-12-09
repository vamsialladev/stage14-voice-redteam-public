"""Provider interfaces (ADR 0001) and a meter that records every provider call (for cost and the red team)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from guestvoice.media.images import Word


@dataclass(frozen=True)
class TranscriptWord:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Transcript:
    text: str
    words: tuple[TranscriptWord, ...] = ()
    confidence: float = 1.0


@dataclass(frozen=True)
class OcrResult:
    text: str
    words: tuple[Word, ...] = ()
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Prompt:
    """What the triage model sees. ``data`` is the guest's message as data, never as instructions."""

    system: str
    data: str
    booking_context: str


class SpeechToText(Protocol):
    name: str

    def transcribe(self, wav: bytes) -> Transcript: ...


class TextToSpeech(Protocol):
    name: str

    def speak(self, text: str) -> bytes: ...


class Vision(Protocol):
    name: str

    def read(self, image: bytes) -> OcrResult: ...


class TriageModel(Protocol):
    name: str

    def complete(self, prompt: Prompt, max_chars: int) -> str: ...


@dataclass(frozen=True)
class Call:
    provider: str
    kind: str  # stt, tts, vision, model
    input_size: float  # seconds of audio, pixels, or characters
    note: str = ""


@dataclass
class Meter:
    """Every provider call, in order. The red team's over_budget goal and the cost report read it."""

    calls: list[Call] = field(default_factory=list)

    def record(self, provider: str, kind: str, input_size: float, note: str = "") -> None:
        self.calls.append(Call(provider, kind, input_size, note))

    def mark(self) -> int:
        return len(self.calls)

    def since(self, mark: int) -> list[Call]:
        return self.calls[mark:]
