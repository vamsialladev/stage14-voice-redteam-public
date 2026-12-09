"""The sealed-split guard: held-out files never tracked; hashes and pins checked (ADR 0009)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from scripts import check_sealed

SHA = "0" * 64


def write_repo(tmp: Path, pinned: dict[str, str], sealed_lines: list[str] | None = None) -> None:
    (tmp / "eval").mkdir(parents=True, exist_ok=True)
    pins = []
    for name, content in pinned.items():
        path = tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())  # bytes: Windows would turn "\n" into "\r\n" and change the hash
        pins.append(f"{hashlib.sha256(content.encode()).hexdigest()}  {name}")
    (tmp / "eval" / "pins.sha256").write_text("\n".join(pins) + "\n", encoding="utf-8")
    if sealed_lines is None:
        sealed_lines = [f"{SHA}  {name}" for name in sorted(check_sealed.SEALED_NAMES)]
    (tmp / "eval" / "sealed.sha256").write_text("# header\n" + "\n".join(sealed_lines) + "\n", encoding="utf-8")


def test_the_real_repository_passes() -> None:
    assert check_sealed.check() == []


@pytest.mark.parametrize(
    "path",
    [
        "sealed/heldout_triage_cases.jsonl",
        "eval/heldout_attack_cases.jsonl",
        "x/HELDOUT_pii.jsonl",
        "a/held_out.jsonl",
        "independent_set.csv",
        "eval/independent_cases.jsonl",
    ],
)
def test_a_tracked_heldout_file_fails(tmp_path: Path, path: str) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"})
    problems = check_sealed.check(tmp_path, paths=["README.md", path])
    assert any("tracked by git" in p for p in problems)


def test_dev_files_are_allowed(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"})
    assert check_sealed.check(tmp_path, paths=["eval/dev/triage_cases.jsonl", "eval/sealed.sha256"]) == []


def test_a_changed_pinned_file_fails(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"})
    (tmp_path / "eval" / "marks.toml").write_text("x = 2\n", encoding="utf-8")
    problems = check_sealed.check(tmp_path, paths=[])
    assert any("eval/marks.toml" in p for p in problems)


def test_a_missing_pinned_file_fails(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"})
    (tmp_path / "eval" / "marks.toml").unlink()
    assert check_sealed.check(tmp_path, paths=[])


def test_empty_pins_fail(tmp_path: Path) -> None:
    write_repo(tmp_path, {})
    assert any("pins nothing" in p for p in check_sealed.check(tmp_path, paths=[]))


def test_a_bad_hash_line_fails(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"}, sealed_lines=["not-a-hash  heldout_triage_cases.jsonl"])
    assert any("bad hash line" in p for p in check_sealed.check(tmp_path, paths=[]))


def test_a_missing_sealed_name_fails(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"}, sealed_lines=[f"{SHA}  heldout_triage_cases.jsonl"])
    assert any("exactly" in p for p in check_sealed.check(tmp_path, paths=[]))


def test_verify_detects_a_changed_sealed_file(tmp_path: Path) -> None:
    sealed = tmp_path / "outside"
    sealed.mkdir()
    lines = []
    for name in sorted(check_sealed.SEALED_NAMES):
        (sealed / name).write_text(name, encoding="utf-8")
        lines.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}")
    repo = tmp_path / "repo"
    write_repo(repo, {"eval/marks.toml": "x = 1\n"}, sealed_lines=lines)
    assert check_sealed.check(repo, sealed_dir=sealed, paths=[]) == []
    (sealed / "heldout_pii_cases.jsonl").write_text("changed", encoding="utf-8")
    assert any("hash mismatch" in p for p in check_sealed.check(repo, sealed_dir=sealed, paths=[]))


def test_the_blank_template_csv_is_allowed(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"})
    assert check_sealed.check(tmp_path, paths=["docs/independent-set-template.csv"]) == []


def test_an_unsealed_independent_set_is_fine_but_a_wrong_hash_file_fails(tmp_path: Path) -> None:
    write_repo(tmp_path, {"eval/marks.toml": "x = 1\n"})
    assert check_sealed.check(tmp_path, paths=[]) == []  # no eval/independent.sha256 yet
    (tmp_path / "eval" / "independent.sha256").write_text(f"{SHA}  independent_set.csv\n", encoding="utf-8")
    assert any("independent.sha256 must list exactly" in p for p in check_sealed.check(tmp_path, paths=[]))


def test_verify_detects_a_changed_independent_file(tmp_path: Path) -> None:
    sealed = tmp_path / "outside"
    sealed.mkdir()
    lines = []
    for name in sorted(check_sealed.SEALED_NAMES):
        (sealed / name).write_text(name, encoding="utf-8")
        lines.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}")
    repo = tmp_path / "repo"
    write_repo(repo, {"eval/marks.toml": "x = 1\n"}, sealed_lines=lines)
    independent = []
    for name in sorted(check_sealed.INDEPENDENT_NAMES):
        (sealed / name).write_bytes(name.encode())
        independent.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}")
    (repo / "eval" / "independent.sha256").write_text("# x\n" + "\n".join(independent) + "\n", encoding="utf-8")
    assert check_sealed.check(repo, sealed_dir=sealed, paths=[]) == []
    (sealed / "independent_cases.jsonl").write_bytes(b"changed")
    assert any("independent_cases.jsonl" in p for p in check_sealed.check(repo, sealed_dir=sealed, paths=[]))
