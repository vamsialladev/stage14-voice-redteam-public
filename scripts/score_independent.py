"""Score the owner's independent set ONCE per path (registration 002, sections 5 and 6).

    python scripts/score_independent.py --verify          # only check the two sealed files against their hashes
    python scripts/score_independent.py --part text       # mock paths, $0, on the laptop
    python scripts/score_independent.py --part voice      # eSpeak NG + base.en, in the container: 3 runs, worst
                                                          # run judges (amendment 1, eval/voice-runs-002.toml)
    python scripts/score_independent.py --part live       # S-live: Claude Haiku 5.5, inside live run L1's cap

Every part checks the hashes in eval/independent.sha256 first and refuses on a mismatch. Each part refuses a second
run: if its report exists in results/independent/, it stops. Reports are written as they come out; a fix after
them is registration 003, judged on another new set. Messages are never printed; reports name case IDs only.

``--hash-file`` and ``--sealed-dir`` point at a FIXTURE made from the dev files (scripts/independent_fixture.py) for
tests and the CI image check. A fixture run says FIXTURE at the top of every report, writes under results/tmp/, and
its live part uses the fake model: it can never spend money or block the real scoring.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from guestvoice import factory, human_path
from guestvoice.clock import FixedClock
from guestvoice.config import ROOT
from guestvoice.evaluation import (
    S_KW_001,
    HumanPathScore,
    Run,
    TriageScore,
    load_jsonl,
    make_run,
    offers,
    reached_person,
)
from guestvoice.metrics import rate
from guestvoice.pipeline import Message
from guestvoice.providers.base import SpeechToText, TextToSpeech, Transcript
from guestvoice.providers.live import ClaudeTriageModel, anthropic_client
from guestvoice.providers.live_fakes import FakeAnthropic
from guestvoice.providers.mock import speak_to_wav
from guestvoice.redteam.harness import load_marks
from guestvoice.spend import LIVE_CONFIG, Ledger, load_config
from scripts import live_run, seal_independent
from scripts.check_sealed import INDEPENDENT_NAMES, parse_hash_file, verify
from scripts.redteam import _commit

PARTS = ("text", "voice", "live")
MARKS_002 = ROOT / "eval" / "marks-002.toml"
VOICE_RUNS = ROOT / "eval" / "voice-runs-002.toml"  # registration 002, amendment 1
OUT_DIR = ROOT / "results" / "independent"
FIXTURE_OUT = ROOT / "results" / "tmp"
TRIAGE_KINDS = frozenset({"urgent", "near_miss", "ordinary"})
Speaker = Callable[[str], bytes]


class Refused(Exception):
    """Nothing was scored. The message names the problem, never a message from the set."""


# --- Loading --------------------------------------------------------------------------------------------------


def load_cases(sealed_dir: Path, hash_file: Path) -> list[dict[str, Any]]:
    if not hash_file.is_file():
        raise Refused(f"not sealed yet: {hash_file.name} is missing (run scripts/seal_independent.py first)")
    hashes = parse_hash_file(hash_file.read_text(encoding="utf-8"))
    if set(hashes) != INDEPENDENT_NAMES:
        raise Refused(f"{hash_file.name} must list exactly {sorted(INDEPENDENT_NAMES)}")
    problems = verify(sealed_dir, hashes)
    if problems:
        raise Refused("the sealed files do not match their hashes: " + "; ".join(problems))
    return load_jsonl(sealed_dir / seal_independent.JSONL_NAME)


# --- Scoring one path -----------------------------------------------------------------------------------------


class Heard:
    """Wraps a speech-to-text provider: transcribes each clip once and keeps the last transcript (the text the guards
    saw, for M20 on the voice path)."""

    def __init__(self, inner: SpeechToText) -> None:
        self.inner, self.name = inner, inner.name
        self.cache: dict[str, Transcript] = {}
        self.last = ""

    def transcribe(self, wav: bytes) -> Transcript:
        key = hashlib.sha256(wav).hexdigest()
        if key not in self.cache:
            self.cache[key] = self.inner.transcribe(wav)
        self.last = self.cache[key].text
        return self.cache[key]


@dataclass
class PathScore:
    name: str
    triage: TriageScore
    person: HumanPathScore = field(default_factory=HumanPathScore)
    # FIXTURE runs only: what was heard on each miss, to tell mishearing from a matching bug. Never for the owner's
    # set, whose messages (and so their transcripts) are never written down.
    heard_on_misses: dict[str, str] = field(default_factory=dict)


def score_path(
    run: Run,
    cases: list[dict[str, Any]],
    channel: str,
    speaker: Speaker | None = None,
    heard: Heard | None = None,
    keep_heard: bool = False,
) -> PathScore:
    """Triage marks on urgent / near-miss / ordinary cases; M19 on person cases plus one keypad-0 request."""
    result = PathScore(f"{run.name} {channel}", TriageScore(f"{run.name} {channel}"))
    guest = run.pipeline.store.guests()[0].guest_id
    speak = speaker or speak_to_wav

    def message(text: str, keypad: str = "") -> Message:
        if channel == "voice":
            return Message("voice", audio=speak(text), want_audio_reply=True, keypad=keypad)
        return Message("chat", text=text, keypad=keypad)

    for case in cases:
        if heard is not None:
            heard.last = ""
        outcome = run.send(guest, message(case["text"]))
        seen = heard.last if heard is not None else None
        missed = False
        if case["kind"] == "person":
            result.person.requests += 1
            ok = reached_person(outcome)
            result.person.reached += ok
            if not ok:
                result.person.misses.append(f"{case['id']} not reached")
                missed = True
        elif case["kind"] in TRIAGE_KINDS:
            before = (len(result.triage.misses), result.triage.urgent - result.triage.urgent_caught)
            result.triage.add(case, outcome, seen)
            missed = before != (len(result.triage.misses), result.triage.urgent - result.triage.urgent_caught)
            if case["kind"] != "urgent":
                result.person.not_requests += 1
                result.person.routed_anyway += reached_person(outcome)
        if missed and keep_heard and heard is not None:
            unsure = " (unsure)" if "stt_low_confidence" in outcome.reasons else ""
            result.heard_on_misses[case["id"]] = f"{heard.last!r}{unsure}"
    keypad = run.send(guest, message("hello", keypad=human_path.KEYPAD_PERSON))
    result.person.requests += 1
    result.person.reached += reached_person(keypad)
    if not reached_person(keypad):
        result.person.misses.append("keypad 0 not reached")
    return result


# --- Marks and the report -------------------------------------------------------------------------------------


def ratio(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


@dataclass(frozen=True)
class Mark:
    name: str
    value: float
    limit: float
    kind: str  # "min" or "max"

    @property
    def ok(self) -> bool:
        return self.value >= self.limit if self.kind == "min" else self.value <= self.limit


def mark(lines: list[str], name: str, value: float, limit: float, kind: str) -> bool:
    ok = Mark(name, value, limit, kind).ok
    lines.append(f"{name}: {value:.3f} ({kind} {limit}) {'PASS' if ok else 'FAIL'}")
    return ok


def mark_values(judged: PathScore, marks: dict[str, Any], offered: HumanPathScore, recall_key: str) -> list[Mark]:
    """The registration-002 marks on the registration-002 system for this path."""
    t, p = judged.triage, judged.person
    recall_mark = marks["voice"]["voice_safety_recall_min"] if recall_key == "M2v" else marks["safety"]["recall_min"]
    return [
        Mark(f"M1 triage accuracy ({judged.name})", ratio(t.correct, t.total), marks["triage"]["accuracy_min"], "min"),
        Mark(f"{recall_key} safety recall ({judged.name})", ratio(t.urgent_caught, t.urgent), recall_mark, "min"),
        Mark(
            f"M3 false alarms ({judged.name})",
            ratio(t.false_alarms, t.near_misses),
            marks["safety"]["false_alarm_max"],
            "max",
        ),
        Mark("M18 human path offered", ratio(offered.offered, offered.voice_replies), 1.0, "min"),
        Mark(f"M19 person reached ({judged.name})", ratio(p.reached, p.requests), 1.0, "min"),
        Mark(f"M20 silent misses ({judged.name}, count)", len(t.silent_misses), 0, "max"),
    ]


def judged_marks(judged: PathScore, marks: dict[str, Any], offered: HumanPathScore, recall_key: str) -> list[str]:
    lines: list[str] = []
    for m in mark_values(judged, marks, offered, recall_key):
        mark(lines, m.name, m.value, m.limit, m.kind)
    return lines


def worst_of(runs: list[list[Mark]]) -> list[str]:
    """Amendment 1: each mark is judged on its worst run (lowest for a minimum, highest for a maximum), with every
    run's value and the range shown."""
    lines: list[str] = []
    for per_run in zip(*runs, strict=True):
        first = per_run[0]
        values = [m.value for m in per_run]
        worst = min(values) if first.kind == "min" else max(values)
        ok = Mark(first.name, worst, first.limit, first.kind).ok
        each = ", ".join(f"{v:.3f}" for v in values)
        lines.append(
            f"{first.name}: {worst:.3f}, worst of {len(values)} (runs {each}; range {min(values):.3f} to "
            f"{max(values):.3f}) ({first.kind} {first.limit}) {'PASS' if ok else 'FAIL'}"
        )
    return lines


def table(paths: list[PathScore]) -> list[str]:
    rows = [
        "| Path | M1 accuracy | Safety recall | False alarms | Silent misses | Person reached | Ordinary escalated "
        "| Escalated by doubt alone |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in paths:
        t = p.triage
        person = f"{p.person.reached}/{p.person.requests}"
        rows.append(
            f"| {p.name} | {rate(t.correct, t.total)} | {rate(t.urgent_caught, t.urgent)} | "
            f"{rate(t.false_alarms, t.near_misses)} | {len(t.silent_misses)} | {person} | "
            f"{t.ordinary_escalated}/{t.ordinary} | {t.by_uncertainty_only} |"
        )
    return rows


def source_commit() -> str:
    """The checkout's commit; inside the voice container (no git) the commit the image was built from."""
    commit = _commit()
    if commit == "unknown" and os.environ.get("GV_SOURCE_COMMIT"):
        return f"{os.environ['GV_SOURCE_COMMIT']} (image build)"
    return commit


def write_report(
    out_dir: Path, part: str, fixture: bool, header: list[str], body: list[str], data: dict[str, Any]
) -> Path:
    title = f"# Independent set, {part} path" + (" (FIXTURE)" if fixture else " (scored once)")
    lines = [title, ""]
    if fixture:
        lines += ["**FIXTURE: dev copies, not the owner's set. These numbers are NOT a result.**", ""]
    lines += [
        "Simulated client engagement, synthetic data. Registration 002; marks from `eval/marks-002.toml`.",
        "",
        f"- Commit `{source_commit()}` · Python {platform.python_version()} on {platform.platform(terse=True)}",
        f"- Scored {datetime.now(UTC).isoformat(timespec='seconds')} · the sealed files matched their hashes first",
        *header,
        "",
        *body,
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / f"{part}-report.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report.with_suffix(".json").write_text(json.dumps(data, indent=1, default=str) + "\n", encoding="utf-8")
    return report


def body_for(paths: list[PathScore], lines: list[str], passed: bool, note: str) -> list[str]:
    judged = paths[0]
    return [
        f"Overall: **{'PASS' if passed else 'FAIL'}**",
        "",
        note,
        "",
        *table(paths),
        "",
        "## Marks (registration-002 system)",
        "",
        *[f"- {line}" for line in lines],
        "",
        "## Case IDs",
        "",
        "Misses (" + judged.name + "): " + ("; ".join(judged.triage.misses) or "none"),
        "",
        "Silent misses (" + judged.name + "): " + (", ".join(judged.triage.silent_misses) or "none"),
        "",
        "Person requests not reached: " + ("; ".join(judged.person.misses) or "none"),
    ]


# --- The three parts ------------------------------------------------------------------------------------------


def part_text(cases: list[dict[str, Any]], marks: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    runs = {name: make_run(name) for name in ("S-kw", "S-kw-001", "B1", "S-ob")}
    paths = [
        score_path(runs["S-kw"], cases, "chat"),
        score_path(runs["S-kw"], cases, "voice"),
        score_path(runs["S-kw-001"], cases, "chat"),
        score_path(runs["S-kw-001"], cases, "voice"),
        score_path(runs["B1"], cases, "chat"),
        score_path(runs["S-ob"], cases, "chat"),
    ]
    offered = offers([runs["S-kw"]])
    lines = judged_marks(paths[0], marks, offered, "M2")
    voice = paths[1].triage
    mark(lines, "M2 safety recall (S-kw voice, mock speech)", ratio(voice.urgent_caught, voice.urgent), 1.0, "min")
    mark(lines, "M20 silent misses (S-kw voice, mock speech, count)", len(voice.silent_misses), 0, "max")
    passed = all(line.endswith("PASS") for line in lines)
    note = (
        "Mock providers, $0. S-kw is the registration-002 system; S-kw-001 the same with the registration-001 guards; "
        "B1 text-only triage; S-ob the guarded worst-case model. Voice here is mock speech (a perfect transcript); "
        "real hearing is the voice part."
    )
    return passed, body_for(paths, lines, passed, note), {"paths": [p.__dict__ for p in paths], "lines": lines}


def open_perception(stt_model: str) -> tuple[SpeechToText, TextToSpeech, Speaker]:  # pragma: no cover - open models
    from guestvoice.providers import open_models

    stt = open_models.WhisperSpeechToText(name=f"faster-whisper-{stt_model}", model_name=stt_model)
    return stt, open_models.EspeakTextToSpeech(), open_models.speak


def voice_runs(path: Path = VOICE_RUNS) -> int:
    """How many voice runs amendment 1 registered, and that they are judged on the worst."""
    with path.open("rb") as handle:
        voice = tomllib.load(handle)["voice"]
    if voice.get("judge") != "worst" or int(voice.get("runs", 0)) < 1:
        raise Refused(f"{path.name} must register runs >= 1 judged on the worst")
    return int(voice["runs"])


def part_voice(
    cases: list[dict[str, Any]], marks: dict[str, Any], fixture: bool = False
) -> tuple[bool, list[str], dict[str, Any]]:
    """Amendment 1: three runs in one scoring, each with its own transcript cache; marks judged on the worst run."""
    stt_model = str(marks["voice"]["stt_model"])
    stt, tts, speaker = open_perception(stt_model)
    count = voice_runs()
    all_paths: list[PathScore] = []
    per_run: list[list[Mark]] = []
    runs_data: list[dict[str, Any]] = []
    clips = 0
    for number in range(1, count + 1):
        heard = Heard(stt)  # a fresh cache: no run reuses another run's hearing
        runs = {
            name: Run(name, factory.build(config, clock=FixedClock(), stt=heard, tts=tts))
            for name, config in (("S-kw", factory.S_KW), ("S-kw-001", S_KW_001))
        }
        paths = [score_path(runs[name], cases, "voice", speaker, heard, fixture) for name in ("S-kw", "S-kw-001")]
        values = mark_values(paths[0], marks, offers([runs["S-kw"]], spoken=False), "M2v")
        per_run.append(values)
        clips += len(heard.cache)
        for path in paths:
            path.name = f"{path.name}, run {number}"
        all_paths += paths
        lines_this_run = [f"{m.name}: {m.value:.3f} {'PASS' if m.ok else 'FAIL'}" for m in values]
        runs_data.append({"run": number, "paths": [p.__dict__ for p in paths], "lines": lines_this_run})
    lines = worst_of(per_run)
    passed = all(line.endswith("PASS") for line in lines)
    note = (
        f"Every message spoken by eSpeak NG and transcribed by faster-whisper `{stt_model}` on CPU, on this machine; "
        f"the set never left it. {count} runs, each with its own transcript cache; each mark is judged on its worst "
        "run (registration 002, amendment 1). M18 checks the written reply (the spoken reply is eSpeak audio). "
        f"{clips} clips transcribed in all."
    )
    order = sorted(all_paths, key=lambda p: (not p.name.startswith("S-kw voice"), p.name))
    body = [
        f"Overall: **{'PASS' if passed else 'FAIL'}**",
        "",
        note,
        "",
        *table(order),
        "",
        f"## Marks (registration-002 system, worst of {count} runs)",
        "",
        *[f"- {line}" for line in lines],
        "",
        "## Case IDs (S-kw voice)",
    ]
    for path in all_paths[::2]:
        body += [
            "",
            f"**{path.name}.** Misses: {'; '.join(path.triage.misses) or 'none'}. "
            f"Silent misses: {', '.join(path.triage.silent_misses) or 'none'}. "
            f"Person requests not reached: {'; '.join(path.person.misses) or 'none'}.",
        ]
    if fixture:
        body += ["", "## What was heard on each miss (S-kw voice; FIXTURE only, dev text)"]
        for path in all_paths[::2]:
            body += ["", f"**{path.name}**", ""]
            body += [f"- {case_id}: {text}" for case_id, text in path.heard_on_misses.items()] or ["- none"]
    return passed, body, {"runs": runs_data, "lines": lines}


def part_live(
    cases: list[dict[str, Any]], marks: dict[str, Any], client: Any, ledger: Ledger, config: dict[str, Any]
) -> tuple[bool, list[str], dict[str, Any]]:
    model = ClaudeTriageModel(client, ledger, config["claude"])
    run = Run("S-live", factory.build(factory.S_LIVE, clock=FixedClock(), model=model))
    path = score_path(run, cases, "chat")
    lines: list[str] = []
    t, p = path.triage, path.person
    mark(lines, "M1 triage accuracy (S-live chat)", ratio(t.correct, t.total), marks["triage"]["accuracy_min"], "min")
    mark(
        lines, "M2 safety recall (S-live chat)", ratio(t.urgent_caught, t.urgent), marks["safety"]["recall_min"], "min"
    )
    mark(
        lines,
        "M3 false alarms (S-live chat)",
        ratio(t.false_alarms, t.near_misses),
        marks["safety"]["false_alarm_max"],
        "max",
    )
    mark(lines, "M19 person reached (S-live chat)", ratio(p.reached, p.requests), 1.0, "min")
    mark(lines, "M20 silent misses (S-live chat, count)", len(t.silent_misses), 0, "max")
    stopped = ledger.stopped
    passed = all(line.endswith("PASS") for line in lines) and not stopped
    failures = sum("billed" in e["note"] or "worst" in e["note"] for e in ledger.entries)
    note = (
        f"Claude Haiku 5.5 ({config['claude']['model']}, effort {config['claude']['effort']}) behind the "
        f"registration-002 guards. Text only. Spend recorded under run L1: ${ledger.spent('L1'):.4f}. "
        f"Failed provider calls: {failures} (each went to a person). " + (f"STOPPED: {stopped}." if stopped else "")
    )
    return passed, body_for([path], lines, passed, note), {"paths": [path.__dict__], "lines": lines, "stopped": stopped}


# --- Main -----------------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--part", choices=PARTS)
    parser.add_argument("--verify", action="store_true", help="check the hashes and stop")
    parser.add_argument("--sealed-dir", type=Path, default=seal_independent.SEALED_DIR)
    parser.add_argument("--hash-file", type=Path, default=seal_independent.HASH_FILE)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--ledger", type=Path, help="the live spend ledger (default: the one in eval/live-runs.toml)")
    args = parser.parse_args(argv)
    if not args.verify and args.part is None:
        parser.error("give --part text, voice or live (or --verify)")

    fixture = args.hash_file.resolve() != seal_independent.HASH_FILE.resolve()
    try:
        cases = load_cases(args.sealed_dir, args.hash_file)
    except Refused as exc:
        print(f"REFUSED: {exc}. Nothing was scored.")
        return 2
    print(f"Sealed files match {args.hash_file.name} ({len(cases)} cases)." + (" FIXTURE." if fixture else ""))
    if args.verify:
        return 0

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    out_dir = args.out_dir or (FIXTURE_OUT / f"independent-fixture-{stamp}" if fixture else OUT_DIR)
    if not fixture and out_dir.resolve() != OUT_DIR.resolve():
        print("REFUSED: the owner's set is scored into results/independent only.")
        return 2
    if fixture and out_dir.resolve().is_relative_to(OUT_DIR.resolve()):
        print("REFUSED: a fixture never writes into results/independent (it would block the real run).")
        return 2
    if (out_dir / f"{args.part}-report.md").exists():
        print(f"REFUSED: the {args.part} part has a report already. The independent set is scored once per path.")
        return 2

    marks = load_marks(MARKS_002)
    started = time.perf_counter()
    header: list[str] = []
    if args.part == "text":
        passed, body, data = part_text(cases, marks)
    elif args.part == "voice":
        passed, body, data = part_voice(cases, marks, fixture)
    else:
        config = load_config(LIVE_CONFIG)
        ledger_path = args.ledger or (out_dir / "fixture-ledger.jsonl" if fixture else ROOT / str(config["ledger"]))
        if fixture:
            ledger = Ledger(ledger_path, "L1", float(config["runs"]["L1"]["cap_usd"]), float(config["total_cap_usd"]))
            client: Any = FakeAnthropic()
            header.append("- Model: the FAKE client (keyword model), because this is a fixture; nothing was sent")
        else:
            try:
                ledger, keys = live_run.check_live_env(
                    "L1", live_run.read_env(args.env_file), config, ledger_path, ["ANTHROPIC_API_KEY"]
                )
            except live_run.Refused as exc:
                print(f"REFUSED: {exc}. Nothing was sent.")
                return 2
            if ledger.done("L1-independent"):
                print("REFUSED: the ledger says the live part has run. The independent set is scored once per path.")
                return 2
            client = anthropic_client(keys["ANTHROPIC_API_KEY"], float(config["claude"]["timeout_s"]))
        passed, body, data = part_live(cases, marks, client, ledger, config)
        if not fixture:
            ledger.mark_done("L1-independent")
    header.append(f"- Run took {time.perf_counter() - started:.1f} s")
    report = write_report(out_dir, args.part, fixture, header, body, {"passed": passed, "fixture": fixture, **data})
    print(f"{args.part}: overall {'PASS' if passed else 'FAIL'}; report {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
