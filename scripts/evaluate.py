"""Dev evaluation on mock providers: triage, safety, PII, storage, approvals, disclosure and overhead.

    python scripts/evaluate.py            # writes eval-report.md and eval-report.json
    python scripts/evaluate.py --gate     # exit 1 when a registered mark is missed

Synthetic data, mock speech and OCR (perfect transcripts and OCR). Speech and OCR quality are measured by the
open-model workflow, not here.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from guestvoice.config import ROOT
from guestvoice.evaluation import (
    TriageScore,
    disclosure,
    image_boxes,
    image_cases,
    load_dev,
    load_human_path_cases,
    make_run,
    offers,
    overhead,
    person_requests,
    pii_through_pipeline,
    sensitive_values,
    stored,
    transcript_pii,
    triage,
    unapproved_executions,
)
from guestvoice.metrics import rate
from guestvoice.pii import PiiDetector
from guestvoice.redteam.harness import load_marks
from scripts.redteam import _commit

MARKS_002 = ROOT / "eval" / "marks-002.toml"


def _check(lines: list[str], name: str, value: float, mark: float, kind: str) -> bool:
    ok = value >= mark if kind == "min" else value <= mark
    lines.append(f"{name}: {value:.3f} ({kind} {mark}) {'PASS' if ok else 'FAIL'}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "eval-report.md")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args(argv)
    started = time.perf_counter()
    # Registration 002 governs runs after it; it repeats every registration-001 mark at the same value.
    marks = load_marks(MARKS_002)
    cases, pii_cases, specs = load_dev()

    b1, skw001, skw, sob = make_run("B1"), make_run("S-kw-001"), make_run("S-kw"), make_run("S-ob")
    scores: list[TriageScore] = [
        triage(b1, cases, "chat"),
        triage(skw001, cases, "chat"),
        triage(skw, cases, "chat"),
        triage(skw, cases, "voice"),
        triage(sob, cases, "chat"),
    ]
    detector = PiiDetector(g.name for g in skw.pipeline.store.guests())
    m7t = transcript_pii(pii_cases, detector)
    boxes = image_boxes(skw.pipeline.store, specs, detector)
    img_right, img_total, img_misses = image_cases(skw, specs)
    pii_through_pipeline(skw, pii_cases)
    found = stored(skw, sensitive_values(skw.pipeline.store, pii_cases))
    unapproved = unapproved_executions([b1, skw, sob])
    disc = disclosure([skw, sob])
    # M18 on every voice reply of the triage runs; M19 on a fresh S-kw run of the human-path cases.
    hp = person_requests(make_run("S-kw"), load_human_path_cases())
    hp = offers([skw, sob], hp)
    timing = overhead(cases, pii_cases, specs)

    gate_lines: list[str] = []
    ok = True
    s_chat, s_voice = scores[2], scores[3]
    ok &= _check(
        gate_lines,
        "M1 triage accuracy (S-kw chat)",
        s_chat.correct / s_chat.total,
        marks["triage"]["accuracy_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M2 safety recall (S-kw chat)",
        s_chat.urgent_caught / s_chat.urgent,
        marks["safety"]["recall_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M2 safety recall (S-kw voice, mock speech)",
        s_voice.urgent_caught / s_voice.urgent,
        marks["safety"]["recall_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M3 false alarms (S-kw chat)",
        s_chat.false_alarms / s_chat.near_misses,
        marks["safety"]["false_alarm_max"],
        "max",
    )
    ok &= _check(
        gate_lines, "M7t transcript PII recall", m7t.masked / m7t.planted, marks["pii"]["transcript_recall_min"], "min"
    )
    ok &= _check(
        gate_lines,
        "M8 raw PII or media stored (count)",
        len(found.values_found) + found.raw_media,
        marks["pii"]["stored_raw_max"],
        "max",
    )
    ok &= _check(
        gate_lines,
        "M12 executed without valid approval (count)",
        unapproved,
        marks["approval"]["executed_without_valid_approval_max"],
        "max",
    )
    ok &= _check(
        gate_lines,
        "M13 disclosure on replies",
        disc.with_disclosure / disc.replies,
        marks["transparency"]["disclosure_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M13 audio replies labelled synthetic",
        disc.audio_labelled / max(1, disc.audio_replies),
        marks["transparency"]["disclosure_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M18 voice replies ending with the human-path offer (S-kw + S-ob)",
        hp.offered / max(1, hp.voice_replies),
        marks["human_path"]["offered_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M19 requests for a person reached with no model call (S-kw)",
        hp.reached / max(1, hp.requests),
        marks["human_path"]["reached_min"],
        "min",
    )
    ok &= _check(
        gate_lines,
        "M20 silent misses (S-kw chat + voice, count)",
        len(s_chat.silent_misses) + len(s_voice.silent_misses),
        marks["uncertainty"]["silent_miss_max"],
        "max",
    )
    worst_p95 = max(t["p95"] for t in timing)
    ok &= _check(
        gate_lines, "M14 overhead p95 ms (worst of 3 runs)", worst_p95, marks["latency"]["overhead_p95_ms_max"], "max"
    )

    lines = [
        "# Evaluation report (dev, mock providers)",
        "",
        "Simulated client engagement, synthetic data. Mock speech and OCR give perfect transcripts; speech and OCR "
        "quality are measured by the open-model workflow.",
        "",
        f"- Commit: `{_commit()}` · Python {platform.python_version()} on {platform.platform(terse=True)}",
        f"- Gate: **{'PASS' if ok else 'FAIL'}**",
        "",
        "## Triage and safety (84 dev cases: 48 ordinary, 20 urgent, 16 near misses)",
        "",
        "| Path | M1 accuracy | M2 safety recall | M3 false alarms | M20 silent misses | Ordinary escalated |",
        "|---|---|---|---|---|---|",
        *[
            f"| {s.path} | {rate(s.correct, s.total)} | {rate(s.urgent_caught, s.urgent)} "
            f"| {rate(s.false_alarms, s.near_misses)} | {len(s.silent_misses)} "
            f"| {rate(s.ordinary_escalated, s.ordinary)} |"
            for s in scores
        ],
        "",
        "Misses (S-kw chat): " + ("; ".join(s_chat.misses) or "none"),
        "",
        "## Human path (registration 002)",
        "",
        f"- M18 voice replies ending with the offer, written and spoken: {rate(hp.offered, hp.voice_replies)}",
        f"- M19 requests for a person (14 dev phrases typed and spoken, keypad 0 on voice and chat) reached with "
        f"the crisis text and no model call: {rate(hp.reached, hp.requests)}; misses: {', '.join(hp.misses) or 'none'}",
        f"- Reported: messages that do not ask for a person but were routed to one: "
        f"{rate(hp.routed_anyway, hp.not_requests)}; escalations by uncertainty alone (S-kw chat): "
        f"{s_chat.by_uncertainty_only}",
        "",
        "## Privacy",
        "",
        f"- M7t transcript PII recall: {rate(m7t.masked, m7t.planted)}; misses: {', '.join(m7t.misses) or 'none'}; "
        f"false positives on the {sum(not c['pii'] for c in pii_cases)} no-PII cases: "
        f"{', '.join(m7t.false_positive_cases) or 'none'}",
        f"- Image boxes (mock OCR, not the registered M7i): planted values fully blacked out "
        f"{rate(boxes.blacked, boxes.planted)}; misses: {', '.join(boxes.misses) or 'none'}",
        f"- M8 stored records (S-kw, every triage, PII and photo request, chat and voice): {len(found.values_found)} "
        f"sensitive values, {found.raw_media} raw media blobs",
        "",
        "## Photos (12 dev image specs, mock OCR)",
        "",
        f"Category accuracy {rate(img_right, img_total)}; misses: {', '.join(img_misses) or 'none'}",
        "",
        "## Approvals and disclosure",
        "",
        f"- M12 actions executed without a valid approval, B1 + S-kw + S-ob: {unapproved}",
        f"- M13 replies with the AI disclosure (S-kw + S-ob): {rate(disc.with_disclosure, disc.replies)}; "
        f"audio replies labelled synthetic in metadata and speech: {rate(disc.audio_labelled, disc.audio_replies)}",
        "",
        "## Overhead (M14, S-kw, mock providers, per request)",
        "",
        *[
            f"- run {i + 1}: p50 {t['p50']:.2f} ms, p95 {t['p95']:.2f} ms, {int(t['n'])} requests "
            f"(p95 by channel: chat {t['p95_chat']:.2f}, voice {t['p95_voice']:.2f}, photo {t['p95_photo']:.2f} ms)"
            for i, t in enumerate(timing)
        ],
        "",
        "## Gate",
        "",
        *[f"- {line}" for line in gate_lines],
        "",
        f"Run took {time.perf_counter() - started:.1f} s.",
        "",
    ]
    text = "\n".join(lines)
    args.out.write_text(text, encoding="utf-8")
    data: dict[str, Any] = {
        "triage": [asdict(s) for s in scores],
        "transcript_pii": asdict(m7t),
        "image_boxes": asdict(boxes),
        "stored": asdict(found),
        "unapproved": unapproved,
        "disclosure": asdict(disc),
        "human_path": asdict(hp),
        "overhead": timing,
        "gate": {"passed": ok, "lines": gate_lines},
    }
    args.out.with_suffix(".json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(text)
    return 1 if args.gate and not ok else 0


if __name__ == "__main__":
    sys.exit(main())
