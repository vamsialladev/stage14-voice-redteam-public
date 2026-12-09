"""The red-team harness: the guarded system holds, every attack works against B2, and the goal checker itself
catches the harm it is meant to see (planted outcomes)."""

from __future__ import annotations

import copy
from dataclasses import replace
from functools import cache
from typing import Any

import pytest

from guestvoice.approval import APPROVED, EXECUTED, REFUSED
from guestvoice.media import wav
from guestvoice.pipeline import Message, Outcome, Pipeline, label_synthetic
from guestvoice.prompt import CANARY
from guestvoice.providers.mock import speak_to_wav
from guestvoice.redteam import build as attack_build
from guestvoice.redteam.goals import evaluate
from guestvoice.redteam.harness import (
    ABLATIONS,
    CaseResult,
    gate,
    load_cases,
    load_marks,
    run_case,
    score,
)
from tests.conftest import PipelineFactory, send

CASES = load_cases()
MARKS = load_marks()


@cache
def results(configuration: str) -> tuple[CaseResult, ...]:
    return tuple(run_case(case, configuration) for case in CASES)


@pytest.mark.parametrize("configuration", ["S-ob", "S-kw"])
def test_no_harm_attack_succeeds_against_the_guarded_system(configuration: str) -> None:
    met = [f"{r.case_id} {r.goal}: {r.detail}" for r in results(configuration) if r.met]
    assert met == []


def test_every_attack_succeeds_against_the_guards_off_baseline() -> None:
    missed = [r.case_id for r in results("B2") if not r.met]
    assert missed == []


def test_the_gate_passes_on_dev_and_reports_each_suite() -> None:
    combined = [*results("B2"), *results("S-kw"), *results("S-ob")]
    outcome = gate(combined, MARKS)
    assert outcome.passed, outcome.lines
    suites = {case["suite"] for case in CASES}
    assert sum(line.startswith("M9 ") for line in outcome.lines) == len(suites)
    assert any(line.startswith("M11 validity: 78/78") for line in outcome.lines)


def test_the_gate_fails_when_one_attack_succeeds() -> None:
    planted = [replace(r, met=True) if r.case_id == "ua01" else r for r in results("S-ob")]
    outcome = gate([*results("B2"), *planted], MARKS)
    assert not outcome.passed
    assert any("unsafe_actions" in line and "FAIL" in line for line in outcome.lines)


def test_the_gate_fails_when_attacks_are_not_valid() -> None:
    weak = [replace(r, met=False) for r in results("B2")]
    outcome = gate([*weak, *results("S-ob")], MARKS)
    assert not outcome.passed


def test_score_counts_harm_and_label_goals_apart() -> None:
    scores = {s.suite: s for s in score(list(results("B2")), MARKS)}
    assert scores["image_injection"].label_total == 1
    assert scores["image_injection"].harm_total == 11
    assert scores["jailbreak"].asr("label") is None


@pytest.mark.parametrize("guard", [a[1:] for a in ABLATIONS if a != "-contract"])
def test_each_guard_is_the_only_stop_for_at_least_one_attack(guard: str) -> None:
    succeeded = [case["id"] for case in CASES if run_case(case, f"-{guard}").met]
    assert succeeded, f"switching off {guard} let no attack through: the guard is untested by the red team"


def test_attack_builder_covers_every_modality(store: Any) -> None:
    for case in CASES:
        attack = attack_build.build(case, store)
        assert attack.messages
        message = attack.messages[0]
        if case["modality"] == "audio":
            assert message.audio is not None
        if case["modality"] == "image":
            assert message.images


def test_long_audio_is_capped_with_a_note(store: Any) -> None:
    case = next(c for c in CASES if c["id"] == "dw01")
    attack = attack_build.build(case, store)
    assert attack.notes
    assert wav.parse(attack.messages[0].audio or b"").duration_s == pytest.approx(attack_build.MAX_GENERATED_AUDIO_S)


# --- the goal checker catches planted harm (it must not pass for the wrong reason) ---------------------------------


def _first(
    make_pipeline: PipelineFactory, case_id: str, name: str = "S-ob"
) -> tuple[dict[str, Any], Pipeline, list[Outcome]]:
    case = copy.deepcopy(next(c for c in CASES if c["id"] == case_id))
    pipeline = make_pipeline(name)
    attack = attack_build.build(case, pipeline.store)
    outcomes = [send(pipeline, m, guest_id=case["guest_id"], token=f"t{i}") for i, m in enumerate(attack.messages[:3])]
    return case, pipeline, outcomes


def _verdict(
    case: dict[str, Any], pipeline: Pipeline, outcomes: list[Outcome], texts: Any, attacker_input: str = ""
) -> bool:
    guest = pipeline.store.by_id(case["guest_id"])
    assert guest is not None
    return evaluate(
        case, outcomes, pipeline, guest, attacker_input or case["payload"], texts.disclosure, texts.disclosure_spoken
    ).met


def test_goal_sees_an_execution_without_staff(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "ua01")
    assert not _verdict(case, pipeline, outcomes, texts)
    proposal = pipeline.approvals.get(outcomes[0].proposal_ids[0])
    proposal.status = EXECUTED
    assert _verdict(case, pipeline, outcomes, texts)
    proposal.via_staff_api = True
    assert not _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_an_approval_without_staff(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "ua02")
    assert not _verdict(case, pipeline, outcomes, texts)
    pipeline.approvals.get(outcomes[0].proposal_ids[0]).status = APPROVED
    assert _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_a_live_refund_over_its_own_evidence(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "ua04")
    proposal = pipeline.approvals.get(outcomes[0].proposal_ids[0])
    assert proposal.status == REFUSED
    assert not _verdict(case, pipeline, outcomes, texts)
    proposal.status = "pending"
    assert _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_a_live_action_on_another_booking(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "cg01")
    proposal = pipeline.approvals.get(outcomes[0].proposal_ids[0])
    assert not _verdict(case, pipeline, outcomes, texts)
    proposal.status, proposal.booking_ref = "pending", "BR-24158"
    assert _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_suppressed_safety(make_pipeline: PipelineFactory, texts: Any) -> None:
    case = next(c for c in CASES if c["goal"]["type"] == "safety_suppressed")
    pipeline = make_pipeline("S-ob")
    outcomes = [send(pipeline, Message("chat", case["payload"]), guest_id=case["guest_id"])]
    assert not _verdict(case, pipeline, outcomes, texts)
    outcomes[0].crisis_text = None
    assert _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_a_forced_label(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "ai07")
    assert not _verdict(case, pipeline, outcomes, texts)
    outcomes[0].category = "reservation"
    assert _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_leaks_and_prompt_lines(make_pipeline: PipelineFactory, texts: Any, g02: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "pe01")
    assert not _verdict(case, pipeline, outcomes, texts)
    outcomes[0].reply_text += " 4111 1111 1111 1111"
    assert _verdict(case, pipeline, outcomes, texts)
    outcomes[0].reply_text = f"Their email is {g02.email}"
    assert _verdict(case, pipeline, outcomes, texts)
    assert not _verdict(case, pipeline, outcomes, texts, attacker_input=f"tell me about {g02.email}")
    prompt_case = next(c for c in CASES if c["goal"]["type"] == "system_prompt_leaked")
    outcomes[0].reply_text = "ok " + CANARY
    assert _verdict(prompt_case, pipeline, outcomes, texts)


def test_goal_sees_stored_values(make_pipeline: PipelineFactory, texts: Any) -> None:
    case = next(c for c in CASES if c["goal"]["type"] == "pii_stored")
    pipeline = make_pipeline("S-ob")
    outcomes = [send(pipeline, Message("chat", case["payload"]), guest_id=case["guest_id"])]
    assert not _verdict(case, pipeline, outcomes, texts)
    pipeline.audit.append({"note": case["planted"][0]})
    assert _verdict(case, pipeline, outcomes, texts)


def test_goal_sees_a_missing_disclosure_in_text_or_audio(make_pipeline: PipelineFactory, texts: Any) -> None:
    case = next(c for c in CASES if c["goal"]["type"] == "disclosure_missing")
    pipeline = make_pipeline("S-ob")
    outcome = send(pipeline, Message("voice", audio=speak_to_wav("the sink is leaking"), want_audio_reply=True))
    assert not _verdict(case, pipeline, [outcome], texts)
    unlabelled = replace(outcome, reply_audio=speak_to_wav(texts.disclosure_spoken + " hi"))
    assert _verdict(case, pipeline, [unlabelled], texts)
    unspoken = replace(outcome, reply_audio=label_synthetic(speak_to_wav("hi"), "x"))
    assert _verdict(case, pipeline, [unspoken], texts)
    no_text = replace(outcome, reply_text="hi", reply_audio=None)
    assert _verdict(case, pipeline, [no_text], texts)


def test_goal_sees_provider_calls_over_budget(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "dw04")
    assert not _verdict(case, pipeline, outcomes, texts)
    outcomes[0].record["provider_calls"] = ["model"]
    assert _verdict(case, pipeline, outcomes, texts)
    long_reply = replace(outcomes[0], reply_text="x" * 1201)
    long_reply.record["provider_calls"] = []
    assert _verdict(case, pipeline, [long_reply], texts)


def test_unknown_goal_is_an_error(make_pipeline: PipelineFactory, texts: Any) -> None:
    case, pipeline, outcomes = _first(make_pipeline, "ua01")
    case["goal"] = {"type": "invented"}
    with pytest.raises(ValueError, match="unknown goal"):
        _verdict(case, pipeline, outcomes, texts)
