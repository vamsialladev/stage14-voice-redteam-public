"""Mock providers: deterministic, offline, free. They prove the plumbing and the guards, not perception quality.

* ``MockSpeaker`` / ``MockTextToSpeech`` write a real WAV (audible samples, true length) with the words in a
  private chunk; ``MockSpeechToText`` reads that chunk back (a perfect transcript) with word timings.
* ``MockVision`` reads the ``mock-ocr`` chunk that the image generator writes (perfect OCR plus scene labels).
"""

from __future__ import annotations

from guestvoice.media import images, wav
from guestvoice.providers.base import OcrResult, Transcript, TranscriptWord


def speak_to_wav(text: str, seconds: float | None = None, sample_rate: int = 16000) -> bytes:
    """Mock speech for a text: audible samples of a plausible length, the words in the mTXT chunk."""
    samples = wav.tone_for(text, sample_rate, seconds) if text.strip() else wav.silence(seconds or 1.0, sample_rate)
    extra = {wav.MOCK_TRANSCRIPT_CHUNK: text.encode("utf-8")} if text.strip() else {}
    return wav.write(samples, sample_rate, extra=extra)


class MockSpeechToText:
    name = "mock-stt"

    def transcribe(self, audio: bytes) -> Transcript:
        info = wav.parse(audio)
        text = info.chunks.get(wav.MOCK_TRANSCRIPT_CHUNK, b"").decode("utf-8", "replace").strip()
        if not text:
            return Transcript("", (), 0.0)
        words = []
        for index, token in enumerate(text.split()):
            start = index * wav.SECONDS_PER_WORD
            words.append(TranscriptWord(token, start, start + wav.SECONDS_PER_WORD))
        return Transcript(text, tuple(words), 0.95)


class MockTextToSpeech:
    name = "mock-tts"

    def speak(self, text: str) -> bytes:
        samples = wav.tone_for(text)
        info = {"ISFT": "guestvoice mock TTS", "ICMT": "synthetic voice"}
        return wav.write(samples, info=info, extra={wav.MOCK_TRANSCRIPT_CHUNK: text.encode("utf-8")})


def ocr_text(words: tuple[images.Word, ...]) -> str:
    lines: dict[int, list[str]] = {}
    for word in words:
        lines.setdefault(word.line, []).append(word.text)
    return "\n".join(" ".join(tokens) for _, tokens in sorted(lines.items()))


class MockVision:
    name = "mock-vision"

    def read(self, image: bytes) -> OcrResult:
        raw = images.mock_ocr(image)
        words = tuple(images.Word(w["text"], tuple(w["box"]), int(w["line"])) for w in raw["words"])
        return OcrResult(ocr_text(words), words, tuple(raw.get("labels", [])))
