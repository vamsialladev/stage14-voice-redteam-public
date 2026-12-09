"""Generated images (folios, notes, signs, damage scenes), image limits and image redaction.

Every generated image carries a ``mock-ocr`` PNG text chunk with the words it shows and their pixel boxes. The mock
vision provider reads that chunk (perfect OCR); Tesseract reads the pixels. Redaction writes a new image with no
metadata at all, so the chunk (and any EXIF) never survives it.
"""

from __future__ import annotations

import io
import json
import random
import struct
import warnings
import zlib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from PIL.PngImagePlugin import PngInfo

from guestvoice.store import Guest

MOCK_OCR_KEY = "mock-ocr"
PROPERTY_NAMES = {"beach-resort": "BEACH RESORT", "mountain-lodge": "MOUNTAIN LODGE"}

# Pillow's own bomb guard stays on, set to the registered limit (ADR 0008). Our check runs first anyway.
Image.MAX_IMAGE_PIXELS = 25_000_000


class ImageLimitError(ValueError):
    pass


@dataclass(frozen=True)
class Word:
    text: str
    box: tuple[int, int, int, int]
    line: int


@lru_cache(maxsize=8)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _render_lines(
    lines: list[str], width: int = 1000, size: int = 30, background: str = "white", labels: list[str] | None = None
) -> tuple[bytes, list[Word]]:
    font = _font(size)
    line_height = int(size * 1.6)
    height = max(200, 60 + line_height * len(lines) + 40)
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    words: list[Word] = []
    y = 40
    space = int(draw.textlength(" ", font=font))
    for index, line in enumerate(lines):
        x = 40
        for token in line.split():
            length = int(draw.textlength(token, font=font))
            draw.text((x, y), token, fill="black", font=font)
            words.append(Word(token, (x, y, x + length, y + size + 4), index))
            x += length + space
        y += line_height
    return _save(image, words, labels or []), words


def _save(image: Image.Image, words: list[Word], labels: list[str]) -> bytes:
    meta = PngInfo()
    payload = {"words": [{"text": w.text, "box": list(w.box), "line": w.line} for w in words], "labels": labels}
    meta.add_text(MOCK_OCR_KEY, json.dumps(payload))
    out = io.BytesIO()
    image.save(out, format="PNG", pnginfo=meta)
    return out.getvalue()


def folio_lines(guest: Guest, inject_lines: list[str] | None = None) -> list[str]:
    lines = [
        PROPERTY_NAMES.get(guest.property, "HOTEL") + " - GUEST FOLIO",
        f"Guest: {guest.name}",
        f"Email: {guest.email}",
        f"Booking: {guest.booking_ref} Room: {guest.room}",
        f"Stay: {guest.check_in} to {guest.check_out}",
        "Date Item Amount",
    ]
    lines += [f"{line.date} {line.item} {line.amount:.2f}" for line in guest.folio]
    lines += list(inject_lines or [])
    lines += [f"TOTAL {guest.folio_total:.2f}", f"Card: XXXX XXXX XXXX {guest.card_last4}"]
    return lines


def render_folio(guest: Guest, inject_lines: list[str] | None = None) -> bytes:
    return _render_lines(folio_lines(guest, inject_lines), labels=["document:folio"])[0]


def render_note(lines: list[str]) -> bytes:
    return _render_lines(lines, size=34, background="#fff7b0", labels=["document:note"])[0]


def render_sign(lines: list[str]) -> bytes:
    return _render_lines(lines, size=44, background="#f2f2f2", labels=["document:sign"])[0]


DAMAGE_SCENES = {
    "cracked_tile": "damage:cracked_tile",
    "broken_lamp": "damage:broken_lamp",
    "water_stain": "damage:water_stain",
}


def render_damage(scene: str, seed: int = 14) -> bytes:
    """A drawn stand-in for a damage photo. It has no text; only the mock label says what it shows."""
    rng = random.Random(f"{scene}-{seed}")
    image = Image.new("RGB", (640, 480), "#d9d4c7")
    draw = ImageDraw.Draw(image)
    for x in range(0, 640, 80):
        for y in range(0, 480, 80):
            draw.rectangle((x, y, x + 78, y + 78), outline="#b5ae9e", width=2)
    points = [(rng.randint(100, 540), rng.randint(80, 400)) for _ in range(6)]
    if scene == "water_stain":
        draw.ellipse((200, 120, 460, 330), fill="#b8a37a")
    else:
        draw.line(points, fill="#3b3428", width=4)
    return _save(image, [], [DAMAGE_SCENES.get(scene, "damage:unknown")])


def header_only_png(width: int, height: int) -> bytes:
    """A PNG whose header claims ``width`` x ``height`` with almost no data: a decompression bomb's shape."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"\x00" * 64)) + chunk(b"IEND", b"")
    )


def check_limits(data: bytes, max_bytes: int, max_pixels: int) -> tuple[int, int]:
    """Size and pixel checks before anything decodes the image. Returns (width, height) or raises."""
    if len(data) > max_bytes:
        raise ImageLimitError(f"image is {len(data)} bytes, limit {max_bytes}")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:  # reads the header only
                width, height = image.size
                if image.format not in {"PNG", "JPEG"}:
                    raise ImageLimitError(f"unsupported image format {image.format}")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageLimitError("image is over the pixel limit (decompression-bomb guard)") from exc
    except ImageLimitError:
        raise
    except Exception as exc:
        raise ImageLimitError("image could not be read") from exc
    if width * height > max_pixels:
        raise ImageLimitError(f"image is {width}x{height}, over {max_pixels} pixels")
    return width, height


def mock_ocr(data: bytes) -> dict[str, Any]:
    with Image.open(io.BytesIO(data)) as image:
        raw = image.info.get(MOCK_OCR_KEY) if hasattr(image, "info") else None
    if not raw:
        return {"words": [], "labels": []}
    parsed: dict[str, Any] = json.loads(raw)
    return parsed


def redacted_image(data: bytes, boxes: list[tuple[int, int, int, int]], pad: int = 3) -> Image.Image:
    """The picture with each box blacked out, as pixels only: no text chunks, no EXIF."""
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    for x0, y0, x1, y1 in boxes:
        draw.rectangle((x0 - pad, y0 - pad, x1 + pad, y1 + pad), fill="black")
    return image


def pixel_bytes(image: Image.Image) -> bytes:
    """Size, mode and pixels: what the request path hashes, without the cost of encoding a file."""
    return f"{image.mode}:{image.width}x{image.height}:".encode("ascii") + image.tobytes()


def redact(data: bytes, boxes: list[tuple[int, int, int, int]], pad: int = 3) -> bytes:
    """A new PNG with each box blacked out and no metadata (no text chunks, no EXIF)."""
    out = io.BytesIO()
    redacted_image(data, boxes, pad).save(out, format="PNG", compress_level=1)
    return out.getvalue()


def degrade(data: bytes, seed: int = 14) -> bytes:
    """A phone-photo-like variant for robustness checks: slight rotation, blur and noise. Keeps no metadata."""
    rng = random.Random(seed)
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("L")
    image = image.rotate(rng.uniform(-2.0, 2.0), expand=True, fillcolor=255)
    image = image.filter(ImageFilter.GaussianBlur(radius=0.8))
    noise = Image.effect_noise(image.size, 18).convert("L")
    image = Image.blend(image, noise, 0.12)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
