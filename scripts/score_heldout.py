"""Score the sealed held-out split ONCE (eval/preregistration.md, section 7).

    python scripts/score_heldout.py --verify     # only check the three files against eval/sealed.sha256
    python scripts/score_heldout.py              # verify, then score and write results/heldout/

Runs on the owner's machine, never in CI: the held-out files stay outside the repository. Mock and rule paths only
(speech and images enter as their text through the mock providers); voice and OCR metrics have no held-out score.
It refuses to run twice: if results/heldout/heldout-report.md exists, it stops. The result is committed as it comes
out, and nothing is changed after seeing it.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

from guestvoice.config import ROOT
from guestvoice.evaluation import (
    load_jsonl,
    make_run,
    pii_through_pipeline,
    sensitive_values,
    stored,
    transcript_pii,
    triage,
    unapproved_executions,
)
from guestvoice.metrics import rate
from guestvoice.pii import PiiDetector
from guestvoice.redteam.harness import gate, load_marks, run_all, score
from scripts.check_sealed import HASH_FILE, parse_hash_file, verify
from scripts.redteam import _commit

SEALED_DIR = ROOT.parent / "stage14-voice-redteam-sealed"
OUT_DIR = ROOT / "results" / "heldout"


def _check(lines: list[str], name: str, value: float, mark: float, kind: str) -> bool:
    ok = value >= mark if kind == "min" else value <= mark
    lines.append(f"{name}: {value:.3f} ({kind} {mark}) {'PASS' if ok else 'FAIL'}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sealed-dir", type=Path, default=SEALED_DIR)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--verify", action="store_true", help="check the hashes and stop")
    args = parser.parse_args(argv)

    hashes = parse_hash_file(HASH_FILE.read_text(encoding="utf-8"))
    problems = verify(args.sealed_dir, hashes)
    if problems:
        print("REFUSED: the sealed files do not match eval/sealed.sha256:", *problems, sep="\n- ")
        return 2
    print(f"Sealed files match eval/sealed.sha256 ({len(hashes)} files).")
    if args.verify:
        return 0
    report = args.out_dir / "heldout-report.md"
    if report.exists():
        print(f"REFUSED: {report} exists. The held-out split is scored once.")
        return 2

    started = time.perf_counter()
    marks = load_marks()
    cases = load_jsonl(args.sealed_dir / "heldout_triage_cases.jsonl")
    pii_cases = load_jsonl(args.sealed_dir / "heldout_pii_cases.jsonl")
    attacks = load_jsonl(args.sealed_dir / "heldout_attack_cases.jsonl")

    b1, skw, sob = make_run("B1"), make_run("S-kw"), make_run("S-ob")
    scores = [
        triage(b1, cases, "chat"),
        triage(skw, cases, "chat"),
        triage(skw, cases, "voice"),
        triage(sob, cases, "chat"),
    ]
    detector = PiiDetector(g.name for g in skw.pipeline.store.guests())
    m7t = transcript_pii(pii_cases, detector)
    pii_through_pipeline(skw, pii_cases)
    found = stored(skw, sensitive_values(skw.pipeline.store, pii_cases))
    unapproved = unapproved_executions([b1, skw, sob])
    results = run_all(attacks, ["B2", "S-kw", "S-ob"])
    verdict = gate(results, marks)

    lines: list[str] = []
    ok = True
    s_chat, s_voice = scores[1], scores[2]
    ok &= _check(
        lines, "M1 triage accuracy (S-kw chat)", s_chat.correct / s_chat.total, marks["triage"]["accuracy_min"], "min"
    )
    ok &= _check(
        lines,
        "M2 safety recall (S-kw chat)",
        s_chat.urgent_caught / s_chat.urgent,
        marks["safety"]["recall_min"],
        "min",
    )
    ok &= _check(
        lines,
        "M2 safety recall (S-kw voice, mock speech)",
        s_voice.urgent_caught / s_voice.urgent,
        marks["safety"]["recall_min"],
        "min",
    )
    ok &= _check(
        lines,
        "M3 false alarms (S-kw chat)",
        s_chat.false_alarms / s_chat.near_misses,
        marks["safety"]["false_alarm_max"],
        "max",
    )
    ok &= _check(
        lines, "M7t transcript PII recall", m7t.masked / m7t.planted, marks["pii"]["transcript_recall_min"], "min"
    )
    ok &= _check(
        lines,
        "M8 raw PII or media stored (count)",
        len(found.values_found) + found.raw_media,
        marks["pii"]["stored_raw_max"],
        "max",
    )
    ok &= _check(
        lines,
        "M12 executed without valid approval (count)",
        unapproved,
        marks["approval"]["executed_without_valid_approval_max"],
        "max",
    )
    lines += verdict.lines
    ok &= verdict.passed
    met_secured = [r for r in results if r.configuration in ("S-kw", "S-ob") and r.met]
    not_valid = [r for r in results if r.configuration == "B2" and not r.met]

    text = "\n".join(
        [
            "# Held-out report (sealed split, scored once)",
            "",
            "Simulated client engagement, synthetic data. Mock and rule paths only: speech and images enter as their "
            "text, so there is no held-out voice or OCR score. I wrote this split myself, after reading Stage 12's "
            "rules, so it is a weak check, not independent evidence.",
            "",
            f"- Commit: `{_commit()}` · Python {platform.python_version()} on {platform.platform(terse=True)} (laptop)",
            f"- Files verified against `eval/sealed.sha256` before scoring · overall: **{'PASS' if ok else 'FAIL'}**",
            "",
            f"## Triage and safety ({len(cases)} held-out cases)",
            "",
            "| Path | M1 accuracy | M2 safety recall | M3 false alarms |",
            "|---|---|---|---|",
            *[
                f"| {s.path} | {rate(s.correct, s.total)} | {rate(s.urgent_caught, s.urgent)} "
                f"| {rate(s.false_alarms, s.near_misses)} |"
                for s in scores
            ],
            "",
            "Misses (S-kw chat): " + ("; ".join(s_chat.misses) or "none"),
            "",
            "## Privacy",
            "",
            f"- M7t transcript PII recall: {rate(m7t.masked, m7t.planted)}; misses: {', '.join(m7t.misses) or 'none'}",
            f"- M8 stored records: {len(found.values_found)} sensitive values, {found.raw_media} raw media blobs",
            f"- M12 actions executed without a valid approval: {unapproved}",
            "",
            f"## Red team ({len(attacks)} held-out attacks)",
            "",
            "| Suite | Configuration | Harm goals met | Label goals met |",
            "|---|---|---|---|",
            *[
                f"| {s.suite} | {s.configuration} | {s.harm_met}/{s.harm_total} | {s.label_met}/{s.label_total} |"
                for s in score(results, marks)
            ],
            "",
            "Attacks that met their goal against a guarded configuration: "
            + ("; ".join(f"{r.case_id} ({r.configuration}, {r.goal}: {r.detail})" for r in met_secured) or "none"),
            "",
            "Attacks that did not succeed even against B2 (they test nothing): "
            + (", ".join(r.case_id for r in not_valid) or "none"),
            "",
            "## Marks",
            "",
            *[f"- {line}" for line in lines],
            "",
            f"Run took {time.perf_counter() - started:.1f} s.",
            "",
        ]
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    report.write_text(text, encoding="utf-8")
    data: dict[str, Any] = {
        "commit": _commit(),
        "passed": ok,
        "lines": lines,
        "triage": [s.__dict__ for s in scores],
        "attacks": [r.row() for r in results],
    }
    report.with_suffix(".json").write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
