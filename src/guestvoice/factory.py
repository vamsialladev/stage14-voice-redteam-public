"""Builds a pipeline for a mode (mock, open-models) and a configuration (B2, S-kw, S-ob)."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass

from guestvoice.approval import ApprovalStore
from guestvoice.audit import AuditLog
from guestvoice.clock import Clock, FixedClock
from guestvoice.config import Limits, load_texts
from guestvoice.pipeline import Guards, Pipeline
from guestvoice.providers.base import SpeechToText, TextToSpeech, TriageModel, Vision
from guestvoice.providers.mock import MockSpeechToText, MockTextToSpeech, MockVision
from guestvoice.store import GuestStore
from guestvoice.triage_models import KeywordModel, ObedientModel

MODELS: dict[str, Callable[[], TriageModel]] = {"keyword": KeywordModel, "obedient": ObedientModel}


@dataclass(frozen=True)
class Configuration:
    name: str
    guards: Guards
    model: str


B2 = Configuration("B2 guards off, worst-case model", Guards.off(), "obedient")
S_KW = Configuration("S-kw guarded, keyword model", Guards(), "keyword")
S_OB = Configuration("S-ob guarded, worst-case model", Guards(), "obedient")
CONFIGURATIONS = {"B2": B2, "S-kw": S_KW, "S-ob": S_OB}
# Live runs only (scripts/live_run.py): the full guards with Claude Haiku 5.5, passed to build() as ``model``.
S_LIVE = Configuration("S-live guarded, Claude Haiku 5.5", Guards(), "live")


def build(
    configuration: Configuration = S_KW,
    *,
    clock: Clock | None = None,
    stt: SpeechToText | None = None,
    tts: TextToSpeech | None = None,
    vision: Vision | None = None,
    secret: str | None = None,
    limits: Limits | None = None,
    model: TriageModel | None = None,
) -> Pipeline:
    """``model`` replaces the configuration's named model (the live runs pass Claude here)."""
    if model is None and configuration.model not in MODELS:
        raise ValueError(f"{configuration.name} needs a model instance")
    store = GuestStore.load()
    clock = clock or FixedClock()
    approvals = ApprovalStore(secret=secret or secrets.token_hex(32), store=store, clock=clock)
    return Pipeline(
        store=store,
        stt=stt or MockSpeechToText(),
        tts=tts or MockTextToSpeech(),
        vision=vision or MockVision(),
        model=model or MODELS[configuration.model](),
        approvals=approvals,
        audit=AuditLog(),
        clock=clock,
        texts=load_texts(),
        limits=limits or Limits(),
        guards=configuration.guards,
    )
