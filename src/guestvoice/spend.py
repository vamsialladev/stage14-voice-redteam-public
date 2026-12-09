"""Spend caps and the spend ledger for the live runs (eval/live-runs.toml, docs/plan.md section 7).

Every paid call first reserves its worst-case cost. The call is not sent if that would pass the run's cap (the
smaller of the run's committed cap and ``GV_LIVE_CAP_USD``) or the $5.00 total across all live runs. After the call,
the real cost, from the provider's usage numbers and the committed prices, goes into the ledger file at once, so a
crash cannot lose a charge. A call that fails without usage numbers is charged at its worst case; a call the
provider rejected with an HTTP status is charged nothing (it is not billed). The ledger holds costs, token counts
and provider request IDs: never a key, never guest text.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from guestvoice.config import ROOT

LIVE_CONFIG = ROOT / "eval" / "live-runs.toml"
RUNS = ("L1", "L2", "L3", "reserve")


class CapReached(RuntimeError):
    """A paid call would pass a cap, so it was not sent."""


def load_config(path: Path = LIVE_CONFIG) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def read_entries(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@dataclass
class Ledger:
    """One run's view of the shared ledger file. ``cap_usd`` is the run's cap; ``total_cap_usd`` covers all runs."""

    path: Path
    run: str
    cap_usd: float
    total_cap_usd: float
    entries: list[dict[str, Any]] = field(init=False)
    stopped: str = ""

    def __post_init__(self) -> None:
        if self.run not in RUNS:
            raise ValueError(f"unknown run {self.run!r}; expected one of {', '.join(RUNS)}")
        self.entries = read_entries(self.path)

    def spent(self, run: str | None = None) -> float:
        return round(sum(float(e["cost_usd"]) for e in self.entries if run is None or e["run"] == run), 8)

    def reserve(self, estimate_usd: float) -> None:
        """Raise CapReached, before anything is sent, when the worst case would pass a cap."""
        if self.stopped:
            raise CapReached(self.stopped)
        if self.spent(self.run) + estimate_usd > self.cap_usd:
            self.stopped = f"run {self.run} stopped at its cap of ${self.cap_usd:.2f}"
            raise CapReached(self.stopped)
        if self.spent() + estimate_usd > self.total_cap_usd:
            self.stopped = f"run {self.run} stopped at the total cap of ${self.total_cap_usd:.2f}"
            raise CapReached(self.stopped)

    def record(
        self,
        *,
        provider: str,
        model: str,
        cost_usd: float,
        usage: Mapping[str, Any],
        request_id: str = "",
        note: str = "",
    ) -> None:
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
            "run": self.run,
            "provider": provider,
            "model": model,
            "cost_usd": round(cost_usd, 8),
            "usage": dict(usage),
            "request_id": request_id,
            "note": note,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.entries.append(entry)
        if self.spent(self.run) > self.cap_usd:
            self.stopped = f"run {self.run} passed its cap of ${self.cap_usd:.2f} on the last call"

    def done(self, part: str) -> bool:
        return any(e["note"] == f"part complete: {part}" for e in self.entries)

    def mark_done(self, part: str) -> None:
        self.record(provider="-", model="-", cost_usd=0.0, usage={}, note=f"part complete: {part}")


# --- Prices (eval/live-runs.toml) ----------------------------------------------------------------------------


def claude_cost(usage: Mapping[str, Any], prices: Mapping[str, Any]) -> float:
    """Dollars for one Claude call. Cache tokens are charged at the cache-write rate (the higher one)."""
    tokens_in = int(usage.get("input_tokens") or 0)
    cached = int(usage.get("cache_creation_input_tokens") or 0) + int(usage.get("cache_read_input_tokens") or 0)
    if tokens_in + cached > int(prices["priced_up_to_input_tokens"]):
        raise ValueError("prompt longer than the price tier in eval/live-runs.toml")
    billed_in = tokens_in + cached * float(prices["cache_write_multiplier"])
    out = int(usage.get("output_tokens") or 0)
    return billed_in * float(prices["input_per_mtok"]) / 1e6 + out * float(prices["output_per_mtok"]) / 1e6


def claude_worst_case(prompt_chars: int, image_pixels: int, max_tokens: int, prices: Mapping[str, Any]) -> float:
    """An upper bound: two characters per token (real text is near four), images at one token per 500 pixels."""
    tokens_in = prompt_chars / 2 + image_pixels / 500
    return tokens_in * float(prices["input_per_mtok"]) / 1e6 + max_tokens * float(prices["output_per_mtok"]) / 1e6


def stt_cost(usage: Mapping[str, Any], prices: Mapping[str, Any]) -> float:
    """Dollars for one transcription, from the usage the provider returns (tokens or seconds)."""
    if usage.get("type") == "tokens":
        return (
            int(usage.get("input_tokens") or 0) * float(prices["input_per_mtok"]) / 1e6
            + int(usage.get("output_tokens") or 0) * float(prices["output_per_mtok"]) / 1e6
        )
    if usage.get("type") == "duration":
        return float(usage.get("seconds") or 0) / 60 * float(prices["per_minute_usd"])
    raise ValueError("transcription usage has no known type")


def stt_worst_case(seconds: float, prices: Mapping[str, Any]) -> float:
    """Three times the per-minute price, plus a full 500-token transcript at the output price."""
    return 3 * seconds / 60 * float(prices["per_minute_usd"]) + 500 * float(prices["output_per_mtok"]) / 1e6
