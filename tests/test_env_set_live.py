"""scripts/env_set_live.ps1, run for real in PowerShell against a .env in tmp_path with a made-up key.

The script only rewrites a file; it sends nothing. Skipped where neither pwsh nor Windows PowerShell exists (GitHub's
Ubuntu and Windows runners have both).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from guestvoice.spend import load_config
from scripts import live_run

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "env_set_live.ps1"
SHELL = shutil.which("pwsh") or shutil.which("powershell")
KEY = "sk-ant-" + "f" * 40  # a made-up value of the right shape; no output may contain it
OTHER_KEY = "sk-ant-" + "g" * 40
CONFIG = load_config()

pytestmark = pytest.mark.skipif(SHELL is None, reason="no PowerShell on this machine")


@pytest.fixture(autouse=True)
def _no_owner_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in live_run.ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def run_script(env_file: Path, *args: str, key: str | None = None) -> subprocess.CompletedProcess[str]:
    command = [str(SHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)]
    command += ["-EnvFile", str(env_file), *args]
    if key is not None:
        command.append("-KeyFromStdin")
    return subprocess.run(command, input=(key or "") + "\n", capture_output=True, text=True, timeout=120, check=False)


def values(env_file: Path) -> dict[str, str]:
    pairs = (line.partition("=") for line in env_file.read_text(encoding="utf-8").splitlines() if "=" in line)
    return {name: value for name, _, value in pairs}


def start(tmp_path: Path) -> Path:
    env_file = tmp_path / ".env"
    env_file.write_text(f"KEEP_ME=1\nGV_MODE=mock\n# a comment\nANTHROPIC_API_KEY={OTHER_KEY}\nLAST=2\n", "utf-8")
    return env_file


def test_on_sets_live_mode_the_committed_cap_and_the_key_and_keeps_every_other_line(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    result = run_script(env_file, "-Run", "L1", key=KEY)
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_file.read_text(encoding="utf-8").splitlines() == [
        "KEEP_ME=1",
        "GV_MODE=live",
        "# a comment",
        f"ANTHROPIC_API_KEY={KEY}",
        "LAST=2",
        "GV_LIVE_CAP_USD=0.50",
    ]
    assert not env_file.read_bytes().startswith(b"\xef\xbb\xbf")  # no byte-order mark
    assert sorted(p.name for p in tmp_path.iterdir()) == [".env"]  # no backup copy
    printed = result.stdout + result.stderr
    assert KEY not in printed and OTHER_KEY not in printed
    assert "ANTHROPIC_API_KEY, GV_LIVE_CAP_USD, GV_MODE" in printed
    assert "OPENAI_API_KEY" not in env_file.read_text(encoding="utf-8")  # Anthropic only


@pytest.mark.parametrize("run", ["L1", "L2", "L3", "reserve"])
def test_each_run_gets_its_own_committed_cap(run: str, tmp_path: Path) -> None:
    env_file = start(tmp_path)
    assert run_script(env_file, "-Run", run, key=KEY).returncode == 0
    assert values(env_file)["GV_LIVE_CAP_USD"] == f"{CONFIG['runs'][run]['cap_usd']:.2f}"


def test_what_it_writes_passes_the_live_run_checks(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    assert run_script(env_file, "-Run", "L3", key=KEY).returncode == 0
    env = live_run.read_env(env_file)
    ledger, keys = live_run.check_live_env("L3", env, CONFIG, tmp_path / "ledger.jsonl", ["ANTHROPIC_API_KEY"])
    assert ledger.cap_usd == 2.0
    assert keys == {"ANTHROPIC_API_KEY": KEY}


def test_a_lower_cap_is_allowed_and_a_higher_or_zero_cap_is_refused(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    assert run_script(env_file, "-Run", "L3", "-CapUsd", "1.25", key=KEY).returncode == 0
    assert values(env_file)["GV_LIVE_CAP_USD"] == "1.25"
    before = env_file.read_bytes()
    for cap in ("2.01", "0", "-1"):
        result = run_script(env_file, "-Run", "L3", "-CapUsd", cap, key=KEY)
        assert result.returncode == 2, cap
        assert "Nothing was changed" in result.stdout
        assert env_file.read_bytes() == before


def test_a_key_of_the_wrong_shape_is_refused_and_not_echoed(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    before = env_file.read_bytes()
    wrong = "sk-test-" + "h" * 40
    for key in (wrong, "", "sk-ant-short"):
        result = run_script(env_file, "-Run", "L1", key=key)
        assert result.returncode == 2
        assert "not the shape" in result.stdout
        assert (key or "\x00") not in result.stdout + result.stderr
        assert env_file.read_bytes() == before


def test_keep_key_reuses_the_key_in_the_file_and_needs_one(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    result = run_script(env_file, "-Run", "L2", "-KeepKey")
    assert result.returncode == 0, result.stdout + result.stderr
    assert values(env_file)["ANTHROPIC_API_KEY"] == OTHER_KEY
    assert values(env_file)["GV_LIVE_CAP_USD"] == "1.50"
    assert OTHER_KEY not in result.stdout
    empty = tmp_path / "empty.env"
    empty.write_text("ANTHROPIC_API_KEY=\n", encoding="utf-8")
    assert run_script(empty, "-Run", "L2", "-KeepKey").returncode == 2
    assert empty.read_text(encoding="utf-8") == "ANTHROPIC_API_KEY=\n"


def test_off_goes_back_to_mock_and_empties_the_keys(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    assert run_script(env_file, "-Run", "L1", key=KEY).returncode == 0
    result = run_script(env_file, "-Off")
    assert result.returncode == 0
    found = values(env_file)
    assert (found["GV_MODE"], found["GV_LIVE_CAP_USD"], found["ANTHROPIC_API_KEY"]) == ("mock", "", "")
    assert found["OPENAI_API_KEY"] == ""
    assert (found["KEEP_ME"], found["LAST"]) == ("1", "2")
    with pytest.raises(live_run.Refused, match="GV_MODE"):
        live_run.check_live_env("L1", live_run.read_env(env_file), CONFIG, tmp_path / "l.jsonl", ["ANTHROPIC_API_KEY"])


def test_it_needs_exactly_one_of_run_or_off(tmp_path: Path) -> None:
    env_file = start(tmp_path)
    assert run_script(env_file).returncode == 2
    assert run_script(env_file, "-Run", "L1", "-Off").returncode == 2
    assert run_script(env_file, "-Run", "L9", key=KEY).returncode != 0


def test_a_missing_env_file_is_created(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    result = run_script(env_file, "-Run", "L1", key=KEY)
    assert result.returncode == 0, result.stdout + result.stderr
    assert values(env_file) == {"GV_MODE": "live", "GV_LIVE_CAP_USD": "0.50", "ANTHROPIC_API_KEY": KEY}
    assert "Created" in result.stdout
