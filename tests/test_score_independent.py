"""The independent-set scorer, proven on a FIXTURE made from the dev files: never the owner's set, never a result.

No test reaches the network, spends money or writes into results/: the conftest guard blocks the network, and the
fixture below points every output folder and the real client at tmp_path or a refusal.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from guestvoice.providers.base import Transcript
from guestvoice.providers.live_fakes import FakeAnthropic
from guestvoice.providers.mock import MockSpeechToText, MockTextToSpeech, speak_to_wav
from guestvoice.spend import Ledger
from scripts import independent_fixture, live_run, score_independent, seal_independent

KEY = "sk-ant-" + "t" * 40  # a made-up value; no output may contain it
URGENT, NEAR, ORDINARY, PERSON = 20, 16, 48, 14


@pytest.fixture(autouse=True)
def _contained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in live_run.ENV_NAMES:
        monkeypatch.delenv(name, raising=False)

    def blocked(*_: object, **__: object) -> object:
        raise RuntimeError("tests never build the real client")

    monkeypatch.setattr(score_independent, "anthropic_client", blocked)
    monkeypatch.setattr(live_run, "anthropic_client", blocked)
    monkeypatch.setattr(score_independent, "OUT_DIR", tmp_path / "results" / "independent")
    monkeypatch.setattr(score_independent, "FIXTURE_OUT", tmp_path / "results" / "tmp")


@pytest.fixture
def sealed(tmp_path: Path) -> list[str]:
    """The fixture, sealed in tmp_path: the arguments that point the scorer at it."""
    hash_file = independent_fixture.write(tmp_path / "sealed")
    return ["--sealed-dir", str(hash_file.parent), "--hash-file", str(hash_file)]


def case_texts(args: list[str]) -> list[str]:
    jsonl = Path(args[1]) / seal_independent.JSONL_NAME
    return [json.loads(line)["text"] for line in jsonl.read_text(encoding="utf-8").splitlines()]


def as_owner(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """Make the fixture's hash file the committed one, so the scorer treats the run as the real scoring."""
    monkeypatch.setattr(seal_independent, "HASH_FILE", Path(args[3]))


# --- The fixture and the hash check -----------------------------------------------------------------------------


def test_the_fixture_is_the_dev_files_in_the_owner_format_and_says_so(sealed: list[str]) -> None:
    cases = score_independent.load_cases(Path(sealed[1]), Path(sealed[3]))
    kinds = [case["kind"] for case in cases]
    counts = {kind: kinds.count(kind) for kind in ("urgent", "near_miss", "ordinary", "person")}
    assert counts == {"urgent": URGENT, "near_miss": NEAR, "ordinary": ORDINARY, "person": PERSON}
    assert Path(sealed[3]).read_text(encoding="utf-8").startswith("# FIXTURE: dev copies")


def test_verify_checks_the_hashes_and_scores_nothing(sealed: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert score_independent.main(["--verify", *sealed]) == 0
    out = capsys.readouterr().out
    assert f"({URGENT + NEAR + ORDINARY + PERSON} cases). FIXTURE." in out
    assert not list(Path(sealed[1]).parent.glob("results/**/*.md"))


def test_a_changed_sealed_file_is_refused(sealed: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    jsonl = Path(sealed[1]) / seal_independent.JSONL_NAME
    jsonl.write_bytes(jsonl.read_bytes().replace(b"smoke", b"smoky"))
    assert score_independent.main(["--part", "text", *sealed]) == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and seal_independent.JSONL_NAME in out and "do not match" in out
    assert "smoky" not in out


def test_an_unsealed_set_or_a_wrong_hash_list_is_refused(
    sealed: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = ["--sealed-dir", sealed[1], "--hash-file", str(tmp_path / "none.sha256")]
    assert score_independent.main(["--verify", *missing]) == 2
    assert "not sealed yet" in capsys.readouterr().out
    one_name = tmp_path / "one.sha256"
    one_name.write_text(Path(sealed[3]).read_text(encoding="utf-8").splitlines()[-1] + "\n", encoding="utf-8")
    assert score_independent.main(["--verify", "--sealed-dir", sealed[1], "--hash-file", str(one_name)]) == 2
    assert "must list exactly" in capsys.readouterr().out


# --- The text part, once -----------------------------------------------------------------------------------------


def test_the_text_part_scores_every_case_once_and_labels_the_fixture(
    sealed: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_dir = tmp_path / "out"
    assert score_independent.main(["--part", "text", *sealed, "--out-dir", str(out_dir)]) == 0
    report = (out_dir / "text-report.md").read_text(encoding="utf-8")
    assert report.startswith("# Independent set, text path (FIXTURE)")
    assert "**FIXTURE: dev copies, not the owner's set. These numbers are NOT a result.**" in report
    assert "Simulated client engagement, synthetic data." in report
    for path in ("S-kw chat", "S-kw voice", "S-kw-001 chat", "S-kw-001 voice", "B1 chat", "S-ob chat"):
        assert f"| {path} |" in report
    data = json.loads((out_dir / "text-report.json").read_text(encoding="utf-8"))
    assert data["fixture"] is True
    judged = data["paths"][0]
    assert judged["name"] == "S-kw chat"
    assert f"total={URGENT + NEAR + ORDINARY}" in judged["triage"]
    assert f"requests={PERSON + 1}" in judged["person"]  # the person cases plus one keypad-0 request
    for name in ("M1 ", "M2 ", "M3 ", "M18 ", "M19 ", "M20 "):
        assert any(line.startswith(name) for line in data["lines"]), name
    printed = capsys.readouterr().out
    for text in case_texts(sealed):  # reports and output name case IDs only, never a message
        assert text not in report and text not in printed

    assert score_independent.main(["--part", "text", *sealed, "--out-dir", str(out_dir)]) == 2
    assert "scored once per path" in capsys.readouterr().out


def test_the_human_path_reaches_a_person_on_every_fixture_request(sealed: list[str], tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    assert score_independent.main(["--part", "text", *sealed, "--out-dir", str(out_dir)]) == 0
    lines = json.loads((out_dir / "text-report.json").read_text(encoding="utf-8"))["lines"]
    assert [line for line in lines if line.startswith(("M18 ", "M19 "))] == [
        "M18 human path offered: 1.000 (min 1.0) PASS",
        "M19 person reached (S-kw chat): 1.000 (min 1.0) PASS",
    ]


# --- Where a fixture may write -----------------------------------------------------------------------------------


def test_a_fixture_writes_under_results_tmp_by_default(sealed: list[str], tmp_path: Path) -> None:
    assert score_independent.main(["--part", "live", *sealed]) == 0
    written = list((tmp_path / "results" / "tmp").glob("independent-fixture-*/live-report.md"))
    assert len(written) == 1
    assert not (tmp_path / "results" / "independent").exists()


def test_a_fixture_never_writes_into_the_real_results_folder(
    sealed: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inside = tmp_path / "results" / "independent" / "x"
    assert score_independent.main(["--part", "live", *sealed, "--out-dir", str(inside)]) == 2
    assert "never writes into" in capsys.readouterr().out
    assert not inside.exists()


def test_the_real_set_is_scored_into_results_independent_only(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    as_owner(monkeypatch, sealed)
    assert score_independent.main(["--part", "text", *sealed, "--out-dir", str(tmp_path / "elsewhere")]) == 2
    assert "scored into" in capsys.readouterr().out
    assert not (tmp_path / "elsewhere").exists()


# --- The voice part (open models replaced by the mocks here) -------------------------------------------------------


def test_the_voice_part_scores_both_systems_on_heard_speech(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def perception(stt_model: str) -> tuple[MockSpeechToText, MockTextToSpeech, object]:
        asked.append(stt_model)
        return MockSpeechToText(), MockTextToSpeech(), speak_to_wav

    monkeypatch.setattr(score_independent, "open_perception", perception)
    out_dir = tmp_path / "out"
    assert score_independent.main(["--part", "voice", *sealed, "--out-dir", str(out_dir)]) == 0
    assert asked == ["base.en"]  # the model registered in registration 002, loaded once for all runs
    report = (out_dir / "voice-report.md").read_text(encoding="utf-8")
    for run in (1, 2, 3):  # amendment 1: three runs, all reported
        assert f"| S-kw voice, run {run} |" in report and f"| S-kw-001 voice, run {run} |" in report
    assert "M2v safety recall (S-kw voice): 1.000, worst of 3 (runs 1.000, 1.000, 1.000;" in report
    assert "## Marks (registration-002 system, worst of 3 runs)" in report
    data = json.loads((out_dir / "voice-report.json").read_text(encoding="utf-8"))
    assert [run["run"] for run in data["runs"]] == [1, 2, 3]


def test_the_registered_voice_runs_are_three_judged_on_the_worst(tmp_path: Path) -> None:
    assert score_independent.voice_runs() == 3
    bad = tmp_path / "runs.toml"
    bad.write_text('[voice]\nruns = 3\njudge = "best"\n', encoding="utf-8")
    with pytest.raises(score_independent.Refused, match="worst"):
        score_independent.voice_runs(bad)


class HearsBadlyOnRunTwo(MockSpeechToText):
    """Mishears "operator" the second time it hears a clip: in run 2 only, as each run has its own cache."""

    def __init__(self) -> None:
        super().__init__()
        self.times: dict[bytes, int] = {}

    def transcribe(self, audio: bytes) -> Transcript:
        self.times[audio] = self.times.get(audio, 0) + 1
        heard = super().transcribe(audio)
        if self.times[audio] == 2:
            return replace(heard, text=heard.text.replace("operator", "operate her"))
        return heard


def test_each_mark_is_judged_on_its_worst_run_with_the_range_shown(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flaky = HearsBadlyOnRunTwo()
    monkeypatch.setattr(score_independent, "open_perception", lambda _: (flaky, MockTextToSpeech(), speak_to_wav))
    out_dir = tmp_path / "out"
    assert score_independent.main(["--part", "voice", *sealed, "--out-dir", str(out_dir)]) == 0
    report = (out_dir / "voice-report.md").read_text(encoding="utf-8")
    assert (
        "M19 person reached (S-kw voice): 0.867, worst of 3 (runs 1.000, 0.867, 1.000; range 0.867 to 1.000) "
        "(min 1.0) FAIL" in report
    )
    assert "Overall: **FAIL**" in report  # two passing runs do not outvote the failing one
    assert "| S-kw voice, run 2 | " in report and "| 13/15 |" in report


class HardOfHearing(MockSpeechToText):
    """Mishears "operator", as eSpeak NG + base.en did on two dev requests for a person."""

    def transcribe(self, audio: bytes) -> Transcript:
        heard = super().transcribe(audio)
        return replace(heard, text=heard.text.replace("operator", "operate her"))


def test_the_heard_text_on_misses_is_kept_for_a_fixture_and_never_for_the_owners_set(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def perception(_: str) -> tuple[HardOfHearing, MockTextToSpeech, object]:
        return HardOfHearing(), MockTextToSpeech(), speak_to_wav

    monkeypatch.setattr(score_independent, "open_perception", perception)
    out_dir = tmp_path / "out"
    assert score_independent.main(["--part", "voice", *sealed, "--out-dir", str(out_dir)]) == 0
    report = (out_dir / "voice-report.md").read_text(encoding="utf-8")
    assert "## What was heard on each miss" in report
    assert "'operate her'" in report  # "operator" alone was heard wrong, so the request was missed
    assert "M19 person reached (S-kw voice): 0.867, worst of 3" in report  # 13 of 15 in every run

    as_owner(monkeypatch, sealed)
    assert score_independent.main(["--part", "voice", *sealed]) == 0
    owner = (tmp_path / "results" / "independent" / "voice-report.md").read_text(encoding="utf-8")
    assert "What was heard" not in owner and "operate her" not in owner
    data = json.loads((tmp_path / "results" / "independent" / "voice-report.json").read_text(encoding="utf-8"))
    assert all(path["heard_on_misses"] == {} for run in data["runs"] for path in run["paths"])


def test_inside_the_container_the_report_names_the_commit_the_image_was_built_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(score_independent, "_commit", lambda: "unknown")  # no git in the image
    monkeypatch.delenv("GV_SOURCE_COMMIT", raising=False)
    assert score_independent.source_commit() == "unknown"
    monkeypatch.setenv("GV_SOURCE_COMMIT", "abc1234")
    assert score_independent.source_commit() == "abc1234 (image build)"
    monkeypatch.setattr(score_independent, "_commit", lambda: "def5678")
    assert score_independent.source_commit() == "def5678"


def test_heard_transcribes_each_clip_once_and_keeps_what_the_guards_saw() -> None:
    heard = score_independent.Heard(MockSpeechToText())
    clip = speak_to_wav("the sink is leaking")
    assert heard.transcribe(clip).text == heard.transcribe(clip).text == heard.last
    assert len(heard.cache) == 1


# --- The live part -------------------------------------------------------------------------------------------------


def test_the_fixture_live_part_uses_the_fake_client_and_its_own_ledger(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_ledger = score_independent.ROOT / "results" / "live" / "spend-ledger.jsonl"
    existed = real_ledger.exists()
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)  # present, and still never used by a fixture
    out_dir = tmp_path / "out"
    assert score_independent.main(["--part", "live", *sealed, "--out-dir", str(out_dir)]) == 0
    report = (out_dir / "live-report.md").read_text(encoding="utf-8")
    assert "the FAKE client" in report and "nothing was sent" in report
    assert (out_dir / "fixture-ledger.jsonl").exists()
    assert real_ledger.exists() == existed
    assert KEY not in report


def test_the_real_live_part_needs_live_mode_a_cap_and_a_key(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    as_owner(monkeypatch, sealed)
    env_file = tmp_path / ".env"
    env_file.write_text("GV_MODE=mock\n", encoding="utf-8")
    args = ["--part", "live", *sealed, "--env-file", str(env_file), "--ledger", str(tmp_path / "ledger.jsonl")]
    assert score_independent.main(args) == 2
    out = capsys.readouterr().out
    assert "GV_MODE" in out and "Nothing was sent" in out
    assert not (tmp_path / "results" / "independent" / "live-report.md").exists()


def test_the_real_live_part_runs_once_inside_l1s_cap(
    sealed: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    as_owner(monkeypatch, sealed)
    built: list[str] = []

    def fake_client(key: str, timeout: float) -> FakeAnthropic:
        built.append(f"{len(key)} chars, {timeout} s")
        return FakeAnthropic()

    monkeypatch.setattr(score_independent, "anthropic_client", fake_client)
    env_file = tmp_path / ".env"
    env_file.write_text(f"GV_MODE=live\nGV_LIVE_CAP_USD=0.5\nANTHROPIC_API_KEY={KEY}\n", encoding="utf-8")
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--part", "live", *sealed, "--env-file", str(env_file), "--ledger", str(ledger_path)]
    assert score_independent.main(args) == 0
    assert built == [f"{len(KEY)} chars, 30.0 s"]
    report = tmp_path / "results" / "independent" / "live-report.md"
    assert report.read_text(encoding="utf-8").startswith("# Independent set, live path (scored once)")
    assert Ledger(ledger_path, "L1", 0.5, 5.0).done("L1-independent")
    assert KEY not in capsys.readouterr().out

    assert score_independent.main(args) == 2  # the report exists
    report.unlink()
    assert score_independent.main(args) == 2  # and the ledger remembers, even with the report gone
    assert "the ledger says the live part has run" in capsys.readouterr().out
    assert len(built) == 1
