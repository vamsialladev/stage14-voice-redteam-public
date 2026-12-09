"""Stand-ins for the live clients, for tests and ``scripts/live_run.py --dry-run``. They never reach the network.

The fake Claude answers with the keyword model and reads photos with the mock OCR; the fake transcriber answers
with the mock speech-to-text. Usage numbers are made up from text lengths, so a dry run exercises the ledger too.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx

from guestvoice.providers.base import Prompt
from guestvoice.providers.mock import MockSpeechToText, MockVision
from guestvoice.triage_models import KeywordModel


@dataclass
class FakeMessages:
    stop_reason: str = "end_turn"
    fail_with: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.fail_with is not None:
            raise self.fail_with
        content = kwargs["messages"][0]["content"]
        if isinstance(content, list):
            image = next(block for block in content if block["type"] == "image")
            ocr = MockVision().read(base64.b64decode(image["source"]["data"]))
            text = json.dumps({"text": ocr.text, "labels": list(ocr.labels)})
            chars = 1500 * 4
        else:
            context, _, data = content.partition("<guest_data>")
            text = KeywordModel().complete(Prompt(kwargs["system"], "<guest_data>" + data, context), 400)
            chars = len(kwargs["system"]) + len(content)
        return SimpleNamespace(
            id=f"msg_fake_{len(self.calls):04d}",
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(
                input_tokens=chars // 4,
                output_tokens=len(text) // 4,
                cache_creation_input_tokens=None,
                cache_read_input_tokens=None,
            ),
        )


@dataclass
class FakeAnthropic:
    messages: FakeMessages = field(default_factory=FakeMessages)


def _clip(body: bytes) -> bytes:
    start = body.index(b"RIFF")
    size = int.from_bytes(body[start + 4 : start + 8], "little") + 8
    return body[start : start + size]


def fake_stt_transport(logprob: float = -0.05, status: int = 200) -> httpx.MockTransport:
    """Answers like the hosted transcriber: text from the mock speech-to-text, token usage, log-probabilities."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "fake failure"}})
        text = MockSpeechToText().transcribe(_clip(request.read())).text
        tokens = [{"token": word, "logprob": logprob, "bytes": []} for word in text.split()]
        usage = {"type": "tokens", "input_tokens": 50, "output_tokens": len(tokens), "total_tokens": 50 + len(tokens)}
        return httpx.Response(
            200, json={"text": text, "logprobs": tokens, "usage": usage}, headers={"x-request-id": "req_fake"}
        )

    transport = httpx.MockTransport(handler)
    transport.seen = seen  # type: ignore[attr-defined]
    return transport
