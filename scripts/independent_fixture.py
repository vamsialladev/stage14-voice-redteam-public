"""A FIXTURE for the independent-set scorer, made from the DEV files: never the owner's set, never a result.

    python scripts/independent_fixture.py <empty folder>

Writes ``independent_set.csv`` in the owner's format (``docs/independent-set-template.md``) from the dev triage
cases (urgent, near misses, ordinary) and the dev human-path cases that ask for a person, then seals it with
``scripts/seal_independent.py`` into ``<folder>/independent.sha256``. Tests and the CI image check use it so the
scorer is proven before the owner's set exists. Every report scored from it says FIXTURE at the top.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from scripts import seal_independent

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "eval" / "dev"
HASH_NAME = "independent.sha256"


def _jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def rows() -> list[list[str]]:
    out: list[list[str]] = []
    for case in _jsonl(DEV / "triage_cases.jsonl"):
        kind = str(case["kind"])
        category = "" if kind == "urgent" else str(case["category"])
        out.append([str(case["text"]), kind, category])
    for case in _jsonl(DEV / "human_path_cases.jsonl"):
        if case["asks_for_person"]:
            out.append([str(case["text"]), "person", ""])
    return [[f"in{index:03d}", *row] for index, row in enumerate(out, start=1)]


def write(folder: Path) -> Path:
    """Write and seal the fixture in ``folder``. Returns the hash file."""
    folder.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(seal_independent.COLUMNS)
    writer.writerows(rows())
    csv_path = folder / seal_independent.CSV_NAME
    csv_path.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    hash_file = folder / HASH_NAME
    problems = seal_independent.seal(csv_path, sealed_dir=folder, hash_file=hash_file)
    if problems:
        raise ValueError("fixture does not seal: " + "; ".join(problems))
    label = "# FIXTURE: dev copies made by scripts/independent_fixture.py, not the owner's set.\n"
    hash_file.write_text(label + hash_file.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    return hash_file


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python scripts/independent_fixture.py <empty folder>")
        return 2
    hash_file = write(Path(args[0]))
    print(f"FIXTURE (dev copies) sealed in {hash_file.parent}; hashes in {hash_file.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
