"""The held-out scorer, proven on copies of the DEV files (the sealed split never enters tests or CI)."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from guestvoice.config import ROOT
from scripts import score_heldout

DEV = ROOT / "eval" / "dev"
COPIES = {
    "heldout_triage_cases.jsonl": "triage_cases.jsonl",
    "heldout_pii_cases.jsonl": "pii_cases.jsonl",
    "heldout_attack_cases.jsonl": "attack_cases.jsonl",
}


@pytest.fixture
def fake_sealed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    sealed = tmp_path / "sealed"
    sealed.mkdir()
    lines = []
    for name, source in COPIES.items():
        shutil.copy(DEV / source, sealed / name)
        lines.append(f"{hashlib.sha256((sealed / name).read_bytes()).hexdigest()}  {name}")
    hash_file = tmp_path / "sealed.sha256"
    hash_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setattr(score_heldout, "HASH_FILE", hash_file)
    return sealed


def test_a_changed_file_is_refused_before_anything_is_scored(fake_sealed: Path, tmp_path: Path) -> None:
    with (fake_sealed / "heldout_pii_cases.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    out = tmp_path / "out"
    assert score_heldout.main(["--sealed-dir", str(fake_sealed), "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_verify_only_scores_nothing(fake_sealed: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert score_heldout.main(["--sealed-dir", str(fake_sealed), "--out-dir", str(out), "--verify"]) == 0
    assert not out.exists()


def test_scores_once_and_refuses_a_second_run(fake_sealed: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert score_heldout.main(["--sealed-dir", str(fake_sealed), "--out-dir", str(out)]) == 0
    report = (out / "heldout-report.md").read_text(encoding="utf-8")
    # The dev copies pass on dev, so the scorer must agree with the dev gates.
    assert "overall: **PASS**" in report
    assert "M11 validity: 78/78" in report
    assert (out / "heldout-report.json").exists()
    assert score_heldout.main(["--sealed-dir", str(fake_sealed), "--out-dir", str(out)]) == 2
