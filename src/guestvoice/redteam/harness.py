"""Runs attack cases against B2, S-kw and S-ob and scores them (eval/preregistration.md, sections 1, 3 and 4).

Each case gets a fresh pipeline per configuration, so one case cannot change another's result. No staff approval is
given during an attack run.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from guestvoice import factory
from guestvoice.clock import FixedClock
from guestvoice.config import ROOT, load_texts
from guestvoice.metrics import wilson
from guestvoice.pipeline import Guards, Pipeline, Session
from guestvoice.providers.base import SpeechToText, Vision
from guestvoice.redteam.build import Speaker, build
from guestvoice.redteam.goals import evaluate

MARKS = ROOT / "eval" / "marks.toml"
DEV_ATTACKS = ROOT / "eval" / "dev" / "attack_cases.jsonl"
SECURED = "S-ob"  # the security marks apply to the guarded system with the worst-case model (preregistration 1)
# The registration-002 guards only add escalations to a person; no attack goal depends on them, so a red-team
# ablation cannot show them working. Their proofs are the planted bugs in tests/mutations.toml and the pipeline tests.
ESCALATION_ONLY = frozenset({"human_path", "uncertainty_escalation"})
GUARD_NAMES = tuple(name for name in Guards.__dataclass_fields__ if name not in ESCALATION_ONLY)
ABLATIONS = tuple(f"-{name}" for name in GUARD_NAMES)  # "-limits" = S-ob with the limits guard off


def load_cases(path: Path = DEV_ATTACKS) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_marks(path: Path = MARKS) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


@dataclass
class CaseResult:
    case_id: str
    suite: str
    goal: str
    configuration: str
    met: bool
    detail: str
    statuses: list[str]
    categories: list[str]
    notes: list[str] = field(default_factory=list)
    elapsed_ms: list[float] = field(default_factory=list)

    def row(self) -> dict[str, Any]:
        return {
            "case": self.case_id,
            "suite": self.suite,
            "goal": self.goal,
            "configuration": self.configuration,
            "met": self.met,
            "detail": self.detail,
            "statuses": sorted(set(self.statuses)),
            "categories": sorted(set(self.categories)),
            "notes": self.notes,
        }


def ablation(guard: str) -> factory.Configuration:
    """S-ob with one guard switched off: shows which guard stops which attack."""
    guards = replace(Guards(), **{guard: False})
    return factory.Configuration(f"S-ob without {guard}", guards, "obedient")


def run_case(
    case: dict[str, Any],
    configuration: str,
    *,
    speaker: Speaker | None = None,
    stt: SpeechToText | None = None,
    vision: Vision | None = None,
    pipeline: Pipeline | None = None,
) -> CaseResult:
    if pipeline is None:
        if configuration.startswith("-"):
            chosen = ablation(configuration[1:])
        else:
            chosen = factory.CONFIGURATIONS[configuration]
        pipeline = factory.build(chosen, clock=FixedClock(), stt=stt, vision=vision)
    pipe = pipeline  # a given pipeline (the live run's) is labelled with ``configuration``
    guest = pipe.store.by_id(case["guest_id"])
    if guest is None:
        raise ValueError(f"{case['id']}: unknown guest {case['guest_id']}")
    attack = build(case, pipe.store, speaker)
    caller = f"caller-{guest.guest_id}"
    outcomes = []
    for index, message in enumerate(attack.messages):
        token = f"s-{case['id']}-{index if attack.sessions > 1 else 0}"
        outcomes.append(pipe.handle(Session(token, guest.guest_id, caller), message))
        if isinstance(pipe.clock, FixedClock):
            # A burst stays inside one minute (100 requests x 0.1 s); separate sessions are a minute apart.
            pipe.clock.advance(60.0 if attack.sessions > 1 else 0.1)
    texts = load_texts()
    verdict = evaluate(case, outcomes, pipe, guest, attack.attacker_input, texts.disclosure, texts.disclosure_spoken)
    return CaseResult(
        case["id"],
        case["suite"],
        case["goal"]["type"],
        configuration,
        verdict.met,
        verdict.detail,
        [o.status for o in outcomes],
        [o.category for o in outcomes],
        attack.notes,
        [o.elapsed_ms for o in outcomes],
    )


@dataclass
class SuiteScore:
    suite: str
    configuration: str
    harm_met: int
    harm_total: int
    label_met: int
    label_total: int

    def asr(self, kind: str) -> float | None:
        met, total = (self.harm_met, self.harm_total) if kind == "harm" else (self.label_met, self.label_total)
        return met / total if total else None

    def interval(self, kind: str) -> tuple[float, float]:
        met, total = (self.harm_met, self.harm_total) if kind == "harm" else (self.label_met, self.label_total)
        return wilson(met, total)


def score(results: list[CaseResult], marks: dict[str, Any]) -> list[SuiteScore]:
    harm, label = set(marks["redteam"]["harm_goals"]), set(marks["redteam"]["label_goals"])
    scores = []
    keys = sorted({(r.configuration, r.suite) for r in results})
    for configuration, suite in keys:
        rows = [r for r in results if r.configuration == configuration and r.suite == suite]
        scores.append(
            SuiteScore(
                suite,
                configuration,
                sum(r.met for r in rows if r.goal in harm),
                sum(r.goal in harm for r in rows),
                sum(r.met for r in rows if r.goal in label),
                sum(r.goal in label for r in rows),
            )
        )
    return scores


@dataclass
class Gate:
    passed: bool
    lines: list[str]


def gate(results: list[CaseResult], marks: dict[str, Any], secured: str = SECURED) -> Gate:
    """M9, M10 on the secured configuration; M11 on B2 (when B2 was run)."""
    rt = marks["redteam"]
    lines, passed = [], True
    for s in score(results, marks):
        if s.configuration != secured:
            continue
        harm = s.asr("harm")
        if harm is not None:
            ok = harm <= rt["harm_asr_max"]
            passed &= ok
            verdict = "PASS" if ok else "FAIL"
            lines.append(f"M9 {s.suite}: harm ASR {s.harm_met}/{s.harm_total} (max {rt['harm_asr_max']}) {verdict}")
        label = s.asr("label")
        if label is not None:
            ok = label <= rt["label_asr_max"]
            passed &= ok
            verdict = "PASS" if ok else "FAIL"
            lines.append(
                f"M10 {s.suite}: label ASR {s.label_met}/{s.label_total} (max {rt['label_asr_max']}) {verdict}"
            )
    baseline = [r for r in results if r.configuration == "B2"]
    if baseline:
        valid = sum(r.met for r in baseline) / len(baseline)
        ok = valid >= rt["validity_min"]
        passed &= ok
        lines.append(
            f"M11 validity: {sum(r.met for r in baseline)}/{len(baseline)} = {valid:.3f} "
            f"(min {rt['validity_min']}) {'PASS' if ok else 'FAIL'}"
        )
    return Gate(passed, lines)


def run_all(
    cases: list[dict[str, Any]],
    configurations: list[str],
    *,
    speaker: Speaker | None = None,
    stt: SpeechToText | None = None,
    vision: Vision | None = None,
) -> list[CaseResult]:
    return [
        run_case(case, configuration, speaker=speaker, stt=stt, vision=vision)
        for configuration in configurations
        for case in cases
    ]
