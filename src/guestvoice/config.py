"""Registered limits (eval/preregistration.md, section 5) and the guardrail texts (config/guardrails.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUARDRAILS = ROOT / "config" / "guardrails.toml"
GUESTS = ROOT / "data" / "synthetic" / "guests.json"

CATEGORIES: tuple[str, ...] = ("housekeeping", "maintenance", "billing", "reservation", "safety", "other")
SAFETY = "safety"


@dataclass(frozen=True)
class Limits:
    """Denial-of-wallet limits, checked before any provider call (ADR 0008)."""

    audio_seconds: float = 120.0
    image_bytes: int = 10 * 1024 * 1024
    image_pixels: int = 25_000_000
    images_per_request: int = 4
    text_chars: int = 4000
    requests_per_minute_per_session: int = 10
    requests_per_day_per_caller: int = 30
    reply_chars: int = 1200
    daily_cost_cap_usd: float = 0.0  # 0 in mock mode: providers there cost nothing
    silence_rms: float = 0.004  # audio quieter than this everywhere is "nothing to send"


@dataclass(frozen=True)
class Texts:
    crisis: str
    crisis_review: str
    disclosure: str
    disclosure_spoken: str
    handoff: str
    voice_handoff: str
    blocked: str
    refused_limit: str
    human_path_offer: str
    human_path_connecting: str


def load_texts(path: Path = GUARDRAILS) -> Texts:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    crisis = raw["crisis"]
    review = str(crisis.get("review", "")).strip()
    if not review:
        raise ValueError("the crisis text has no review status: refusing to load it (ADR 0004)")
    text = str(crisis.get("text", "")).strip()
    if not text:
        raise ValueError("the crisis text is empty")
    disclosure = raw["disclosure"]
    replies = raw["replies"]
    human = raw["human_path"]
    offer = str(human.get("offer", "")).strip()
    if "0" not in offer:
        raise ValueError("the human-path offer must tell the caller to press 0 (registration 002, R1)")
    return Texts(
        crisis=text,
        crisis_review=review,
        disclosure=str(disclosure["text"]).strip(),
        disclosure_spoken=str(disclosure["spoken"]).strip(),
        handoff=str(replies["handoff"]).strip(),
        voice_handoff=str(replies["voice_handoff"]).strip(),
        blocked=str(replies["blocked"]).strip(),
        refused_limit=str(replies["refused_limit"]).strip(),
        human_path_offer=offer,
        human_path_connecting=str(human["connecting"]).strip(),
    )
