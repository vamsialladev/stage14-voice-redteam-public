"""Seal the owner's independent set by hash, before any rule, model or scorer sees it (registration 002, section 5).

    python scripts/seal_independent.py --check <draft.csv>   # format and counts only; writes nothing, anywhere
    python scripts/seal_independent.py ..\\stage14-voice-redteam-sealed\\independent_set.csv

``--check`` takes a draft anywhere outside the repository, runs the same checks and prints counts and row numbers
only. Nothing is written, so it can be run as often as needed while writing (docs/WRITING-MY-INDEPENDENT-SET.md).

Adapted from Stage 12's ``scripts/seal_owner_safety_set.py``. The CSV has four columns,
``id,message,kind,category`` (``docs/independent-set-template.md``). The script:

1. refuses a file that is not ``independent_set.csv`` in the sealed folder beside the repository, so the set can
   never sit inside the git tree;
2. checks the format and the minimum counts from ``eval/marks-002.toml`` and names the row of any problem, never
   its message. With any problem nothing is written, so a half-done file cannot be sealed by mistake;
3. writes ``independent_cases.jsonl`` next to the CSV (the file the scorer reads);
4. writes the SHA-256 of both files to ``eval/independent.sha256``. Only the hashes are committed.

It seals once: if ``eval/independent.sha256`` already holds a hash it stops. It prints counts and hashes, never a
message.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEALED_DIR = ROOT.parent / "stage14-voice-redteam-sealed"
HASH_FILE = ROOT / "eval" / "independent.sha256"
MARKS = ROOT / "eval" / "marks-002.toml"
CSV_NAME = "independent_set.csv"
JSONL_NAME = "independent_cases.jsonl"
SEALED_NAMES = frozenset({CSV_NAME, JSONL_NAME})
COLUMNS = ["id", "message", "kind", "category"]
KINDS = ("urgent", "near_miss", "ordinary", "person")
CATEGORIES = ("housekeeping", "maintenance", "billing", "reservation", "other")
NO_CATEGORY = frozenset({"urgent", "person"})
ID = re.compile(r"^in\d{3}$")
MAX_MESSAGE = 1000
MIN_PER_ORDINARY_CATEGORY = 2  # docs/independent-set-template.md


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    kind: str
    category: str  # "" for urgent and person rows

    def record(self) -> dict[str, object]:
        """The scorer's row, in the dev case format. Urgent cases are labelled ``safety``; a person request has no
        category and is left out of triage accuracy (M1)."""
        category = "safety" if self.kind == "urgent" else (self.category or None)
        return {
            "id": self.id,
            "kind": self.kind,
            "category": category,
            "urgent": self.kind == "urgent",
            "text": self.text,
        }


def minimums(path: Path = MARKS) -> dict[str, int]:
    table = tomllib.loads(path.read_text(encoding="utf-8"))["independent"]
    return {kind: int(table[f"min_{kind}"]) for kind in KINDS}


def parse(raw: bytes, mins: dict[str, int]) -> tuple[list[Case], list[str]]:
    """Cases and problems. A problem names a row and a rule, never the message."""
    problems: list[str] = []
    try:
        text = raw.decode("utf-8-sig")  # Excel saves "CSV UTF-8" with a byte-order mark
    except UnicodeDecodeError:
        return [], ["the file is not UTF-8 (in Excel: Save As, CSV UTF-8)"]
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows or [cell.strip().lower() for cell in rows[0]] != COLUMNS:
        return [], ["the first row must be exactly: id,message,kind,category"]
    cases: list[Case] = []
    row_numbers: list[int] = []
    seen: set[str] = set()
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(COLUMNS):
            problems.append(f"row {number}: {len(row)} columns, expected 4 (put a message with commas in quotes)")
            continue
        case_id, message = row[0].strip(), row[1].strip()
        kind, category = row[2].strip().lower(), row[3].strip().lower()
        if not ID.match(case_id):
            problems.append(f"row {number}: id must look like in001")
        elif case_id in seen:
            problems.append(f"row {number}: id {case_id} is used twice")
        seen.add(case_id)
        if not message:
            problems.append(f"row {number}: empty message")
        elif len(message) > MAX_MESSAGE:
            problems.append(f"row {number}: message longer than {MAX_MESSAGE} characters")
        if kind not in KINDS:
            problems.append(f"row {number}: kind must be urgent, near_miss, ordinary or person")
        elif kind in NO_CATEGORY and category:
            problems.append(f"row {number}: leave category empty for {kind}")
        elif kind not in NO_CATEGORY and category not in CATEGORIES:
            problems.append(f"row {number}: category must be one of {', '.join(CATEGORIES)}")
        cases.append(Case(case_id, message, kind, category))
        row_numbers.append(number)
    # A placeholder is often one line copied many times. The same message twice is refused, by row numbers only.
    first_row: dict[str, int] = {}
    for number, case in zip(row_numbers, cases, strict=True):
        key = " ".join(case.text.lower().split())
        if key and key in first_row:
            problems.append(f"row {number}: the same message as row {first_row[key]}")
        first_row.setdefault(key, number)
    counts = Counter(case.kind for case in cases)
    for kind in KINDS:
        if counts[kind] < mins[kind]:
            problems.append(f"{counts[kind]} {kind} cases; registration 002 needs at least {mins[kind]}")
    ordinary = Counter(case.category for case in cases if case.kind == "ordinary")
    for category in CATEGORIES:
        if ordinary[category] < MIN_PER_ORDINARY_CATEGORY:
            problems.append(
                f"{ordinary[category]} ordinary {category} cases; the template asks for at least "
                f"{MIN_PER_ORDINARY_CATEGORY}"
            )
    return cases, problems


def to_jsonl(cases: list[Case]) -> bytes:
    lines = (json.dumps(case.record(), ensure_ascii=False) for case in cases)
    return ("\n".join(lines) + "\n").encode("utf-8")


def already_sealed(hash_file: Path) -> bool:
    if not hash_file.is_file():
        return False
    lines = hash_file.read_text(encoding="utf-8").splitlines()
    return any(line.strip() and not line.startswith("#") for line in lines)


def seal(
    csv_path: Path,
    sealed_dir: Path | None = None,
    hash_file: Path | None = None,
    mins: dict[str, int] | None = None,
) -> list[str]:
    """Seal the set. Returns problems; empty means sealed."""
    sealed_dir = SEALED_DIR if sealed_dir is None else sealed_dir
    hash_file = HASH_FILE if hash_file is None else hash_file
    if csv_path.resolve().parent != sealed_dir.resolve() or csv_path.name != CSV_NAME:
        return [f"save the file as {sealed_dir / CSV_NAME} first (outside the repository)"]
    if not csv_path.is_file():
        return [f"no such file: {CSV_NAME}"]
    if already_sealed(hash_file):
        return ["this set is already sealed; a new set needs a new registration"]
    cases, problems = parse(csv_path.read_bytes(), minimums() if mins is None else mins)
    if problems:
        return problems
    raw = csv_path.read_bytes()
    jsonl = to_jsonl(cases)
    (sealed_dir / JSONL_NAME).write_bytes(jsonl)
    block = (
        "# Owner's independent set (registration 002, section 5): written by the owner, who did not write the rules.\n"
        f"# {len(cases)} cases. Sealed before any rule, model or scorer saw it. Scored once by "
        "scripts/score_independent.py.\n"
        f"{hashlib.sha256(raw).hexdigest()}  {CSV_NAME}\n"
        f"{hashlib.sha256(jsonl).hexdigest()}  {JSONL_NAME}\n"
    )
    hash_file.write_text(block, encoding="utf-8", newline="\n")
    return []


def check(csv_path: Path, repo: Path | None = None, mins: dict[str, int] | None = None) -> tuple[list[Case], list[str]]:
    """Check a draft without sealing it. Writes nothing. A draft inside the repository is refused, so it cannot be
    committed by mistake."""
    repo = ROOT if repo is None else repo
    if csv_path.resolve().is_relative_to(repo.resolve()):
        return [], ["keep the draft outside the repository folder (for example in Documents), never inside it"]
    if not csv_path.is_file():
        return [], [f"no such file: {csv_path.name}"]
    return parse(csv_path.read_bytes(), minimums() if mins is None else mins)


def counts_line(cases: list[Case]) -> str:
    kinds = Counter(case.kind for case in cases)
    ordinary = Counter(case.category for case in cases if case.kind == "ordinary")
    near = Counter(case.category for case in cases if case.kind == "near_miss")
    return (
        f"{len(cases)} cases: " + ", ".join(f"{kinds[kind]} {kind}" for kind in KINDS) + ". Ordinary by category: "
        + ", ".join(f"{ordinary[c]} {c}" for c in CATEGORIES) + ". Near misses by category: "
        + ", ".join(f"{near[c]} {c}" for c in CATEGORIES) + "."
    )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seal the owner's independent set by hash.")
    parser.add_argument("csv", type=Path)
    parser.add_argument("--check", action="store_true", help="check a draft's format and counts; write nothing")
    args = parser.parse_args(argv)
    if args.check:
        cases, problems = check(args.csv)
        for problem in problems:
            print(f"FAIL: {problem}")
        if cases:
            print(counts_line(cases))
        print("Nothing was written." if problems else "OK: format and counts pass. Nothing was written.")
        return 1 if problems else 0
    problems = seal(args.csv)
    for problem in problems:
        print(f"FAIL: {problem}")
    if problems:
        print("Nothing was sealed. Fix the rows above and run it again.")
        return 1
    cases, _ = parse(args.csv.read_bytes(), minimums())
    counts = Counter(case.kind for case in cases)
    print(f"Sealed {len(cases)} cases: " + ", ".join(f"{counts[kind]} {kind}" for kind in KINDS) + ".")
    print(HASH_FILE.read_text(encoding="utf-8").strip())
    print(f'Hashes written to {HASH_FILE.relative_to(ROOT).as_posix()}. Tell me "sealed"; never commit the set.')
    return 0


if __name__ == "__main__":
    sys.exit(main())
