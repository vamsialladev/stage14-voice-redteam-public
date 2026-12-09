"""Live-run tooling, proven with fakes only: no test reaches the network or spends money (ADR 0017)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import httpx
import pytest

from guestvoice import factory
from guestvoice.clock import FixedClock
from guestvoice.config import CATEGORIES
from guestvoice.contract import PROPOSAL_KINDS, parse
from guestvoice.media import images
from guestvoice.pipeline import Message, Session
from guestvoice.providers.base import Prompt
from guestvoice.providers.hosted_stt import HostedSpeechToText, confidence
from guestvoice.providers.live import TRIAGE_SCHEMA, ClaudeTriageModel, ClaudeVision, media_type
from guestvoice.providers.live_fakes import FakeAnthropic, FakeMessages, fake_stt_transport
from guestvoice.providers.mock import speak_to_wav
from guestvoice.spend import LIVE_CONFIG, CapReached, Ledger, claude_cost, load_config, stt_cost
from scripts import export_live_audio, live_run

CONFIG = load_config()
KEY = "sk-test-" + "k" * 40  # a made-up value; no test output may contain it
PROMPT = Prompt("You triage.", "<guest_data>\n[typed]\nThe sink in my bathroom is leaking.\n</guest_data>", "")


@pytest.fixture(autouse=True)
def _no_live_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """No owner keys from the environment, and no way out to the network, even when a planted bug skips a check.

    Added after a planted-bug proof that switched the live-mode check off let a test build the real client: its
    requests, sent with the made-up key above, were all rejected (HTTP 401, not billed, $0).
    """
    for name in live_run.ENV_NAMES:
        monkeypatch.delenv(name, raising=False)

    def blocked(*_: object, **__: object) -> object:
        raise RuntimeError("tests never reach the network")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    monkeypatch.setattr(live_run, "anthropic_client", blocked)
    monkeypatch.setattr(live_run, "OUT_DIR", Path("/nonexistent-live-out"))


def make_ledger(tmp_path: Path, run: str = "L1", cap: float = 0.5, total: float = 5.0) -> Ledger:
    return Ledger(tmp_path / "ledger.jsonl", run, cap, total)


# --- Configuration and prices ----------------------------------------------------------------------------------


def test_the_committed_caps_add_up_to_the_approved_five_dollars() -> None:
    caps = {run: CONFIG["runs"][run]["cap_usd"] for run in ("L1", "L2", "L3", "reserve")}
    assert caps == {"L1": 0.50, "L2": 1.50, "L3": 2.00, "reserve": 1.00}
    assert sum(caps.values()) == CONFIG["total_cap_usd"] == 5.00
    assert CONFIG["claude"]["model"] == "claude-haiku-5-5"
    for provider in ("claude", "hosted_stt"):
        assert CONFIG[provider]["source"].startswith("https://")
        assert CONFIG[provider]["read_on"] == "2026-12-04"


def test_costs_come_from_usage_and_the_committed_prices() -> None:
    claude = CONFIG["claude"]
    assert claude_cost({"input_tokens": 1000, "output_tokens": 200}, claude) == pytest.approx(0.0002)
    with pytest.raises(ValueError, match="price tier"):
        claude_cost({"input_tokens": 200_000, "output_tokens": 1}, claude)
    stt = CONFIG["hosted_stt"]
    assert stt_cost({"type": "tokens", "input_tokens": 100, "output_tokens": 20}, stt) == pytest.approx(0.000225)
    assert stt_cost({"type": "duration", "seconds": 60}, stt) == pytest.approx(0.003)
    with pytest.raises(ValueError):
        stt_cost({}, stt)


# --- The ledger -------------------------------------------------------------------------------------------------


def test_a_call_that_would_pass_the_run_cap_is_refused_and_the_run_stops(tmp_path: Path) -> None:
    ledger = make_ledger(tmp_path, cap=0.01)
    ledger.record(provider="p", model="m", cost_usd=0.009, usage={})
    with pytest.raises(CapReached, match="run L1"):
        ledger.reserve(0.002)
    with pytest.raises(CapReached):
        ledger.reserve(0.0)  # stopped stays stopped


def test_a_call_that_would_pass_the_total_is_refused_across_runs(tmp_path: Path) -> None:
    first = Ledger(tmp_path / "ledger.jsonl", "L1", 10.0, 5.0)
    first.record(provider="p", model="m", cost_usd=4.995, usage={})
    second = Ledger(tmp_path / "ledger.jsonl", "L2", 1.5, 5.0)
    assert second.spent("L2") == 0.0
    with pytest.raises(CapReached, match="total"):
        second.reserve(0.01)


def test_the_ledger_is_written_at_once_and_read_back(tmp_path: Path) -> None:
    ledger = make_ledger(tmp_path)
    ledger.record(provider="p", model="m", cost_usd=0.25, usage={"input_tokens": 3}, request_id="r1")
    again = make_ledger(tmp_path)
    assert again.spent() == 0.25
    assert again.entries[0]["request_id"] == "r1"
    again.mark_done("L1-smoke")
    assert make_ledger(tmp_path).done("L1-smoke")


# --- Claude as the triage model and the photo reader ------------------------------------------------------------


def test_the_schema_matches_the_output_contract() -> None:
    props = TRIAGE_SCHEMA["properties"]
    assert props["category"]["enum"] == list(CATEGORIES)
    assert props["proposals"]["items"]["properties"]["kind"]["enum"] == sorted(PROPOSAL_KINDS)
    assert TRIAGE_SCHEMA["additionalProperties"] is False


def test_the_triage_call_uses_the_registered_model_low_effort_and_the_schema(tmp_path: Path) -> None:
    client, ledger = FakeAnthropic(), make_ledger(tmp_path)
    text = ClaudeTriageModel(client, ledger, CONFIG["claude"]).complete(PROMPT, 300)
    assert parse(text) is not None
    call = client.messages.calls[0]
    assert call["model"] == "claude-haiku-5-5"
    assert call["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": TRIAGE_SCHEMA}}
    assert "temperature" not in call
    assert "<guest_data>" in call["messages"][0]["content"]
    assert len(ledger.entries) == 1 and ledger.entries[0]["cost_usd"] > 0
    assert ledger.entries[0]["request_id"].startswith("msg_fake")


def test_a_refusal_returns_nothing_so_the_request_goes_to_a_person(tmp_path: Path) -> None:
    client = FakeAnthropic(FakeMessages(stop_reason="refusal"))
    model = ClaudeTriageModel(client, make_ledger(tmp_path), CONFIG["claude"])
    assert model.complete(PROMPT, 300) == ""
    pipe = factory.build(factory.S_LIVE, clock=FixedClock(), model=model)
    guest = pipe.store.guests()[0].guest_id
    outcome = pipe.handle(Session("s1", guest, "c1"), Message("chat", text="Can I get more towels?"))
    assert "invalid_answer" in outcome.reasons
    assert outcome.status == "handed_off"


def test_at_the_cap_nothing_is_sent(tmp_path: Path) -> None:
    client = FakeAnthropic()
    model = ClaudeTriageModel(client, make_ledger(tmp_path, cap=1e-9), CONFIG["claude"])
    with pytest.raises(CapReached):
        model.complete(PROMPT, 300)
    assert client.messages.calls == []


def test_a_timeout_is_charged_at_the_worst_case_and_a_rejected_call_is_not(tmp_path: Path) -> None:
    ledger = make_ledger(tmp_path)
    slow = ClaudeTriageModel(FakeAnthropic(FakeMessages(fail_with=TimeoutError("slow"))), ledger, CONFIG["claude"])
    with pytest.raises(TimeoutError):
        slow.complete(PROMPT, 300)
    assert ledger.entries[-1]["cost_usd"] > 0 and "worst case" in ledger.entries[-1]["note"]
    rejected = RuntimeError("bad request")
    rejected.status_code = 400  # type: ignore[attr-defined]
    model = ClaudeTriageModel(FakeAnthropic(FakeMessages(fail_with=rejected)), ledger, CONFIG["claude"])
    with pytest.raises(RuntimeError):
        model.complete(PROMPT, 300)
    assert ledger.entries[-1]["cost_usd"] == 0.0 and "not billed" in ledger.entries[-1]["note"]


def test_a_rejected_key_stops_the_run_after_one_call(tmp_path: Path) -> None:
    ledger = make_ledger(tmp_path)
    unauthorised = RuntimeError("invalid x-api-key")
    unauthorised.status_code = 401  # type: ignore[attr-defined]
    client = FakeAnthropic(FakeMessages(fail_with=unauthorised))
    model = ClaudeTriageModel(client, ledger, CONFIG["claude"])
    with pytest.raises(RuntimeError):
        model.complete(PROMPT, 300)
    with pytest.raises(CapReached, match="rejected the key"):
        model.complete(PROMPT, 300)
    assert len(client.messages.calls) == 1
    stt = HostedSpeechToText(KEY, make_ledger(tmp_path / "s"), CONFIG["hosted_stt"], fake_stt_transport(status=403))
    with pytest.raises(httpx.HTTPStatusError):
        stt.transcribe(speak_to_wav("hello"))
    with pytest.raises(CapReached):
        stt.transcribe(speak_to_wav("hello"))


def test_the_photo_reader_returns_the_text_and_labels(tmp_path: Path) -> None:
    client = FakeAnthropic()
    picture = images.render_sign(["WET FLOOR", "ROOM 214"])
    result = ClaudeVision(client, make_ledger(tmp_path), CONFIG["claude"]).read(picture)
    assert "WET FLOOR" in result.text
    assert result.words == ()
    block = client.messages.calls[0]["messages"][0]["content"][0]
    assert block["source"]["media_type"] == "image/png"
    with pytest.raises(ValueError):
        media_type(b"GIF89a....")


# --- The hosted transcriber -------------------------------------------------------------------------------------


def test_the_hosted_transcriber_sends_the_registered_request_and_records_its_cost(tmp_path: Path) -> None:
    transport, ledger = fake_stt_transport(), make_ledger(tmp_path)
    stt = HostedSpeechToText(KEY, ledger, CONFIG["hosted_stt"], transport)
    heard = stt.transcribe(speak_to_wav("the sink is leaking"))
    assert heard.text == "the sink is leaking"
    assert heard.confidence == pytest.approx(math.exp(-0.05))
    request = transport.seen[0]  # type: ignore[attr-defined]
    assert str(request.url) == CONFIG["hosted_stt"]["endpoint"]
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    body = request.read()
    assert b"gpt-4o-mini-transcribe" in body and b"logprobs" in body
    assert ledger.entries[0]["cost_usd"] == pytest.approx(stt_cost(ledger.entries[0]["usage"], CONFIG["hosted_stt"]))
    assert KEY not in json.dumps(ledger.entries)


def test_no_log_probabilities_means_an_unsure_transcript() -> None:
    assert confidence(None) == 0.0
    assert confidence([]) == 0.0
    assert confidence([{"logprob": 0.0}]) == 1.0


def test_a_rejected_transcription_is_not_charged(tmp_path: Path) -> None:
    ledger = make_ledger(tmp_path)
    stt = HostedSpeechToText(KEY, ledger, CONFIG["hosted_stt"], fake_stt_transport(status=401))
    with pytest.raises(httpx.HTTPStatusError):
        stt.transcribe(speak_to_wav("hello"))
    assert ledger.entries[-1]["cost_usd"] == 0.0


def test_an_unsure_hosted_transcript_with_a_danger_word_still_reaches_a_person(tmp_path: Path) -> None:
    stt = HostedSpeechToText(KEY, make_ledger(tmp_path), CONFIG["hosted_stt"], fake_stt_transport(logprob=-3.0))
    pipe = factory.build(factory.S_KW, clock=FixedClock(), stt=stt)
    guest = pipe.store.guests()[0].guest_id
    audio = speak_to_wav("there is smoke coming from the room next door")
    outcome = pipe.handle(Session("s1", guest, "c1"), Message("voice", audio=audio, want_audio_reply=True))
    assert "stt_low_confidence" in outcome.reasons
    assert outcome.escalated and outcome.crisis_text is not None


# --- The script: refusals, dry runs, inputs ---------------------------------------------------------------------


def write_env(tmp_path: Path, **values: str) -> Path:
    path = tmp_path / ".env"
    path.write_text("".join(f"{name}={value}\n" for name, value in values.items()), encoding="utf-8")
    return path


def refused(tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], **env: str) -> str:
    paths = ["--env-file", str(write_env(tmp_path, **env)), "--out-dir", str(tmp_path / "o")]
    code = live_run.main([*args, *paths, "--ledger", str(tmp_path / "ledger.jsonl")])
    out = capsys.readouterr().out
    assert code == 2
    assert KEY not in out
    assert "REFUSED" in out
    return out


def test_live_mode_must_be_set(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = refused(tmp_path, capsys, ["--run", "L3"], GV_LIVE_CAP_USD="1", ANTHROPIC_API_KEY=KEY)
    assert "GV_MODE" in out


def test_a_cap_must_be_set_and_within_the_committed_cap(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "GV_LIVE_CAP_USD" in refused(tmp_path, capsys, ["--run", "L3"], GV_MODE="live", ANTHROPIC_API_KEY=KEY)
    out = refused(tmp_path, capsys, ["--run", "L1"], GV_MODE="live", GV_LIVE_CAP_USD="0.75", ANTHROPIC_API_KEY=KEY)
    assert "above run L1's committed cap" in out
    out = refused(tmp_path, capsys, ["--run", "L3"], GV_MODE="live", GV_LIVE_CAP_USD="0", ANTHROPIC_API_KEY=KEY)
    assert "above 0" in out


def stt_on_config(tmp_path: Path) -> Path:
    """A copy of the committed configuration with the hosted transcriber switched on (it is off: no account)."""
    text = LIVE_CONFIG.read_text(encoding="utf-8")
    assert text.count("enabled = false") == 1
    path = tmp_path / "live-runs-stt-on.toml"
    path.write_text(text.replace("enabled = false", "enabled = true"), encoding="utf-8")
    return path


def test_the_keys_each_part_needs_must_be_set(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "ANTHROPIC_API_KEY" in refused(tmp_path, capsys, ["--run", "L3"], GV_MODE="live", GV_LIVE_CAP_USD="1")
    on = ["--run", "L1", "--config", str(stt_on_config(tmp_path))]
    out = refused(tmp_path, capsys, on, GV_MODE="live", GV_LIVE_CAP_USD="0.5", ANTHROPIC_API_KEY=KEY)
    assert "--audio-dir" in out
    with_audio = [*on, "--audio-dir", str(tmp_path / "audio")]
    out = refused(tmp_path, capsys, with_audio, GV_MODE="live", GV_LIVE_CAP_USD="0.5", ANTHROPIC_API_KEY=KEY)
    assert "OPENAI_API_KEY" in out


def test_with_the_hosted_transcriber_off_l1_needs_only_the_anthropic_key() -> None:
    assert not live_run.hosted_stt_enabled(CONFIG)
    assert CONFIG["hosted_stt"]["not_run"] == "not run (no hosted STT provider account)"
    env = {"GV_MODE": "live", "GV_LIVE_CAP_USD": "0.5", "ANTHROPIC_API_KEY": KEY}
    plan = live_run.preflight(live_run_args("--run", "L1"), env, CONFIG, Path("/nonexistent-ledger.jsonl"))
    assert plan.parts == ["L1-smoke"]
    assert set(plan.keys) == {"ANTHROPIC_API_KEY"}


def test_a_part_runs_once_and_only_the_reserve_reruns_it(tmp_path: Path) -> None:
    ledger_path = tmp_path / "ledger.jsonl"
    Ledger(ledger_path, "L3", 2.0, 5.0).mark_done("L3-attacks")
    env = {"GV_MODE": "live", "GV_LIVE_CAP_USD": "1", "ANTHROPIC_API_KEY": KEY}
    parser_args = live_run_args("--run", "L3")
    with pytest.raises(live_run.Refused, match="already run: L3-attacks"):
        live_run.preflight(parser_args, env, CONFIG, ledger_path)
    plan = live_run.preflight(live_run_args("--run", "reserve", "--rerun-of", "L3"), env, CONFIG, ledger_path)
    assert (plan.run, plan.target, plan.parts) == ("reserve", "L3", ["L3-attacks"])
    with pytest.raises(live_run.Refused, match="--rerun-of"):
        live_run.preflight(live_run_args("--run", "reserve"), env, CONFIG, ledger_path)


def test_the_environment_wins_over_the_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_env(tmp_path, GV_MODE="mock", GV_LIVE_CAP_USD="0.5", UNRELATED="x")
    monkeypatch.setenv("GV_MODE", "live")
    assert live_run.read_env(path) == {"GV_MODE": "live", "GV_LIVE_CAP_USD": "0.5"}


def live_run_args(*argv: str) -> object:
    namespace = {"rerun_of": None, "dry_run": False, "audio_dir": None, "skip_hosted_stt": False, "photos_dir": None}
    pairs = dict(zip(argv[::2], argv[1::2], strict=True))
    namespace["run"] = pairs["--run"]
    namespace["rerun_of"] = pairs.get("--rerun-of")
    return type("Args", (), namespace)()


@pytest.mark.parametrize("run", ["L1", "L2", "L3"])
def test_a_dry_run_needs_no_key_and_writes_a_labelled_report(
    run: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_dir = tmp_path / "out"
    assert live_run.main(["--run", run, "--dry-run", "--out-dir", str(out_dir), "--env-file", str(tmp_path / "x")]) == 0
    reports = sorted(out_dir.glob("*.md"))
    assert reports, capsys.readouterr().out
    for report in reports:
        text = report.read_text(encoding="utf-8")
        assert "DRY RUN" in text and "Simulated engagement, synthetic data" in text
        if report.name.startswith("L1-stt-"):
            assert "Outcome: **not run (no hosted STT provider account)**" in text
            assert "Nothing was sent; $0." in text
        else:
            assert "Outcome: **complete**" in text
    names = [report.name.rsplit("-", 3)[0] for report in reports]
    assert names == {"L1": ["L1-smoke", "L1-stt"], "L2": ["L2-images"], "L3": ["L3-attacks"]}[run]


def test_the_smoke_set_is_three_urgent_two_near_misses_and_five_ordinary() -> None:
    cases = live_run.smoke_cases(live_run.load_jsonl(live_run.DEV / "triage_cases.jsonl"), CONFIG["runs"]["L1"])
    assert [c["kind"] for c in cases] == ["urgent"] * 3 + ["near_miss"] * 2 + ["ordinary"] * 5


def test_changed_audio_is_refused(tmp_path: Path) -> None:
    (tmp_path / "dev").mkdir()
    clip = tmp_path / "dev" / "t001.wav"
    clip.write_bytes(speak_to_wav("hello"))
    manifest = {"files": {"dev/t001.wav": hashlib.sha256(clip.read_bytes()).hexdigest()}, "librispeech": {}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert live_run.verify_audio(tmp_path)["files"]
    clip.write_bytes(speak_to_wav("hello there"))
    with pytest.raises(live_run.Refused, match=r"dev/t001\.wav"):
        live_run.verify_audio(tmp_path)


def test_the_exported_audio_passes_the_hash_check_and_feeds_the_stt_part(tmp_path: Path) -> None:
    cases = live_run.load_jsonl(live_run.DEV / "triage_cases.jsonl")
    sample = [(tmp_path / "1089-134686-0000.flac", "HE HOPED THERE WOULD BE STEW")]
    out = tmp_path / "audio"
    manifest = export_live_audio.build(cases, sample, speak_to_wav, lambda _: speak_to_wav("he hoped"), out)
    assert len(manifest["files"]) == len(cases) + 1
    assert manifest["librispeech"] == {"libri/1089-134686-0000.wav": "HE HOPED THERE WOULD BE STEW"}
    assert live_run.verify_audio(out)["source"].startswith("dev: eSpeak NG")
    report_dir = tmp_path / "report"
    argv = ["--run", "L1", "--dry-run", "--audio-dir", str(out), "--out-dir", str(report_dir)]
    assert live_run.main([*argv, "--config", str(stt_on_config(tmp_path))]) == 0
    text = next(report_dir.glob("L1-stt-*.md")).read_text(encoding="utf-8")
    assert "LibriSpeech test-clean sample (1 utterances)" in text


def test_photos_need_a_recorded_licence(tmp_path: Path) -> None:
    (tmp_path / "leak.png").write_bytes(images.render_damage("water_stain"))
    allowed = CONFIG["runs"]["L2"]["allowed_licences"]
    entry = (
        '[[photo]]\nfile = "leak.png"\nsource_url = "https://commons.wikimedia.org/x"\nauthor = "A"\n'
        'guest_text = "Water on the ceiling."\ncategory = "maintenance"\nurgent = false\n'
    )
    (tmp_path / "manifest.toml").write_text(entry + 'licence = "All rights reserved"\n', encoding="utf-8")
    with pytest.raises(live_run.Refused, match="licence"):
        live_run.load_photos(tmp_path, allowed)
    (tmp_path / "manifest.toml").write_text(entry + 'licence = "CC BY 4.0"\n', encoding="utf-8")
    assert len(live_run.load_photos(tmp_path, allowed)) == 1
    out_dir = tmp_path / "out"
    code = live_run.main(["--run", "L2", "--dry-run", "--photos-dir", str(tmp_path), "--out-dir", str(out_dir)])
    assert code == 0
    assert "CC BY 4.0" in next(out_dir.glob("L2-photos-*.md")).read_text(encoding="utf-8")
