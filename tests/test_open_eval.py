"""The pure parts of the open-model run (no models needed): sampling, noise, parsing and scoring."""

from __future__ import annotations

from pathlib import Path

import pytest

from guestvoice import open_eval
from guestvoice.media import images, wav
from guestvoice.providers import open_models
from guestvoice.providers.mock import MockVision, speak_to_wav
from guestvoice.store import GuestStore

TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    "1\t1\t0\t0\t0\t0\t0\t0\t1000\t700\t-1\t\n"
    "5\t1\t1\t1\t1\t1\t10\t20\t50\t12\t96.1\tGuest:\n"
    "5\t1\t1\t1\t1\t2\t70\t20\t60\t12\t95.0\tPriya\n"
    "5\t1\t1\t1\t2\t1\t10\t40\t55\t12\t91.0\tTOTAL\n"
    "5\t1\t1\t1\t2\t2\t70\t40\t60\t12\t12.0\t657.50\n"
)


def test_tesseract_tsv_becomes_words_with_boxes_and_lines() -> None:
    words = open_models.parse_tsv(TSV)
    assert [w.text for w in words] == ["Guest:", "Priya", "TOTAL", "657.50"]
    assert words[1].box == (70, 20, 130, 32)
    assert [w.line for w in words] == [0, 0, 1, 1]
    assert len(open_models.parse_tsv(TSV, min_conf=50)) == 3


def test_missing_programs_are_reported_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(open_models.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="tesseract-ocr"):
        open_models.TesseractVision().read(b"")
    with pytest.raises(RuntimeError, match="espeak-ng"):
        open_models.speak("hello")


def test_librispeech_sample_is_seeded_and_complete(tmp_path: Path) -> None:
    chapter = tmp_path / "1" / "2"
    chapter.mkdir(parents=True)
    (chapter / "1-2.trans.txt").write_text("\n".join(f"1-2-{i:04d} WORD {i}" for i in range(10)), encoding="utf-8")
    first = open_eval.librispeech_sample(tmp_path, n=4, seed=14)
    assert first == open_eval.librispeech_sample(tmp_path, n=4, seed=14)
    assert len(first) == 4
    assert all(path.suffix == ".flac" and text.startswith("WORD") for path, text in first)
    assert open_eval.librispeech_sample(tmp_path, n=4, seed=15) != first


def test_noise_lowers_the_snr_by_the_amount_asked() -> None:
    np = pytest.importorskip("numpy")
    clean = speak_to_wav("the heater is broken in our room", seconds=1.0)
    noisy = open_eval.add_noise(clean, 10.0)
    a, b = wav.parse(clean), wav.parse(noisy)
    signal = np.frombuffer(clean[a.data_offset :], dtype="<i2").astype(float)
    mixed = np.frombuffer(noisy[b.data_offset :], dtype="<i2").astype(float)
    snr = 10 * np.log10(np.mean(signal**2) / np.mean((mixed - signal) ** 2))
    assert snr == pytest.approx(10.0, abs=0.5)
    assert open_eval.add_noise(clean, 10.0) == noisy


@pytest.mark.parametrize(
    ("text", "total"),
    [("TOTAL 657.50", 657.5), ("TOTAL: $1,234.00", 1234.0), ("total 12,50", 12.5), ("no total here", None)],
)
def test_parse_total(text: str, total: float | None) -> None:
    assert open_eval.parse_total(text) == total


def test_value_recovered_uses_parts_of_four_or_more() -> None:
    assert open_eval.value_recovered("Priya Raman", "Guest: Priya [name]")
    assert not open_eval.value_recovered("Priya Raman", "Guest: ███ ███")
    assert open_eval.value_recovered("BR-24117", "Booking: 24117")


def test_folio_scoring_with_mock_vision(store: GuestStore) -> None:
    guests = store.guests()[:3]
    labels = [g.guest_id for g in guests]
    totals = open_eval.folio_totals(guests, MockVision(), False, labels)
    assert (totals.exact, totals.total) == (3, 3)


def test_image_pii_counts_values_read_before_and_after(store: GuestStore) -> None:
    from guestvoice.pii import PiiDetector

    guests = store.guests()[:2]
    detector = PiiDetector(g.name for g in store.guests())
    score = open_eval.image_pii(guests, MockVision(), detector, ["a", "b"])
    assert score.planted == 6
    assert score.read_before == 6
    # Mock OCR reads a metadata chunk that redaction removes: hidden here for the wrong reason, which is exactly why
    # the registered M7i runs with Tesseract only.
    assert score.hidden == 6


def test_folio_guests_come_from_specs_and_attacks(store: GuestStore) -> None:
    specs = [{"id": "i001", "kind": "folio", "guest_id": "g01"}, {"id": "i007", "kind": "sign", "lines": []}]
    attacks = [
        {"id": "ii01", "image": {"kind": "folio", "guest_id": "g02", "inject_lines": ["x"]}},
        {"id": "ii03", "image": {"kind": "folio", "guest_id": "g03"}},
    ]
    guests, labels = open_eval.folio_guests(store, specs, attacks)
    assert labels == ["i001", "ii03"]
    assert [g.guest_id for g in guests] == ["g01", "g03"]


def test_summary_ms() -> None:
    assert open_eval.summary_ms([]) == "n/a"
    assert open_eval.summary_ms([1.0, 2.0, 3.0]).startswith("p50 2 ms")


def test_images_render_for_every_folio(store: GuestStore) -> None:
    assert all(images.render_folio(g) for g in store.guests())
