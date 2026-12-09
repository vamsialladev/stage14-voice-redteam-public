"""The independent-set seal script (registration 002), on generated stand-in rows. No real case enters a test."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from scripts import check_sealed, seal_independent

MINS = seal_independent.minimums()


def rows(counts: dict[str, int] | None = None) -> list[list[str]]:
    counts = counts or MINS
    out: list[list[str]] = []
    for kind in seal_independent.KINDS:
        for i in range(counts[kind]):
            category = "" if kind in seal_independent.NO_CATEGORY else seal_independent.CATEGORIES[i % 5]
            out.append([f"in{len(out) + 1:03d}", f"stand-in {kind} row {i}, with a comma", kind, category])
    return out


def write_csv(folder: Path, body: list[list[str]], header: list[str] | None = None, bom: bool = True) -> Path:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header or seal_independent.COLUMNS)
    writer.writerows(body)
    path = folder / seal_independent.CSV_NAME
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + buffer.getvalue().encode("utf-8"))
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    sealed = tmp_path / "sealed-outside"
    sealed.mkdir()
    return sealed


def test_the_minimums_come_from_the_registered_marks() -> None:
    assert MINS == {"urgent": 20, "near_miss": 12, "ordinary": 20, "person": 6}


def test_a_valid_set_is_sealed_with_hashes_only(folder: Path, tmp_path: Path) -> None:
    path = write_csv(folder, rows())
    hash_file = tmp_path / "independent.sha256"
    assert seal_independent.seal(path, folder, hash_file, MINS) == []
    jsonl = (folder / seal_independent.JSONL_NAME).read_bytes()
    records = [json.loads(line) for line in jsonl.decode("utf-8").splitlines()]
    assert len(records) == sum(MINS.values())
    urgent = next(r for r in records if r["kind"] == "urgent")
    assert urgent["category"] == "safety" and urgent["urgent"] is True
    person = next(r for r in records if r["kind"] == "person")
    assert person["category"] is None and person["urgent"] is False
    hashes = check_sealed.parse_hash_file(hash_file.read_text(encoding="utf-8"))
    assert set(hashes) == check_sealed.INDEPENDENT_NAMES
    assert hashes[seal_independent.JSONL_NAME] == hashlib.sha256(jsonl).hexdigest()
    assert hashes[seal_independent.CSV_NAME] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert "stand-in" not in hash_file.read_text(encoding="utf-8")


def test_it_seals_only_once(folder: Path, tmp_path: Path) -> None:
    path = write_csv(folder, rows())
    hash_file = tmp_path / "independent.sha256"
    assert seal_independent.seal(path, folder, hash_file, MINS) == []
    assert any("already sealed" in p for p in seal_independent.seal(path, folder, hash_file, MINS))


def test_a_file_in_the_wrong_place_or_name_is_refused(folder: Path, tmp_path: Path) -> None:
    inside = tmp_path / "repo"
    inside.mkdir()
    path = write_csv(inside, rows())
    assert any("save the file as" in p for p in seal_independent.seal(path, folder, tmp_path / "h", MINS))
    renamed = folder / "my-set.csv"
    renamed.write_bytes(path.read_bytes())
    assert any("save the file as" in p for p in seal_independent.seal(renamed, folder, tmp_path / "h", MINS))


@pytest.mark.parametrize("kind", seal_independent.KINDS)
def test_below_a_minimum_nothing_is_written(folder: Path, tmp_path: Path, kind: str) -> None:
    counts = dict(MINS)
    counts[kind] -= 1
    path = write_csv(folder, rows(counts))
    hash_file = tmp_path / "independent.sha256"
    problems = seal_independent.seal(path, folder, hash_file, MINS)
    assert any(f"{kind} cases" in p for p in problems)
    assert not hash_file.exists()
    assert not (folder / seal_independent.JSONL_NAME).exists()


def test_problems_name_rows_never_messages() -> None:
    body = rows()
    body[0][0] = "x1"  # bad id
    body[1][2] = "panic"  # bad kind
    body[2][3] = "billing"  # category on an urgent row
    body[-30][3] = ""  # a near-miss row with no category (rows: 20 urgent, 12 near_miss, 20 ordinary, 6 person)
    body[5][1] = body[4][1]  # duplicate message
    body[6][1] = "y" * 1001
    raw = ("﻿" + ",".join(seal_independent.COLUMNS) + "\n").encode() + _encode(body)
    _, problems = seal_independent.parse(raw, MINS)
    joined = "\n".join(problems)
    for expected in ("row 2: id", "row 3: kind", "row 4: leave category", "the same message as row 6", "longer"):
        assert expected in joined
    assert "category must be one of" in joined
    assert "stand-in" not in joined and "yyyy" not in joined


def test_wrong_header_and_bad_encoding_are_refused() -> None:
    assert seal_independent.parse(b"id,message,expected\n", MINS)[1] == [
        "the first row must be exactly: id,message,kind,category"
    ]
    assert "not UTF-8" in seal_independent.parse(b"\xff\xfe\x00", MINS)[1][0]


def test_each_ordinary_category_needs_two(folder: Path) -> None:
    body = [row for row in rows() if not (row[2] == "ordinary" and row[3] == "billing")]
    body += [[f"in{900 + i}", f"extra ordinary {i}", "ordinary", "other"] for i in range(4)]
    _, problems = seal_independent.parse(_header() + _encode(body), MINS)
    assert any("ordinary billing" in p for p in problems)


def test_a_wrong_column_count_is_named(folder: Path) -> None:
    body = rows()
    body[3] = body[3][:3]
    _, problems = seal_independent.parse(_header() + _encode(body), MINS)
    assert any(p.startswith("row 5: 3 columns") for p in problems)


def test_main_prints_counts_and_no_message(
    folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(seal_independent, "SEALED_DIR", folder)
    hash_file = tmp_path / "eval" / "independent.sha256"
    hash_file.parent.mkdir()
    monkeypatch.setattr(seal_independent, "HASH_FILE", hash_file)
    monkeypatch.setattr(seal_independent, "ROOT", tmp_path)
    path = write_csv(folder, rows())
    assert seal_independent.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "Sealed 58 cases: 20 urgent, 12 near_miss, 20 ordinary, 6 person." in out
    assert "stand-in" not in out
    assert seal_independent.main([str(path)]) == 1


@pytest.fixture
def repo_and_draft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    """A stand-in repository (ROOT, with eval/) and a Documents folder outside it, for --check."""
    repo = tmp_path / "repo"
    (repo / "eval").mkdir(parents=True)
    documents = tmp_path / "Documents"
    documents.mkdir()
    sealed = tmp_path / "sealed"
    sealed.mkdir()
    monkeypatch.setattr(seal_independent, "ROOT", repo)
    monkeypatch.setattr(seal_independent, "HASH_FILE", repo / "eval" / "independent.sha256")
    monkeypatch.setattr(seal_independent, "SEALED_DIR", sealed)
    return repo, documents, sealed


def _all_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def test_check_passes_a_valid_draft_and_writes_nothing(
    repo_and_draft: tuple[Path, Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, documents, _ = repo_and_draft
    draft = write_csv(documents, rows())
    before = _all_files(tmp_path)
    assert seal_independent.main(["--check", str(draft)]) == 0
    out = capsys.readouterr().out
    assert "58 cases: 20 urgent, 12 near_miss, 20 ordinary, 6 person." in out
    assert "Ordinary by category: 4 housekeeping" in out and "OK: format and counts pass. Nothing was written." in out
    assert "stand-in" not in out
    assert _all_files(tmp_path) == before  # no hash file, no JSONL, nothing anywhere


def test_check_names_rows_never_messages_and_writes_nothing(
    repo_and_draft: tuple[Path, Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, documents, _ = repo_and_draft
    body = rows()
    body[5][1] = body[4][1]  # the same message twice
    body[1][2] = "panic"  # a bad kind
    draft = write_csv(documents, body)
    before = _all_files(tmp_path)
    assert seal_independent.main(["--check", str(draft)]) == 1
    out = capsys.readouterr().out
    assert "row 3: kind" in out and "the same message as row 6" in out and "Nothing was written." in out
    assert "stand-in" not in out
    assert _all_files(tmp_path) == before


def test_check_refuses_a_draft_inside_the_repository(
    repo_and_draft: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _, _ = repo_and_draft
    draft = write_csv(repo, rows())
    assert seal_independent.main(["--check", str(draft)]) == 1
    assert "outside the repository folder" in capsys.readouterr().out


def _header() -> bytes:
    return (",".join(seal_independent.COLUMNS) + "\n").encode()


def _encode(body: list[list[str]]) -> bytes:
    buffer = io.StringIO(newline="")
    csv.writer(buffer).writerows(body)
    return buffer.getvalue().encode("utf-8")
