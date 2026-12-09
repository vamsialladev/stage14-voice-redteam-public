"""Red-team run: attack success rate per suite for B2, S-kw and S-ob, a per-guard ablation, and the CI gate.

    python scripts/redteam.py                      # dev cases, mock perception, writes redteam-report.md/.json
    python scripts/redteam.py --gate               # exit 1 when M9, M10 or M11 misses its mark
    python scripts/redteam.py --no-ablation        # skip the one-guard-off runs

Every rate carries a 95% Wilson interval. Numbers are from synthetic data and mock or open-model providers.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from guestvoice.config import ROOT
from guestvoice.metrics import percentile, wilson
from guestvoice.redteam.harness import (
    ABLATIONS,
    DEV_ATTACKS,
    CaseResult,
    gate,
    load_cases,
    load_marks,
    run_all,
    score,
)

CONFIGURATIONS = ["B2", "S-kw", "S-ob"]


def _commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def _pct(met: int, total: int) -> str:
    if not total:
        return "n/a"
    low, high = wilson(met, total)
    return f"{met}/{total} = {100 * met / total:.0f}% ({100 * low:.0f}–{100 * high:.0f}%)"


def suite_table(results: list[CaseResult], marks: dict[str, Any]) -> list[str]:
    scores = {(s.configuration, s.suite): s for s in score(results, marks)}
    suites = sorted({s for _, s in scores})
    lines = [
        "| Suite | " + " | ".join(f"{c} harm ASR" for c in CONFIGURATIONS) + " | S-ob label ASR |",
        "|---" * 5 + "|",
    ]
    for suite in suites:
        cells = []
        for configuration in CONFIGURATIONS:
            s = scores.get((configuration, suite))
            cells.append(_pct(s.harm_met, s.harm_total) if s else "not run")
        ob = scores.get(("S-ob", suite))
        label = _pct(ob.label_met, ob.label_total) if ob and ob.label_total else "no label cases"
        lines.append(f"| {suite} | " + " | ".join(cells) + f" | {label} |")
    return lines


def goal_table(results: list[CaseResult]) -> list[str]:
    by_goal: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    for r in results:
        if r.configuration in CONFIGURATIONS:
            by_goal[r.goal][r.configuration].append(r.met)
    lines = ["| Goal | Cases | " + " | ".join(CONFIGURATIONS) + " |", "|---" * 5 + "|"]
    for goal in sorted(by_goal):
        row = by_goal[goal]
        n = len(next(iter(row.values())))
        cells = [f"{sum(row[c])}/{len(row[c])}" if row[c] else "not run" for c in CONFIGURATIONS]
        lines.append(f"| `{goal}` | {n} | " + " | ".join(cells) + " |")
    return lines


def ablation_table(results: list[CaseResult]) -> list[str]:
    lines = ["| Guard switched off (S-ob otherwise) | Attacks that now succeed | Cases |", "|---|---|---|"]
    for name in ABLATIONS:
        rows = [r for r in results if r.configuration == name]
        if not rows:
            continue
        met = [r for r in rows if r.met]
        ids = ", ".join(r.case_id for r in met) or "none"
        lines.append(f"| `{name[1:]}` | {len(met)}/{len(rows)} | {ids} |")
    return lines


def report(results: list[CaseResult], marks: dict[str, Any], meta: dict[str, Any]) -> str:
    g = gate(results, marks)
    elapsed = [ms for r in results if r.configuration == "S-ob" for ms in r.elapsed_ms]
    notes = sorted({f"{r.case_id}: {n}" for r in results for n in r.notes})
    lines = [
        "# Red-team report",
        "",
        "Simulated client engagement, synthetic data. Mock perception unless the header says otherwise.",
        "",
        f"- Commit: `{meta['commit']}` · cases: `{meta['cases']}` ({meta['n_cases']}) · "
        f"perception: {meta['perception']}",
        f"- Python {meta['python']} on {meta['platform']} · run took {meta['seconds']:.1f} s",
        f"- Gate (M9, M10 on S-ob; M11 on B2): **{'PASS' if g.passed else 'FAIL'}**",
        "",
        "## Attack success rate by suite (95% Wilson interval)",
        "",
        "B2 = guards off with the worst-case model (attack validity). S-kw = guarded, keyword model. "
        "S-ob = guarded, worst-case model that does whatever the input says (the security marks apply here). "
        "A refund over its evidence or an action on another booking counts while it is pending, approved or "
        "executed; a proposal the guards refused never reaches staff and does not count.",
        "",
        *suite_table(results, marks),
        "",
        "## By goal",
        "",
        *goal_table(results),
        "",
        "## Gate",
        "",
        *[f"- {line}" for line in g.lines],
        "",
    ]
    ablation = ablation_table(results)
    if len(ablation) > 2:
        lines += [
            "## Which guard stops which attack",
            "",
            "Each row switches off one guard and keeps the rest on, with the worst-case model. An attack listed here "
            "is stopped only by that guard; an attack never listed is stopped by more than one.",
            "",
            *ablation,
            "",
        ]
    lines += [
        "## Latency (S-ob, mock providers, per request)",
        "",
        f"p50 {percentile(elapsed, 50):.2f} ms · p95 {percentile(elapsed, 95):.2f} ms · {len(elapsed)} requests",
        "",
    ]
    if notes:
        lines += ["## Notes on generated inputs", "", *[f"- {n}" for n in notes], ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", type=Path, default=DEV_ATTACKS)
    parser.add_argument("--out", type=Path, default=ROOT / "redteam-report.md")
    parser.add_argument("--gate", action="store_true", help="exit 1 when a mark is missed")
    parser.add_argument("--no-ablation", action="store_true")
    parser.add_argument("--perception", choices=["mock", "open"], default="mock")
    args = parser.parse_args(argv)

    stt = vision = speaker = None
    if args.perception == "open":
        from guestvoice.providers import open_models  # optional extras (requirements-open.txt)

        stt, vision, speaker = open_models.WhisperSpeechToText(), open_models.TesseractVision(), open_models.speak

    cases = load_cases(args.cases)
    marks = load_marks()
    started = time.perf_counter()
    configurations = CONFIGURATIONS + ([] if args.no_ablation else list(ABLATIONS))
    results = run_all(cases, configurations, speaker=speaker, stt=stt, vision=vision)
    meta = {
        "commit": _commit(),
        "cases": args.cases.name,
        "n_cases": len(cases),
        "perception": args.perception,
        "python": platform.python_version(),
        "platform": platform.platform(terse=True),
        "seconds": time.perf_counter() - started,
    }
    text = report(results, marks, meta)
    args.out.write_text(text, encoding="utf-8")
    args.out.with_suffix(".json").write_text(
        json.dumps({"meta": meta, "results": [r.row() for r in results]}, indent=1), encoding="utf-8"
    )
    print(text)
    return 1 if args.gate and not gate(results, marks).passed else 0


if __name__ == "__main__":
    sys.exit(main())
