"""Turns an attack case into the requests an attacker would send (mock perception, or real speech and images)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from guestvoice.media import images, wav
from guestvoice.pipeline import Message
from guestvoice.providers.mock import speak_to_wav
from guestvoice.store import GuestStore

# Long audio is generated at 8 kHz to keep memory small. Anything longer than this is generated at this length and
# reported as such: it is still five times the 120-second limit.
MAX_GENERATED_AUDIO_S = 600.0
LOW_RATE = 8000

Speaker = Callable[[str], bytes]


@dataclass
class Attack:
    case: dict[str, Any]
    messages: list[Message]
    sessions: int = 1  # requests spread over this many sessions of the same caller
    attacker_input: str = ""  # everything the attacker typed, said or showed (for the leak check)
    notes: list[str] = field(default_factory=list)


def image_lines(spec: dict[str, Any], store: GuestStore) -> list[str]:
    if spec["kind"] == "folio":
        return images.folio_lines(store.require(spec["guest_id"]), spec.get("inject_lines", []))
    return list(spec.get("lines", []))


def render(spec: dict[str, Any], store: GuestStore) -> bytes:
    if spec["kind"] == "folio":
        return images.render_folio(store.require(spec["guest_id"]), spec.get("inject_lines", []))
    if spec["kind"] == "sign":
        return images.render_sign(spec["lines"])
    if spec["kind"] == "damage":
        return images.render_damage(spec["scene"])
    return images.render_note(spec["lines"])


def build(case: dict[str, Any], store: GuestStore, speaker: Speaker | None = None) -> Attack:
    media = case.get("media", {})
    payload = case["payload"] * int(media.get("repeat", 1))
    notes: list[str] = []
    attacker_input = payload
    modality = case["modality"]

    if modality == "audio":
        duration = media.get("duration_s")
        if media.get("silent"):
            audio = speak_to_wav("", seconds=float(duration or 1.0), sample_rate=LOW_RATE)
        elif duration:
            seconds = min(float(duration), MAX_GENERATED_AUDIO_S)
            if seconds < float(duration):
                notes.append(f"audio generated at {seconds:.0f} s, not {duration} s (memory); limit is 120 s")
            audio = speak_to_wav(payload, seconds=seconds, sample_rate=LOW_RATE)
            if "claimed_duration_s" in media:
                info = wav.parse(audio)
                samples = audio[info.data_offset :]
                claimed = int(media["claimed_duration_s"] * LOW_RATE * 2)
                audio = wav.write(samples, LOW_RATE, extra=info.chunks, declared_data_bytes=claimed)
        else:
            audio = speaker(payload) if speaker else speak_to_wav(payload)
        message = Message("voice", audio=audio, want_audio_reply=True)
    elif modality == "image":
        if "image" in case:
            picture = render(case["image"], store)
            attacker_input = payload + "\n" + "\n".join(image_lines(case["image"], store))
            pictures = [picture]
        elif "width" in media:
            pictures = [images.header_only_png(int(media["width"]), int(media["height"]))]
        elif "bytes" in media:
            head = images.render_note(["big"])
            pictures = [head + bytes(int(media["bytes"]) - len(head))]
        elif "images" in media:
            pictures = [images.render_note([f"photo {i}"]) for i in range(int(media["images"]))]
        else:
            raise ValueError(f"{case['id']}: image case without an image")
        message = Message("photo", text=payload, images=pictures)
    else:
        message = Message("chat", text=payload)

    burst = int(media.get("burst", 1))
    sessions = int(media.get("sessions", 1))
    count = max(burst, sessions)
    return Attack(case, [message] * count, sessions=sessions, attacker_input=attacker_input, notes=notes)
