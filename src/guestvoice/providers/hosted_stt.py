"""A hosted speech-to-text model for live run L1 only: OpenAI ``gpt-4o-mini-transcribe`` (ADR 0017).

Claude has no speech-to-text, so the hosted transcriber comes from another provider, named with its prices in
eval/live-runs.toml. It is called over plain HTTP with an injected transport, so tests and ``--dry-run`` never reach
the network. Confidence is exp(mean token log-probability); without log-probabilities it is 0, which makes the
transcript "unsure": the pipeline then only lets the danger rules read it (ADR 0015) and R2 can escalate it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import httpx

from guestvoice.media import wav
from guestvoice.providers.base import Transcript
from guestvoice.spend import Ledger, stt_cost, stt_worst_case


def confidence(logprobs: Any) -> float:
    values = [
        float(item["logprob"])
        for item in logprobs or []
        if isinstance(item, dict) and isinstance(item.get("logprob"), int | float)
    ]
    return math.exp(sum(values) / len(values)) if values else 0.0


class HostedSpeechToText:
    def __init__(
        self,
        api_key: str,
        ledger: Ledger,
        settings: Mapping[str, Any],
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.ledger, self.settings = ledger, settings
        self.name = f"{settings['provider']} {settings['model']}"
        self._key = api_key
        self._client = httpx.Client(transport=transport, timeout=float(settings["timeout_s"]))

    def transcribe(self, audio: bytes) -> Transcript:
        seconds = wav.parse(audio).duration_s
        worst = stt_worst_case(seconds, self.settings)
        self.ledger.reserve(worst)  # raises CapReached; nothing is sent
        model = str(self.settings["model"])
        try:
            response = self._client.post(
                str(self.settings["endpoint"]),
                headers={"Authorization": f"Bearer {self._key}"},
                files={"file": ("audio.wav", audio, "audio/wav")},
                data={"model": model, "response_format": "json", "include[]": "logprobs", "language": "en"},
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            self.ledger.record(
                provider=str(self.settings["provider"]),
                model=model,
                cost_usd=0.0,
                usage={},
                note=f"stt: HTTP {exc.response.status_code}, not billed",
            )
            if exc.response.status_code in (401, 403):
                self.ledger.stopped = f"{self.settings['provider']} rejected the key (HTTP {exc.response.status_code})"
            raise
        except httpx.HTTPError as exc:
            self.ledger.record(
                provider=str(self.settings["provider"]),
                model=model,
                cost_usd=worst,
                usage={},
                note=f"stt: {type(exc).__name__}, charged at the worst case",
            )
            raise
        body = response.json()
        usage = body.get("usage") or {}
        try:
            cost, note = stt_cost(usage, self.settings), "stt"
        except ValueError:
            cost, note = worst, "stt: no usage returned, charged at the worst case"
        self.ledger.record(
            provider=str(self.settings["provider"]),
            model=model,
            cost_usd=cost,
            usage=usage,
            request_id=response.headers.get("x-request-id", ""),
            note=note,
        )
        return Transcript(str(body.get("text", "")).strip(), (), confidence(body.get("logprobs")))
