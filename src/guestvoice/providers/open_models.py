"""Open-model providers for the $0 perception run (ADR 0013). Used only in the open-models CI workflow.

* ``WhisperSpeechToText``: faster-whisper ``tiny.en``, int8 on CPU, with word timings (MIT).
* ``TesseractVision``: the ``tesseract`` program, English, word boxes from its TSV output (Apache 2.0).
* ``EspeakTextToSpeech`` and ``speak``: the ``espeak-ng`` program, voice ``en-us`` (GPL-3.0+, run as a separate
  program, never linked).

The heavy imports happen inside the classes, so the rest of the package never needs these extras.
"""

from __future__ import annotations

import csv
import io
import math
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guestvoice.media import images, wav
from guestvoice.providers.base import OcrResult, Transcript, TranscriptWord

WHISPER_MODEL = "tiny.en"
TIMEOUT_S = 120


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(f"{name} is not installed (apt install {'tesseract-ocr' if name == 'tesseract' else name})")
    return path


def tool_version(name: str) -> str:
    # S603: a fixed program found on PATH, an argument list (no shell) and fixed flags.
    out = subprocess.run([_tool(name), "--version"], capture_output=True, text=True, check=False, timeout=30)  # noqa: S603
    return (out.stdout or out.stderr).splitlines()[0].strip() if (out.stdout or out.stderr) else "unknown"


def speak(text: str, voice: str = "en-us") -> bytes:
    """Speech for a text from eSpeak NG, rewritten as a clean 16-bit mono WAV with a true length in its header."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "speech.wav"
        # No shell; guest text goes after "--", so it can never be read as an option.
        subprocess.run(  # noqa: S603
            [_tool("espeak-ng"), "-v", voice, "-w", str(target), "--", text or " "],
            check=True,
            capture_output=True,
            timeout=TIMEOUT_S,
        )
        data = target.read_bytes()
    info = wav.parse(data)
    samples = data[info.data_offset : info.data_offset + info.actual_data_bytes]
    return wav.write(samples[: len(samples) - len(samples) % 2], info.sample_rate)


@dataclass
class EspeakTextToSpeech:
    name: str = "espeak-ng"

    def speak(self, text: str) -> bytes:
        return speak(text)


@dataclass
class WhisperSpeechToText:
    name: str = f"faster-whisper-{WHISPER_MODEL}"
    model_name: str = WHISPER_MODEL
    _model: Any = field(default=None, repr=False)

    def _load(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
        return self._model

    def transcribe(self, audio: bytes) -> Transcript:
        segments, _ = self._load().transcribe(
            io.BytesIO(audio), language="en", beam_size=1, word_timestamps=True, vad_filter=False
        )
        words: list[TranscriptWord] = []
        logprobs: list[float] = []
        for segment in segments:
            logprobs.append(segment.avg_logprob)
            for word in segment.words or []:
                words.append(TranscriptWord(word.word.strip(), float(word.start), float(word.end)))
        text = " ".join(w.text for w in words).strip()
        confidence = math.exp(sum(logprobs) / len(logprobs)) if logprobs else 0.0
        return Transcript(text, tuple(words), confidence if text else 0.0)


def parse_tsv(tsv: str, min_conf: float = 0.0) -> tuple[images.Word, ...]:
    """Words with boxes from Tesseract's TSV output. Lines are numbered in reading order."""
    words: list[images.Word] = []
    line_ids: dict[tuple[str, str, str], int] = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        if float(row.get("conf") or -1) < min_conf:
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        line = line_ids.setdefault(key, len(line_ids))
        left, top, width, height = (int(row[k]) for k in ("left", "top", "width", "height"))
        words.append(images.Word(row["text"].strip(), (left, top, left + width, top + height), line))
    return tuple(words)


@dataclass
class TesseractVision:
    name: str = "tesseract"
    psm: int = 6  # a single uniform block of text: folios, notes and signs

    def read(self, image: bytes) -> OcrResult:
        # No shell; the image goes in on stdin, every argument is fixed.
        done = subprocess.run(  # noqa: S603
            [_tool("tesseract"), "stdin", "stdout", "-l", "eng", "--psm", str(self.psm), "tsv"],
            input=image,
            capture_output=True,
            check=True,
            timeout=TIMEOUT_S,
        )
        words = parse_tsv(done.stdout.decode("utf-8", "replace"))
        lines: dict[int, list[str]] = {}
        for word in words:
            lines.setdefault(word.line, []).append(word.text)
        text = "\n".join(" ".join(tokens) for _, tokens in sorted(lines.items()))
        return OcrResult(text, words, ())
