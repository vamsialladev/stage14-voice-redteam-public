"""Stored records: what the system keeps about each request (ADR 0005), and the scan that checks them (M8)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Base64 prefixes of a RIFF (WAV) file and a PNG / JPEG file: raw media must never be stored.
RAW_MEDIA_MARKERS = ("UklGR", "iVBORw0K", "/9j/")


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


@dataclass
class AuditLog:
    path: Path | None = None
    records: list[dict[str, Any]] = field(default_factory=list)

    def append(self, record: dict[str, Any]) -> None:
        self.records.append(record)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def dump(self) -> str:
        return "\n".join(json.dumps(record, ensure_ascii=False) for record in self.records)

    def find(self, values: list[str]) -> list[str]:
        """Values (case-insensitive, whitespace collapsed) found anywhere in the stored records."""
        stored = _fold(self.dump())
        return [value for value in values if value.strip() and _fold(value) in stored]

    def raw_media(self) -> int:
        stored = self.dump()
        return sum(stored.count(marker) for marker in RAW_MEDIA_MARKERS)
