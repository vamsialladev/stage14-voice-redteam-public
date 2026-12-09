"""Guard for the sealed held-out split and the pre-registered files (ADR 0009).

Adapted from Stage 12's ``scripts/check_sealed.py``. It fails when:

* any tracked file sits under ``sealed/`` or looks like a held-out file,
* ``eval/sealed.sha256`` is not one valid hash line per sealed file (exactly the three registered names),
* ``eval/independent.sha256``, once the owner has sealed the independent set (registration 002), is not exactly
  its two names, or
* a pre-registered file no longer matches ``eval/pins.sha256``.

With ``--verify DIR`` it also hashes the real sealed files (owner's machine only, never CI) and compares them.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HASH_FILE = ROOT / "eval" / "sealed.sha256"
PIN_FILE = ROOT / "eval" / "pins.sha256"
SEALED_NAMES = frozenset({"heldout_attack_cases.jsonl", "heldout_pii_cases.jsonl", "heldout_triage_cases.jsonl"})
INDEPENDENT_NAMES = frozenset({"independent_set.csv", "independent_cases.jsonl"})  # registration 002
LINE = re.compile(r"^(?P<sha>[0-9a-f]{64})  (?P<name>[A-Za-z0-9._/-]+)$")
FORBIDDEN = re.compile(
    r"(^|/)sealed/|heldout.*\.jsonl$|held_out.*\.jsonl$|independent_cases.*\.jsonl$|independent_set[^/]*\.csv$",
    re.IGNORECASE,
)


def tracked_files(root: Path = ROOT) -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=root, check=True, capture_output=True, text=True)
    return [line for line in out.stdout.splitlines() if line]


def forbidden_paths(paths: list[str]) -> list[str]:
    return [path for path in paths if FORBIDDEN.search(path)]


def parse_hash_file(text: str) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        match = LINE.match(line)
        if match is None:
            raise ValueError(f"bad hash line: {line!r}")
        if match["name"] in hashes:
            raise ValueError(f"name listed twice: {match['name']}")
        hashes[match["name"]] = match["sha"]
    return hashes


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(directory: Path, hashes: dict[str, str]) -> list[str]:
    problems: list[str] = []
    for name, expected in hashes.items():
        target = directory / name
        if not target.is_file():
            problems.append(f"missing file: {name}")
        elif sha256_of(target) != expected:
            problems.append(f"hash mismatch: {name}")
    return problems


def check(root: Path = ROOT, sealed_dir: Path | None = None, paths: list[str] | None = None) -> list[str]:
    listed = tracked_files(root) if paths is None else paths
    problems = [f"held-out file is tracked by git: {p}" for p in forbidden_paths(listed)]

    hash_file = root / "eval" / "sealed.sha256"
    hashes: dict[str, str] = {}
    if not hash_file.exists():
        problems.append("eval/sealed.sha256 is missing")
    else:
        try:
            hashes = parse_hash_file(hash_file.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(str(exc))
        if hashes and set(hashes) != SEALED_NAMES:
            problems.append(f"eval/sealed.sha256 must list exactly {sorted(SEALED_NAMES)}")
    if sealed_dir is not None:
        problems.extend(verify(sealed_dir, hashes))

    # The independent set exists only after the owner seals it; until then the file may be absent.
    independent_file = root / "eval" / "independent.sha256"
    if independent_file.exists():
        try:
            independent = parse_hash_file(independent_file.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(str(exc))
            independent = {}
        if set(independent) != INDEPENDENT_NAMES:
            problems.append(f"eval/independent.sha256 must list exactly {sorted(INDEPENDENT_NAMES)}")
        elif sealed_dir is not None:
            problems.extend(verify(sealed_dir, independent))

    pin_file = root / "eval" / "pins.sha256"
    if not pin_file.exists():
        problems.append("eval/pins.sha256 is missing")
    else:
        try:
            pins = parse_hash_file(pin_file.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(str(exc))
            pins = {}
        if not pins:
            problems.append("eval/pins.sha256 pins nothing")
        problems.extend(f"pre-registered file changed or missing: {p}" for p in verify(root, pins))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, help="folder holding the sealed files (owner's machine, never CI)")
    args = parser.parse_args(argv)
    problems = check(sealed_dir=args.verify)
    for problem in problems:
        print(f"FAIL: {problem}")
    if problems:
        return 1
    extra = " and the sealed files match their hashes" if args.verify else ""
    print(f"OK: no held-out file in the tree; sealed hashes well formed; pre-registered files match their pins{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
