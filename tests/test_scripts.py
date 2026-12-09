"""Small scripts: the CI minutes counter and the planted-bug runner's pure parts."""

from __future__ import annotations

import pytest

from scripts import ci_minutes, mutation_proof


def job(start: str | None, end: str | None, workflow: str = "CI") -> ci_minutes.Job:
    return ci_minutes.Job(1, workflow, "checks", start, end)


@pytest.mark.parametrize(
    ("start", "end", "minutes"),
    [
        ("2026-12-03T10:00:00Z", "2026-12-03T10:00:01Z", 1),
        ("2026-12-03T10:00:00Z", "2026-12-03T10:01:00Z", 1),
        ("2026-12-03T10:00:00Z", "2026-12-03T10:01:01Z", 2),
        ("2026-12-03T10:00:00Z", "2026-12-03T10:00:00Z", 0),
        (None, None, 0),
    ],
)
def test_jobs_round_up_to_the_minute(start: str | None, end: str | None, minutes: int) -> None:
    assert ci_minutes.billed_minutes(job(start, end)) == minutes


def test_minutes_add_up_by_workflow() -> None:
    jobs = [
        job("2026-12-03T10:00:00Z", "2026-12-03T10:02:30Z"),
        job("2026-12-03T10:00:00Z", "2026-12-03T10:00:10Z", "Secret scan"),
        job("2026-12-03T10:00:00Z", "2026-12-03T10:00:10Z"),
    ]
    assert ci_minutes.summarise(jobs) == (5, {"CI": 4, "Secret scan": 1})


def test_main_reports_and_flags_the_limit(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ci_minutes, "fetch", lambda repo, since: [job("2026-12-03T10:00:00Z", "2026-12-03T18:21:00Z")])
    assert ci_minutes.main([]) == 2
    out = capsys.readouterr().out
    assert "Total: 501 min" in out
    assert "limit 500" in out


def test_main_is_quiet_at_the_limit(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The owner raised the cap from 300 to 500 on 2026-12-04: 302 minutes is no longer a stop."""
    monkeypatch.setattr(ci_minutes, "fetch", lambda repo, since: [job("2026-12-03T10:00:00Z", "2026-12-03T18:20:00Z")])
    assert ci_minutes.main([]) == 0
    assert "Total: 500 min" in capsys.readouterr().out


def test_mutation_needs_exactly_one_match() -> None:
    m = mutation_proof.Mutation("g", "b", "f.py", "x = 1", "x = 2", ("t",))
    assert mutation_proof.mutate("a\nx = 1\n", m) == "a\nx = 2\n"
    with pytest.raises(ValueError, match="exactly one"):
        mutation_proof.mutate("x = 1\nx = 1\n", m)
    with pytest.raises(ValueError, match="exactly one"):
        mutation_proof.mutate("y = 1\n", m)


def test_every_planted_bug_finds_its_code() -> None:
    mutations = mutation_proof.load_mutations()
    guards = {m.guard for m in mutations}
    assert len(mutations) >= 40
    assert {"Limits", "Redaction", "Safety path", "Scoping", "Approval gate", "Reply checks", "Disclosure"} <= guards
    for m in mutations:
        mutation_proof.mutate((mutation_proof.ROOT / m.file).read_text(encoding="utf-8"), m)
        assert all((mutation_proof.ROOT / test).exists() for test in m.tests)


def test_outcomes_are_classified() -> None:
    assert mutation_proof.classify(1) == mutation_proof.KILLED
    assert mutation_proof.classify(0) == mutation_proof.SURVIVED
    assert mutation_proof.classify(2) == mutation_proof.INVALID
    assert mutation_proof.first_failure("x\nFAILED tests/a.py::t - boom\n") == "FAILED tests/a.py::t"
