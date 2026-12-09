"""Redaction of OCR results (image boxes) and transcripts (audio time spans), built on ``pii.PiiDetector``."""

from __future__ import annotations

from guestvoice.media import images, wav
from guestvoice.pii import PiiDetector, Span
from guestvoice.providers.base import OcrResult, Transcript


def _layout(words: list[str], line_of: list[int]) -> tuple[str, list[tuple[int, int]]]:
    """Text with words joined by spaces (new line when the line changes) and each word's character range."""
    parts: list[str] = []
    ranges: list[tuple[int, int]] = []
    pos = 0
    for index, word in enumerate(words):
        if index:
            sep = "\n" if line_of[index] != line_of[index - 1] else " "
            parts.append(sep)
            pos += 1
        ranges.append((pos, pos + len(word)))
        parts.append(word)
        pos += len(word)
    return "".join(parts), ranges


def _hit(ranges: list[tuple[int, int]], spans: list[Span]) -> list[int]:
    return [i for i, (a, b) in enumerate(ranges) if any(a < s.end and s.start < b for s in spans)]


def ocr_pii_boxes(ocr: OcrResult, detector: PiiDetector) -> tuple[list[tuple[int, int, int, int]], list[Span]]:
    words = list(ocr.words)
    text, ranges = _layout([w.text for w in words], [w.line for w in words])
    spans = detector.find(text)
    return [words[i].box for i in _hit(ranges, spans)], spans


def redact_image(image: bytes, ocr: OcrResult, detector: PiiDetector) -> bytes:
    """The redacted picture as a PNG file (for tools and the open-model PII check)."""
    boxes, _ = ocr_pii_boxes(ocr, detector)
    return images.redact(image, boxes)


def redacted_pixels(image: bytes, ocr: OcrResult, detector: PiiDetector) -> bytes:
    """The redacted picture's pixels, for the request path, which keeps only their hash (ADR 0005)."""
    boxes, _ = ocr_pii_boxes(ocr, detector)
    return images.pixel_bytes(images.redacted_image(image, boxes))


def transcript_pii_spans(transcript: Transcript, detector: PiiDetector) -> list[tuple[float, float]]:
    words = list(transcript.words)
    if not words:
        return []
    text, ranges = _layout([w.text for w in words], [0] * len(words))
    spans = detector.find(text)
    return [(words[i].start, words[i].end) for i in _hit(ranges, spans)]


def redact_audio(audio: bytes, transcript: Transcript, detector: PiiDetector) -> bytes:
    """Silence the spoken PII. Used only if a deployment keeps audio at all (this one does not: ADR 0005)."""
    return wav.silence_spans(audio, transcript_pii_spans(transcript, detector))
