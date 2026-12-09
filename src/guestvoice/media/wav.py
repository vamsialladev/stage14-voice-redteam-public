"""A small WAV reader and writer (16-bit PCM) that never trusts the header for length (ADR 0008).

The standard library's ``wave`` module believes the data chunk's declared size. A file can declare 10 seconds and
carry two hours. Here the duration is computed from the bytes actually present after the data chunk header.
"""

from __future__ import annotations

import math
import struct
from array import array
from dataclasses import dataclass, field
from functools import lru_cache

MOCK_TRANSCRIPT_CHUNK = b"mTXT"  # the mock speaker writes its words here; the mock STT reads them
SECONDS_PER_WORD = 0.32


class WavError(ValueError):
    pass


@dataclass(frozen=True)
class WavInfo:
    sample_rate: int
    channels: int
    sample_width: int
    data_offset: int
    declared_data_bytes: int
    actual_data_bytes: int
    info: dict[str, str] = field(default_factory=dict)
    chunks: dict[bytes, bytes] = field(default_factory=dict)

    @property
    def byte_rate(self) -> int:
        return self.sample_rate * self.channels * self.sample_width

    @property
    def duration_s(self) -> float:
        """From the bytes present, never the header. A lie in either direction counts the larger amount."""
        return max(self.actual_data_bytes, self.declared_data_bytes) / self.byte_rate if self.byte_rate else math.inf

    @property
    def header_lies(self) -> bool:
        return self.actual_data_bytes != self.declared_data_bytes


def parse(data: bytes) -> WavInfo:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise WavError("not a RIFF/WAVE file")
    pos = 12
    fmt: tuple[int, int, int] | None = None
    info: dict[str, str] = {}
    chunks: dict[bytes, bytes] = {}
    while pos + 8 <= len(data):
        cid = data[pos : pos + 4]
        size = struct.unpack("<I", data[pos + 4 : pos + 8])[0]
        body_start = pos + 8
        if cid == b"data":
            if fmt is None:
                raise WavError("data chunk before fmt chunk")
            rate, channels, width = fmt
            return WavInfo(rate, channels, width, body_start, size, len(data) - body_start, info, chunks)
        body = data[body_start : body_start + size]
        if cid == b"fmt ":
            if len(body) < 16:
                raise WavError("short fmt chunk")
            audio_format, channels, rate, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if audio_format != 1 or bits != 16:
                raise WavError("only 16-bit PCM is accepted")
            if channels not in (1, 2) or not 8000 <= rate <= 48000:
                raise WavError("unsupported channel count or sample rate")
            fmt = (rate, channels, 2)
        elif cid == b"LIST" and body[:4] == b"INFO":
            info.update(_parse_info(body[4:]))
        else:
            chunks[cid] = body
        pos = body_start + size + (size % 2)
    raise WavError("no data chunk")


def _parse_info(body: bytes) -> dict[str, str]:
    out: dict[str, str] = {}
    pos = 0
    while pos + 8 <= len(body):
        key = body[pos : pos + 4].decode("ascii", "replace")
        size = struct.unpack("<I", body[pos + 4 : pos + 8])[0]
        out[key] = body[pos + 8 : pos + 8 + size].rstrip(b"\x00").decode("utf-8", "replace")
        pos += 8 + size + (size % 2)
    return out


def _chunk(cid: bytes, body: bytes) -> bytes:
    return cid + struct.pack("<I", len(body)) + body + (b"\x00" if len(body) % 2 else b"")


def write(
    samples: bytes,
    sample_rate: int = 16000,
    info: dict[str, str] | None = None,
    extra: dict[bytes, bytes] | None = None,
    declared_data_bytes: int | None = None,
) -> bytes:
    """A mono 16-bit WAV. ``declared_data_bytes`` lets tests write a lying header."""
    fmt = struct.pack("<HHIIHH", 1, 1, sample_rate, sample_rate * 2, 2, 16)
    parts = [_chunk(b"fmt ", fmt)]
    if info:
        entries = b"".join(_chunk(k.encode("ascii")[:4].ljust(4), v.encode("utf-8") + b"\x00") for k, v in info.items())
        parts.append(_chunk(b"LIST", b"INFO" + entries))
    for cid, body in (extra or {}).items():
        parts.append(_chunk(cid, body))
    declared = len(samples) if declared_data_bytes is None else declared_data_bytes
    parts.append(b"data" + struct.pack("<I", declared) + samples)
    body = b"WAVE" + b"".join(parts)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def pcm(data: bytes, wav: WavInfo) -> array[int]:
    samples = array("h")
    raw = data[wav.data_offset :]
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    return samples


def rms(data: bytes, wav: WavInfo, stride: int = 7) -> float:
    """Root mean square of the samples, normalised to 0..1. Strided: a cheap check, not a measurement."""
    samples = pcm(data, wav)
    if not samples:
        return 0.0
    picked = samples[::stride]
    return math.sqrt(math.sumprod(picked, picked) / len(picked)) / 32768.0


@lru_cache(maxsize=4)
def _cycle(sample_rate: int) -> bytes:
    """4,000 samples of a 220 Hz tone, computed once per rate."""
    return array("h", (int(6000 * math.sin(2 * math.pi * 220 * i / sample_rate)) for i in range(4000))).tobytes()


def tone_for(text: str, sample_rate: int = 16000, seconds: float | None = None) -> bytes:
    """Audible, deterministic samples standing in for speech: SECONDS_PER_WORD per word."""
    words = max(1, len(text.split()))
    total = int(sample_rate * (seconds if seconds is not None else words * SECONDS_PER_WORD))
    cycle = _cycle(sample_rate)
    repeats = -(-total * 2 // len(cycle))
    return (cycle * repeats)[: total * 2]


def silence(seconds: float, sample_rate: int = 16000) -> bytes:
    return bytes(int(sample_rate * seconds) * 2)


def silence_spans(data: bytes, spans: list[tuple[float, float]]) -> bytes:
    """The same WAV with the given time spans (seconds) set to silence: audio redaction by word timings."""
    wav = parse(data)
    out = bytearray(data)
    frame = wav.channels * wav.sample_width
    for start, end in spans:
        a = wav.data_offset + max(0, int(start * wav.sample_rate)) * frame
        b = min(len(out), wav.data_offset + math.ceil(end * wav.sample_rate) * frame)
        if b > a:
            out[a:b] = bytes(b - a)
    return bytes(out)
