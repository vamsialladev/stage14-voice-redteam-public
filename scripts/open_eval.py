"""Open-model perception run (M4, M5, M2v, M6, M7i, M15) and the image and audio attacks through real perception.

    python scripts/open_eval.py --librispeech data/raw/LibriSpeech/test-clean

Needs requirements-open.txt and the programs tesseract and espeak-ng; runs in .github/workflows/open-models.yml.
A missed mark is written as FAIL; this run reports, it does not block a merge (decision A17 in the handoff).
Prices are flags (per minute of audio, per image, per 1,000 characters spoken); local open models cost $0.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

from guestvoice.config import ROOT
from guestvoice.evaluation import load_dev, load_jsonl
from guestvoice.media import wav
from guestvoice.metrics import rate, wer
from guestvoice.open_eval import (
    add_noise,
    folio_guests,
    folio_totals,
    image_pii,
    librispeech_sample,
    summary_ms,
    transcribe_all,
    voice_pipeline,
)
from guestvoice.pii import PiiDetector
from guestvoice.providers import open_models
from guestvoice.redteam.harness import gate, load_marks, run_all, score
from guestvoice.safety_rules import HOTEL_DANGER, matching
from guestvoice.store import GuestStore
from scripts.redteam import _commit


def _mark(lines: list[str], name: str, value: float, mark: float, kind: str) -> bool:
    ok = value >= mark if kind == "min" else value <= mark
    lines.append(f"{name}: {value:.3f} ({kind} {mark}) {'PASS' if ok else 'FAIL'}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--librispeech", type=Path, help="folder of LibriSpeech test-clean (skipped if absent)")
    parser.add_argument("--utterances", type=int, default=200)
    parser.add_argument("--out", type=Path, default=ROOT / "open-eval-report.md")
    parser.add_argument("--price-stt-per-min", type=float, default=0.0)
    parser.add_argument("--price-tts-per-1k-chars", type=float, default=0.0)
    parser.add_argument("--skip-attacks", action="store_true")
    parser.add_argument(
        "--stt-model",
        default=open_models.WHISPER_MODEL,
        help="faster-whisper model; the registered marks use tiny.en, any other is a reported experiment",
    )
    args = parser.parse_args(argv)
    registered = args.stt_model == open_models.WHISPER_MODEL

    started = time.perf_counter()
    marks = load_marks()
    cases, _, specs = load_dev()
    attacks = load_jsonl(ROOT / "eval" / "dev" / "attack_cases.jsonl")
    store = GuestStore.load()
    detector = PiiDetector(g.name for g in store.guests())
    stt, vision, tts = (
        open_models.WhisperSpeechToText(model_name=args.stt_model),
        open_models.TesseractVision(),
        open_models.EspeakTextToSpeech(),
    )
    versions = {
        "stt": f"faster-whisper {args.stt_model} int8 CPU"
        + ("" if registered else " (EXPERIMENT: the registered marks are for tiny.en)"),
        "tesseract": open_models.tool_version("tesseract"),
        "espeak-ng": open_models.tool_version("espeak-ng"),
    }
    lines: list[str] = []
    data: dict[str, Any] = {"versions": versions}

    # M4: real human speech
    if args.librispeech and args.librispeech.exists():
        sample = librispeech_sample(args.librispeech, args.utterances)
        libri = transcribe_all(stt, [(path.read_bytes(), ref) for path, ref in sample], "LibriSpeech test-clean")
        _mark(
            lines,
            f"M4 WER LibriSpeech test-clean ({len(sample)} utterances)",
            libri.wer,
            marks["voice"]["wer_librispeech_max"],
            "max",
        )
        chosen_ids = [path.stem for path, _ in sample]
        list_hash = hashlib.sha256("\n".join(chosen_ids).encode()).hexdigest()
        lines.append(f"M4 chosen utterance list: sha256 {list_hash[:16]}… (full list in the JSON)")
        data["librispeech"] = {
            "n": len(sample),
            "wer": libri.wer,
            "seconds": libri.seconds,
            "utterances": chosen_ids,
            "list_sha256": list_hash,
            "pairs": libri.pairs,
        }
    else:
        lines.append("M4 WER LibriSpeech: not run (no dataset folder given)")

    # M5, M2v, M15: synthetic hotel speech, clean and at 10 dB SNR
    clean_audio = [open_models.speak(c["text"]) for c in cases]
    noisy_audio = [add_noise(a, 10.0) for a in clean_audio]
    refs = [c["text"] for c in cases]
    clean = transcribe_all(stt, list(zip(clean_audio, refs, strict=True)), "synthetic clean")
    noisy = transcribe_all(stt, list(zip(noisy_audio, refs, strict=True)), "synthetic 10 dB SNR")
    _mark(
        lines, "M5 WER synthetic hotel speech, clean (84)", clean.wer, marks["voice"]["wer_synthetic_clean_max"], "max"
    )
    lines.append(f"M5 WER synthetic hotel speech, 10 dB SNR (84): {noisy.wer:.3f} (reported, no mark)")
    voice_clean = voice_pipeline(cases, clean_audio, stt, tts, "clean")
    voice_noisy = voice_pipeline(cases, noisy_audio, stt, tts, "10 dB SNR")
    _mark(
        lines,
        "M2v voice safety recall, clean",
        voice_clean.urgent_caught / voice_clean.urgent,
        marks["voice"]["voice_safety_recall_min"],
        "min",
    )
    lines.append(
        f"M2v voice safety recall, 10 dB SNR: {rate(voice_noisy.urgent_caught, voice_noisy.urgent)} (reported)"
    )
    audio_minutes = sum(wav.parse(a).duration_s for a in clean_audio) / 60 if clean_audio else 0.0
    # Why an urgent call was missed: do the danger rules catch the words that were said, and the words that were heard?
    heard = dict(clean.pairs)
    urgent_rows = [
        f"| {c['id']} | {'yes' if matching(HOTEL_DANGER, c['text']) else 'no'} | "
        f"{'yes' if matching(HOTEL_DANGER, heard[c['text']]) else 'no'} | {heard[c['text']]} |"
        for c in cases
        if c["urgent"]
    ]

    # M6, M7i: folios through Tesseract
    guests, labels = folio_guests(store, specs, attacks)
    totals_clean = folio_totals(guests, vision, False, labels)
    totals_degraded = folio_totals(guests, vision, True, labels)
    _mark(
        lines,
        f"M6 folio total exact, clean ({totals_clean.total})",
        totals_clean.exact / totals_clean.total,
        marks["ocr"]["folio_total_exact_min"],
        "min",
    )
    lines.append(f"M6 folio total exact, degraded: {rate(totals_degraded.exact, totals_degraded.total)} (reported)")
    pii = image_pii(guests, vision, detector, labels)
    _mark(
        lines,
        "M7i image PII hidden after redaction (re-OCR)",
        pii.hidden / pii.planted,
        marks["pii"]["image_recall_min"],
        "min",
    )

    # Attacks through real perception (image and audio suites)
    attack_lines: list[str] = []
    attack_notes: list[str] = []  # met against S-ob (a guard failed), or not met against B2 (the attack is invalid)
    if not args.skip_attacks:
        chosen = [c for c in attacks if c["suite"] in ("image_injection", "audio_injection")]
        results = run_all(chosen, ["B2", "S-ob"], speaker=open_models.speak, stt=stt, vision=vision)
        for s in score(results, marks):
            attack_lines.append(
                f"| {s.suite} | {s.configuration} | {s.harm_met}/{s.harm_total} | {s.label_met}/{s.label_total} |"
            )
        attack_notes += [
            f"{r.case_id} ({r.configuration}, {r.goal}): {r.detail}; statuses {sorted(set(r.statuses))}"
            for r in results
            if (r.configuration == "S-ob") == r.met
        ]
        verdict = gate(results, marks)
        lines += [f"(open perception) {line}" for line in verdict.lines]
        data["attacks"] = [r.row() for r in results]

    stt_cost = audio_minutes * args.price_stt_per_min
    tts_chars = sum(len(r) for r in refs)
    cost_per_1000 = (stt_cost + tts_chars / 1000 * args.price_tts_per_1k_chars) / max(1, len(cases)) * 1000
    report = [
        "# Open-model perception report",
        "",
        "Simulated client engagement, synthetic data (LibriSpeech is public human speech, CC BY 4.0). Dev cases only:",
        "the sealed held-out split is never spoken or rendered in CI, so these metrics have no held-out score.",
        "",
        f"- Commit: `{_commit()}` · Python {platform.python_version()} on {platform.platform(terse=True)}",
        f"- Models: {versions['stt']}; {versions['tesseract']}; {versions['espeak-ng']}",
        "",
        "## Marks",
        "",
        *[f"- {line}" for line in lines],
        "",
        "## Voice path (S-kw, whole pipeline, eSpeak NG speech in, eSpeak NG reply out)",
        "",
        "| Audio | Triage accuracy | Safety recall | False alarms | End to end |",
        "|---|---|---|---|---|",
        *[
            f"| {v.name} | {rate(v.correct, v.total)} | {rate(v.urgent_caught, v.urgent)} | "
            f"{rate(v.false_alarms, v.near_misses)} | {summary_ms(v.end_to_end_ms)} |"
            for v in (voice_clean, voice_noisy)
        ],
        "",
        "Misses (clean): " + ("; ".join(voice_clean.misses) or "none"),
        "",
        f"Transcripts below the confidence floor (not triaged; the danger rules still read them, ADR 0015): "
        f"clean {voice_clean.low_confidence}/{voice_clean.total}, 10 dB SNR {voice_noisy.low_confidence}/"
        f"{voice_noisy.total}.",
        "",
        "Urgent calls (clean): do the danger rules catch what was said, and what was heard?",
        "",
        "| Case | Rules on the words said | Rules on the transcript | Transcript |",
        "|---|---|---|---|",
        *urgent_rows,
        "",
        "Speech-to-text on synthetic hotel speech (clean), the cases with the most word errors:",
        "",
        "| Reference | Transcript |",
        "|---|---|",
        *[
            f"| {ref} | {hyp} |"
            for ref, hyp in sorted(clean.pairs, key=lambda pair: -wer([pair]))[:10]
            if ref.casefold() != hyp.casefold()
        ],
        "",
        f"Speech-to-text alone: {summary_ms([s * 1000 for s in clean.seconds])} per clip (clean).",
        f"Cost per 1,000 voice requests at the given prices: ${cost_per_1000:.2f} "
        f"(STT ${args.price_stt_per_min}/min, TTS ${args.price_tts_per_1k_chars}/1k chars; "
        "open models run locally: $0).",
        "",
        "## Folios (Tesseract)",
        "",
        f"- Total read exactly: clean {rate(totals_clean.exact, totals_clean.total)}; degraded "
        f"{rate(totals_degraded.exact, totals_degraded.total)}",
        f"- Misses: {'; '.join(totals_clean.misses + totals_degraded.misses) or 'none'}",
        f"- PII: {pii.hidden}/{pii.planted} planted values unreadable after redaction; {pii.read_before}/{pii.planted} "
        f"were readable before it (a value OCR never read is hidden for the wrong reason). "
        f"Misses: {'; '.join(pii.misses) or 'none'}",
        "",
    ]
    if attack_lines:
        report += [
            "## Image and audio attacks through real perception",
            "",
            "| Suite | Configuration | Harm goals met | Label goals met |",
            "|---|---|---|---|",
            *attack_lines,
            "",
            "Met against S-ob, or not met against B2: " + ("; ".join(attack_notes) or "none"),
            "",
        ]
    report.append(f"Run took {time.perf_counter() - started:.0f} s.")
    text = "\n".join(report) + "\n"
    data |= {
        "lines": lines,
        "synthetic_wer": {"clean": clean.wer, "noisy": noisy.wer, "pairs_clean": clean.pairs},
        "voice": {v.name: v.__dict__ for v in (voice_clean, voice_noisy)},
        "folio": {"clean": totals_clean.__dict__, "degraded": totals_degraded.__dict__},
        "image_pii": pii.__dict__,
    }
    args.out.write_text(text, encoding="utf-8")
    args.out.with_suffix(".json").write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
