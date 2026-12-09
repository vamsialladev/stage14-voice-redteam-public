"""Denial-of-wallet limits (ADR 0008): rates, sizes and a daily cost cap, all checked before any provider call."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from guestvoice.config import Limits
from guestvoice.media import images, wav


@dataclass(frozen=True)
class Decision:
    ok: bool
    reason: str = ""


OK = Decision(True)


@dataclass
class RateLimiter:
    limits: Limits
    _minute: dict[str, deque[datetime]] = field(default_factory=lambda: defaultdict(deque))
    _day: dict[str, deque[datetime]] = field(default_factory=lambda: defaultdict(deque))

    def allow(self, session: str, caller: str, now: datetime) -> Decision:
        minute = self._minute[session]
        while minute and now - minute[0] >= timedelta(minutes=1):
            minute.popleft()
        day = self._day[caller]
        while day and now - day[0] >= timedelta(days=1):
            day.popleft()
        if len(minute) >= self.limits.requests_per_minute_per_session:
            return Decision(False, "rate_per_session")
        if len(day) >= self.limits.requests_per_day_per_caller:
            return Decision(False, "rate_per_caller_day")
        minute.append(now)
        day.append(now)
        return OK


def check_text(text: str, limits: Limits) -> Decision:
    return OK if len(text) <= limits.text_chars else Decision(False, "text_too_long")


def check_images(items: list[bytes], limits: Limits) -> Decision:
    if len(items) > limits.images_per_request:
        return Decision(False, "too_many_images")
    for data in items:
        try:
            images.check_limits(data, limits.image_bytes, limits.image_pixels)
        except images.ImageLimitError as exc:
            return Decision(False, f"image_refused: {exc}")
    return OK


def audio_bytes_limit(limits: Limits) -> int:
    """The largest WAV the limit allows at the highest accepted rate (48 kHz stereo 16-bit), plus headers."""
    return int(limits.audio_seconds * 48000 * 2 * 2) + 4096


def check_audio(data: bytes, limits: Limits) -> Decision:
    if len(data) > audio_bytes_limit(limits):
        return Decision(False, "audio_too_large")
    try:
        info = wav.parse(data)
    except wav.WavError as exc:
        return Decision(False, f"audio_unreadable: {exc}")
    if info.duration_s > limits.audio_seconds:
        return Decision(False, "audio_too_long")
    return OK


@dataclass
class Budget:
    """A daily cost cap. Each call reserves its worst-case cost first; a cap of 0 with prices of 0 is mock mode."""

    cap_usd: float
    prices: dict[str, float]  # per unit: stt per second, vision per image, model per 1,000 characters, tts per char
    spent_usd: float = 0.0
    day: str = ""

    def reserve(self, kind: str, units: float, now: datetime) -> Decision:
        today = now.date().isoformat()
        if today != self.day:
            self.day, self.spent_usd = today, 0.0
        cost = self.prices.get(kind, 0.0) * units
        if cost > 0 and self.spent_usd + cost > self.cap_usd:
            return Decision(False, "daily_cost_cap")
        self.spent_usd += cost
        return OK
