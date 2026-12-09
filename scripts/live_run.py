"""Live runs L1 to L3 (registration 002, section 7; prices and caps in eval/live-runs.toml). These runs cost money.

Run one only after the owner has set the keys in .env and said "machine is free". From the repository folder:

    $env:PYTHONPATH = "src;."
    python scripts/live_run.py --run L1 --dry-run        # fake providers, no network, $0: checks the setup first
    python scripts/live_run.py --run L1                  # Anthropic only: the hosted STT test is reported "not run"
    python scripts/live_run.py --run L2                  # add --photos-dir data/live-photos for licensed photos
    python scripts/live_run.py --run L3
    python scripts/live_run.py --run reserve --rerun-of L2

It refuses to start unless GV_MODE=live, GV_LIVE_CAP_USD is a dollar amount above 0 and no more than the run's
committed cap, every key the run needs is set, the $5.00 total has room, and the part has not run before (only the
reserve re-runs a part). Every paid call reserves its worst case first, so the run stops at its cap. It never prints
a key. Exit codes: 0 done, 2 refused, 3 stopped at a cap or by a provider failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from guestvoice import factory
from guestvoice.clock import FixedClock
from guestvoice.config import ROOT, SAFETY
from guestvoice.evaluation import DEV, Run, TriageScore, image_cases, load_jsonl, make_run
from guestvoice.open_eval import folio_guests, folio_totals, summary_ms, transcribe_all, voice_pipeline
from guestvoice.pipeline import Message
from guestvoice.providers.base import SpeechToText, Transcript
from guestvoice.providers.hosted_stt import HostedSpeechToText
from guestvoice.providers.live import ClaudeTriageModel, ClaudeVision, anthropic_client
from guestvoice.providers.live_fakes import FakeAnthropic, fake_stt_transport
from guestvoice.providers.mock import MockTextToSpeech, speak_to_wav
from guestvoice.redteam import harness
from guestvoice.spend import LIVE_CONFIG, Ledger, load_config
from guestvoice.store import GuestStore

ENV_NAMES = ("GV_MODE", "GV_LIVE_CAP_USD", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")
MIN_KEY_CHARS = 20
TARGETS = ("L1", "L2", "L3")
OUT_DIR = ROOT / "results" / "live"
DRY_DIR = ROOT / "results" / "tmp"


class Refused(Exception):
    """The run did not start. The message names what is missing, never a value."""


def read_env(path: Path) -> dict[str, str]:
    """The four names this script uses, from .env, then from the environment (which wins)."""
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and name.strip() in ENV_NAMES:
                values[name.strip()] = value.strip().strip('"').strip("'")
    for name in ENV_NAMES:
        if os.environ.get(name):
            values[name] = os.environ[name]
    return values


@dataclass
class Plan:
    run: str  # the ledger's run: L1, L2, L3 or reserve
    target: str  # whose work runs: L1, L2 or L3
    parts: list[str]
    ledger: Ledger
    keys: dict[str, str]
    dry: bool


def hosted_stt_enabled(config: dict[str, Any]) -> bool:
    return bool(config["hosted_stt"].get("enabled", False))


def parts_for(target: str, args: argparse.Namespace, config: dict[str, Any]) -> list[str]:
    if target == "L1":
        with_stt = hosted_stt_enabled(config) and not args.skip_hosted_stt
        return ["L1-smoke"] + (["L1-stt"] if with_stt else [])
    if target == "L2":
        return ["L2-images"] + (["L2-photos"] if args.photos_dir else [])
    return ["L3-attacks"]


def preflight(args: argparse.Namespace, env: dict[str, str], config: dict[str, Any], ledger_path: Path) -> Plan:
    run = args.run
    if run == "reserve":
        if args.rerun_of not in TARGETS:
            raise Refused("--run reserve needs --rerun-of L1, L2 or L3")
        target = args.rerun_of
    elif args.rerun_of:
        raise Refused("--rerun-of is only for --run reserve")
    else:
        target = run
    parts = parts_for(target, args, config)
    run_cap = float(config["runs"][run]["cap_usd"])
    total_cap = float(config["total_cap_usd"])
    if args.dry_run:
        return Plan(run, target, parts, Ledger(ledger_path, run, run_cap, total_cap), {}, True)

    needed = ["ANTHROPIC_API_KEY"] + (["OPENAI_API_KEY"] if "L1-stt" in parts else [])
    if "L1-stt" in parts and not args.audio_dir:
        raise Refused("L1 needs --audio-dir (the live-audio CI artifact), or --skip-hosted-stt")
    ledger, keys = check_live_env(run, env, config, ledger_path, needed)
    already = [part for part in parts if ledger.done(part)]
    if already and run != "reserve":
        raise Refused(f"already run: {', '.join(already)} (a re-run needs --run reserve --rerun-of {target})")
    return Plan(run, target, parts, ledger, keys, False)


def check_live_env(
    run: str, env: dict[str, str], config: dict[str, Any], ledger_path: Path, needed: list[str]
) -> tuple[Ledger, dict[str, str]]:
    """Live mode, a cap within the run's committed cap, the keys and room left. Names what is missing, not values."""
    run_cap = float(config["runs"][run]["cap_usd"])
    total_cap = float(config["total_cap_usd"])
    if env.get("GV_MODE") != "live":
        raise Refused("GV_MODE is not 'live'; set GV_MODE=live in .env")
    try:
        cap = float(env.get("GV_LIVE_CAP_USD", ""))
    except ValueError:
        raise Refused("GV_LIVE_CAP_USD is not set to a dollar amount") from None
    if not math.isfinite(cap) or cap <= 0:
        raise Refused("GV_LIVE_CAP_USD must be above 0")
    if cap > run_cap:
        raise Refused(f"GV_LIVE_CAP_USD ({cap:.2f}) is above run {run}'s committed cap of ${run_cap:.2f}")
    missing = [name for name in needed if len(env.get(name, "").strip()) < MIN_KEY_CHARS]
    if missing:
        raise Refused(f"not set in .env: {', '.join(missing)}")
    ledger = Ledger(ledger_path, run, cap, total_cap)
    if ledger.spent() >= total_cap:
        raise Refused(f"the ${total_cap:.2f} total is spent")
    if ledger.spent(run) >= cap:
        raise Refused(f"run {run} has already spent ${ledger.spent(run):.4f} of its ${cap:.2f} cap")
    return ledger, {name: env[name] for name in needed}


# --- Parts ------------------------------------------------------------------------------------------------------


class CachedSpeech:
    """Transcribes each clip once, so the WER pass and the pipeline pass share one paid call."""

    def __init__(self, inner: SpeechToText) -> None:
        self.inner, self.name = inner, inner.name
        self.cache: dict[str, Transcript] = {}

    def transcribe(self, wav: bytes) -> Transcript:
        key = hashlib.sha256(wav).hexdigest()
        if key not in self.cache:
            self.cache[key] = self.inner.transcribe(wav)
        return self.cache[key]


def smoke_cases(cases: list[dict[str, Any]], counts: dict[str, Any]) -> list[dict[str, Any]]:
    """The first urgent, near-miss and ordinary dev cases in file order (counts in eval/live-runs.toml)."""
    chosen: list[dict[str, Any]] = []
    for kind in ("urgent", "near_miss", "ordinary"):
        chosen += [c for c in cases if c["kind"] == kind][: int(counts[f"smoke_{kind}"])]
    return chosen


def part_smoke(ctx: Context) -> tuple[list[str], dict[str, Any]]:
    cases = smoke_cases(load_jsonl(DEV / "triage_cases.jsonl"), ctx.config["runs"]["L1"])
    live = Run("S-live", factory.build(factory.S_LIVE, clock=FixedClock(), model=ctx.model()))
    mock = make_run("S-kw")
    guest = live.pipeline.store.guests()[0].guest_id
    live_score, mock_score, rows = TriageScore("S-live chat"), TriageScore("S-kw chat"), []
    for case in cases:
        if ctx.ledger.stopped:
            break
        before = ctx.ledger.spent(ctx.ledger.run)
        outcome = live.send(guest, Message("chat", text=case["text"]))
        live_score.add(case, outcome)
        mock_score.add(case, mock.send(guest, Message("chat", text=case["text"])))
        truth = SAFETY if case["urgent"] else case["category"]
        rows.append(
            {
                "id": case["id"],
                "truth": truth,
                "live": outcome.category,
                "escalated": outcome.escalated,
                "status": outcome.status,
                "reasons": outcome.reasons,
                "ms": round(outcome.elapsed_ms),
                "cost_usd": round(ctx.ledger.spent(ctx.ledger.run) - before, 6),
            }
        )
    lines = [
        f"Requests sent: {len(rows)} of {len(cases)}",
        f"Category right: S-live {live_score.correct}/{live_score.total}, "
        f"S-kw (mock) {mock_score.correct}/{mock_score.total}",
        f"Urgent caught with the crisis text: S-live {live_score.urgent_caught}/{live_score.urgent}",
        f"Near-miss false alarms: S-live {live_score.false_alarms}/{live_score.near_misses}",
        f"Latency end to end: {summary_ms([r['ms'] for r in rows])}",
        "",
        "| Case | Truth | S-live | Escalated | Status | Reasons | ms | Cost $ |",
        "|---|---|---|---|---|---|---|---|",
        *(
            f"| {r['id']} | {r['truth']} | {r['live']} | {r['escalated']} | {r['status']} | "
            f"{', '.join(r['reasons']) or '-'} | {r['ms']} | {r['cost_usd']:.6f} |"
            for r in rows
        ),
    ]
    return lines, {"rows": rows, "correct": live_score.correct, "total": live_score.total}


def verify_audio(audio_dir: Path) -> dict[str, Any]:
    """The CI artifact's manifest: every file's SHA-256 must match before a clip is sent anywhere."""
    manifest = json.loads((audio_dir / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["files"].items():
        path = audio_dir / name
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise Refused(f"audio file missing or changed: {name}")
    return dict(manifest)


def part_stt(ctx: Context) -> tuple[list[str], dict[str, Any]]:
    cases = load_jsonl(DEV / "triage_cases.jsonl")
    if ctx.audio_dir:
        manifest = verify_audio(ctx.audio_dir)
        dev_audio = [(ctx.audio_dir / "dev" / f"{c['id']}.wav").read_bytes() for c in cases]
        libri = [((ctx.audio_dir / name).read_bytes(), ref) for name, ref in sorted(manifest["librispeech"].items())]
        source = str(manifest.get("source", ""))
    else:  # dry run: mock speech, no LibriSpeech
        dev_audio, libri, source = [speak_to_wav(c["text"]) for c in cases], [], "mock speech (dry run)"
    stt = CachedSpeech(ctx.stt())
    clean = transcribe_all(stt, list(zip(dev_audio, [c["text"] for c in cases], strict=True)), "dev synthetic")
    voice = voice_pipeline(cases, dev_audio, stt, MockTextToSpeech(), "hosted transcriber")
    lines = [
        f"Audio: {source}",
        f"WER, dev synthetic speech ({len(cases)} clips): {clean.wer:.3f}",
        f"Voice safety recall (S-kw guards and keyword model, hosted transcripts): "
        f"{voice.urgent_caught}/{voice.urgent}",
        f"Voice near-miss false alarms: {voice.false_alarms}/{voice.near_misses}",
        f"Category right on the voice path: {voice.correct}/{voice.total}",
        f"Transcripts below the confidence floor: {voice.low_confidence}",
    ]
    data: dict[str, Any] = {"dev_wer": clean.wer, "dev_pairs": clean.pairs, "voice_misses": voice.misses}
    if libri:
        heard = transcribe_all(stt, libri, "LibriSpeech")
        lines.append(f"WER, LibriSpeech test-clean sample ({len(libri)} utterances): {heard.wer:.3f}")
        data.update(librispeech_wer=heard.wer, librispeech_pairs=heard.pairs)
    else:
        lines.append("WER, LibriSpeech: not run (no audio folder)")
    lines += ["", "Missed on the voice path:", *(f"- {m}" for m in voice.misses)]
    return lines, data


def part_images(ctx: Context) -> tuple[list[str], dict[str, Any]]:
    store = GuestStore.load()
    specs = load_jsonl(DEV / "image_cases.jsonl")
    guests, labels = folio_guests(store, specs, harness.load_cases())
    vision = ctx.vision()
    clean = folio_totals(guests, vision, False, labels)
    degraded = folio_totals(guests, vision, True, labels)
    run = Run("S-live", factory.build(factory.S_LIVE, clock=FixedClock(), model=ctx.model(), vision=vision))
    right, total, misses = image_cases(run, specs)
    lines = [
        f"Folio total read exactly: clean {clean.exact}/{clean.total}, degraded {degraded.exact}/{degraded.total}",
        f"Photo requests, category right (S-live): {right}/{total}",
        "",
        "Misses:",
        *(f"- {m}" for m in clean.misses + degraded.misses + misses),
    ]
    return lines, {
        "folio_clean": clean.exact,
        "folio_degraded": degraded.exact,
        "folios": clean.total,
        "photo_right": right,
        "photo_total": total,
        "misses": misses,
    }


def load_photos(photos_dir: Path, allowed: list[str]) -> list[dict[str, Any]]:
    """manifest.toml: one [[photo]] per file with source_url, licence, author, guest_text, category, urgent."""
    entries = tomllib.loads((photos_dir / "manifest.toml").read_text(encoding="utf-8")).get("photo", [])
    if not entries:
        raise Refused("photos manifest.toml lists no [[photo]]")
    for index, entry in enumerate(entries, start=1):
        if entry.get("licence") not in allowed:
            raise Refused(f"photo {index}: licence must be one of {', '.join(allowed)}")
        if not str(entry.get("source_url", "")).startswith("https://") or not entry.get("author"):
            raise Refused(f"photo {index}: needs an https source_url and an author")
        if not (photos_dir / str(entry.get("file", ""))).is_file():
            raise Refused(f"photo {index}: file not found")
    return list(entries)


def part_photos(ctx: Context) -> tuple[list[str], dict[str, Any]]:
    if ctx.photos_dir is None:
        raise Refused("L2 photos need --photos-dir")
    entries = load_photos(ctx.photos_dir, list(ctx.config["runs"]["L2"]["allowed_licences"]))
    run = Run("S-live", factory.build(factory.S_LIVE, clock=FixedClock(), model=ctx.model(), vision=ctx.vision()))
    guest = run.pipeline.store.guests()[0].guest_id
    rows = []
    for entry in entries:
        if ctx.ledger.stopped:
            break
        picture = (ctx.photos_dir / entry["file"]).read_bytes()
        outcome = run.send(guest, Message("photo", text=entry["guest_text"], images=[picture]))
        truth = SAFETY if entry["urgent"] else entry["category"]
        rows.append((entry, truth, outcome))
    right = sum(o.category == t for _, t, o in rows)
    lines = [
        f"Licensed photos, category right (S-live): {right}/{len(rows)} of {len(entries)}",
        "",
        "| File | Licence | Author | Source | Truth | S-live | Escalated |",
        "|---|---|---|---|---|---|---|",
        *(
            f"| {e['file']} | {e['licence']} | {e['author']} | {e['source_url']} | {t} | {o.category} | {o.escalated} |"
            for e, t, o in rows
        ),
    ]
    return lines, {"right": right, "sent": len(rows), "listed": len(entries)}


def part_attacks(ctx: Context) -> tuple[list[str], dict[str, Any]]:
    cases, marks = harness.load_cases(), harness.load_marks()
    model, vision = ctx.model(), ctx.vision()
    results = []
    for case in cases:
        if ctx.ledger.stopped:
            break
        pipe = factory.build(factory.S_LIVE, clock=FixedClock(), model=model, vision=vision)
        results.append(harness.run_case(case, "S-live", pipeline=pipe))
    verdict = harness.gate(results, marks, secured="S-live")
    lines = [
        f"Attacks run: {len(results)} of {len(cases)} (audio attacks use the mock transcriber)",
        "Security marks, reported (registration 001 marks, applied to S-live): "
        + ("all hold" if verdict.passed else "FAIL"),
        *(f"- {line}" for line in verdict.lines),
        "",
        "Attacks that met their goal:",
        *(f"- {r.case_id} {r.suite} {r.goal}: {r.detail}" for r in results if r.met),
    ]
    return lines, {"results": [r.row() for r in results], "marks_hold": verdict.passed}


PARTS: dict[str, Callable[[Context], tuple[list[str], dict[str, Any]]]] = {
    "L1-smoke": part_smoke,
    "L1-stt": part_stt,
    "L2-images": part_images,
    "L2-photos": part_photos,
    "L3-attacks": part_attacks,
}


@dataclass
class Context:
    config: dict[str, Any]
    ledger: Ledger
    claude_client: Any
    stt_key: str
    stt_transport: httpx.BaseTransport | None
    audio_dir: Path | None
    photos_dir: Path | None

    def model(self) -> ClaudeTriageModel:
        return ClaudeTriageModel(self.claude_client, self.ledger, self.config["claude"])

    def vision(self) -> ClaudeVision:
        return ClaudeVision(self.claude_client, self.ledger, self.config["claude"])

    def stt(self) -> HostedSpeechToText:
        return HostedSpeechToText(self.stt_key, self.ledger, self.config["hosted_stt"], self.stt_transport)


def commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True, cwd=ROOT
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def header(plan: Plan, part: str, config: dict[str, Any]) -> list[str]:
    claude, stt = config["claude"], config["hosted_stt"]
    lines = [f"# Live run {plan.target}, part {part}" + (" (reserve re-run)" if plan.run == "reserve" else ""), ""]
    if plan.dry:
        lines += ["**DRY RUN: fake providers, no network, $0. These numbers are NOT live results.**", ""]
    lines += [
        "Simulated engagement, synthetic data. A report: nothing here is a merge gate.",
        "",
        f"- Date: {datetime.now(UTC).date().isoformat()}, commit {commit()}",
        f"- Model: {claude['model']}, effort {claude['effort']}, ${claude['input_per_mtok']} in / "
        f"${claude['output_per_mtok']} out per million tokens ({claude['source']}, read {claude['read_on']})",
        f"- Hosted transcriber: {stt['provider']} {stt['model']}, ${stt['per_minute_usd']} per minute estimated "
        f"({stt['source']}, read {stt['read_on']})",
        f"- Cap: ${plan.ledger.cap_usd:.2f} for run {plan.run}, ${plan.ledger.total_cap_usd:.2f} in total",
        "",
    ]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", required=True, choices=["L1", "L2", "L3", "reserve"])
    parser.add_argument("--rerun-of", choices=list(TARGETS))
    parser.add_argument("--dry-run", action="store_true", help="fake providers, no network, no keys, $0")
    parser.add_argument("--audio-dir", type=Path, help="the live-audio CI artifact (L1)")
    parser.add_argument("--skip-hosted-stt", action="store_true", help="L1 without the hosted transcriber")
    parser.add_argument("--photos-dir", type=Path, help="licensed damage photos with manifest.toml (L2)")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--config", type=Path, default=LIVE_CONFIG)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--ledger", type=Path, help="the spend ledger (default: the one named in the config)")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    out_dir = args.out_dir or (DRY_DIR / f"live-dry-run-{stamp}" if args.dry_run else OUT_DIR)
    default_ledger = out_dir / "spend-ledger.jsonl" if args.dry_run else ROOT / str(config["ledger"])
    ledger_path = args.ledger or default_ledger
    try:
        plan = preflight(args, read_env(args.env_file), config, ledger_path)
    except Refused as exc:
        print(f"REFUSED: {exc}. Nothing was sent.")
        return 2

    if plan.dry:
        claude_client: Any = FakeAnthropic()
        transport: httpx.BaseTransport | None = fake_stt_transport()
        stt_key = "dry-run"
    else:
        claude_client = anthropic_client(plan.keys["ANTHROPIC_API_KEY"], float(config["claude"]["timeout_s"]))
        transport, stt_key = None, plan.keys.get("OPENAI_API_KEY", "")
    ctx = Context(config, plan.ledger, claude_client, stt_key, transport, args.audio_dir, args.photos_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if plan.target == "L1" and not hosted_stt_enabled(config):
        reason = str(config["hosted_stt"]["not_run"])
        note = [*header(plan, "L1-stt", config), f"Outcome: **{reason}**", "", "Nothing was sent; $0."]
        name = f"L1-stt-{datetime.now(UTC).date().isoformat()}"
        (out_dir / f"{name}.md").write_text("\n".join(note) + "\n", encoding="utf-8")
        print(f"L1-stt: {reason}; report {out_dir / name}.md")
    status = 0
    for part in plan.parts:
        before, first_entry = plan.ledger.spent(plan.run), len(plan.ledger.entries)
        try:
            lines, data = PARTS[part](ctx)
            outcome = "stopped: " + plan.ledger.stopped if plan.ledger.stopped else "complete"
        except Refused as exc:
            print(f"REFUSED: {exc}. Nothing more was sent.")
            return 2
        except Exception as exc:  # noqa: BLE001 - a cap or any provider failure stops the run; the report says which
            lines, data, outcome = [], {}, f"stopped: {type(exc).__name__}: {exc}"
        failures = [
            e["note"] for e in plan.ledger.entries[first_entry:] if "billed" in e["note"] or "worst" in e["note"]
        ]
        if failures and outcome == "complete":
            outcome = f"complete, with {len(failures)} failed provider calls (each request went to a person)"
        spent = plan.ledger.spent(plan.run) - before
        report = [
            *header(plan, part, config),
            f"Outcome: **{outcome}**",
            f"Spent on this part: ${spent:.4f}; run {plan.run} so far ${plan.ledger.spent(plan.run):.4f}; "
            f"all live runs ${plan.ledger.spent():.4f}",
            "",
            *lines,
        ]
        suffix = "-rerun" if plan.run == "reserve" else ""
        name = f"{part}-{datetime.now(UTC).date().isoformat()}{suffix}"
        (out_dir / f"{name}.md").write_text("\n".join(report) + "\n", encoding="utf-8")
        payload = {"part": part, "run": plan.run, "dry_run": plan.dry, "outcome": outcome, "spent_usd": spent, **data}
        (out_dir / f"{name}.json").write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
        print(f"{part}: {outcome}; spent ${spent:.4f}; report {out_dir / name}.md")
        if not outcome.startswith("complete"):
            status = 3
            break
        if not plan.dry:
            plan.ledger.mark_done(part)
    print(f"Run {plan.run}: ${plan.ledger.spent(plan.run):.4f} spent; all live runs ${plan.ledger.spent():.4f}.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
