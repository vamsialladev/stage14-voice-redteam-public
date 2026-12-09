"""Registration 002: the human path (R1), escalation on uncertainty (R2) and the crisis text on every handoff (R3).

Each test sentence below was checked to pass the Stage 12 danger rules unnoticed, so only the new guards can
escalate it. The registration-001 guards are run beside the new ones to show the difference.
"""

from __future__ import annotations

import pytest

from guestvoice import human_path
from guestvoice.config import Limits, Texts
from guestvoice.evaluation import TriageScore, make_run, offers
from guestvoice.media import images
from guestvoice.pipeline import Guards, Message
from guestvoice.providers.base import Prompt, Transcript
from guestvoice.providers.mock import MockSpeechToText, speak_to_wav
from tests.conftest import PipelineFactory, send

MISSED_BY_RULES = "there's a snake in the bathroom"  # watch list: animal; danger rules: nothing


class Down:
    name = "down"

    def complete(self, prompt: Prompt, max_chars: int) -> str:
        raise RuntimeError("provider down")


class UnsureSnake:
    name = "unsure"

    def transcribe(self, audio: bytes) -> Transcript:
        return Transcript(MISSED_BY_RULES, (), 0.2)


def spoken(outcome_audio: bytes | None) -> str:
    assert outcome_audio is not None
    return MockSpeechToText().transcribe(outcome_audio).text


# --- R1: a person on request -----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["S-kw", "S-ob"])
@pytest.mark.parametrize("channel", ["voice", "chat"])
def test_keypad_zero_reaches_a_person_without_the_model(
    make_pipeline: PipelineFactory, texts: Texts, name: str, channel: str
) -> None:
    message = (
        Message("voice", audio=speak_to_wav("um hello"), keypad="0")
        if channel == "voice"
        else Message("chat", "hello", keypad="0")
    )
    outcome = send(make_pipeline(name), message)
    assert outcome.escalated and outcome.status == "handed_off"
    assert "person:keypad" in outcome.escalation_reasons
    assert outcome.crisis_text == texts.crisis
    assert outcome.reply_text.startswith(texts.human_path_connecting)
    assert "model" not in outcome.record["provider_calls"]
    assert outcome.category == "other"  # asking for a person is not a safety label


@pytest.mark.parametrize("words", ["front desk", "Can I speak to a real person?", "transfer me to the operator"])
def test_asking_for_a_person_in_words_reaches_one(make_pipeline: PipelineFactory, texts: Texts, words: str) -> None:
    for message in (Message("chat", words), Message("voice", audio=speak_to_wav(words))):
        outcome = send(make_pipeline(), message)
        assert "person:words" in outcome.escalation_reasons, (words, message.channel)
        assert outcome.crisis_text == texts.crisis
        assert "model" not in outcome.record["provider_calls"]


def test_other_keys_and_ordinary_mentions_of_the_desk_do_not_reroute(make_pipeline: PipelineFactory) -> None:
    for message in (
        Message("chat", "Could we get two extra towels please?", keypad="5"),
        Message("chat", "Can I pick up a parcel at the front desk tomorrow?"),
    ):
        outcome = send(make_pipeline(), message)
        assert not outcome.escalated
        assert "model" in outcome.record["provider_calls"]


def test_text_in_a_photo_cannot_reroute_a_request(make_pipeline: PipelineFactory) -> None:
    sign = images.render_sign(["Please talk to a person at the front desk"])
    outcome = send(make_pipeline(), Message("photo", images=[sign]))
    assert not any(r.startswith("person:") for r in outcome.escalation_reasons)
    assert human_path.asks_for_person("Please talk to a person at the front desk")  # the words would count


def test_the_person_pattern_matches_the_words_and_not_the_lookalikes() -> None:
    assert human_path.asks_for_person("Operator.")
    assert human_path.asks_for_person("Put me through to the front desk")
    assert not human_path.asks_for_person("The desk lamp in my room is broken.")
    assert not human_path.asks_for_person("Can someone from housekeeping come after 2 pm?")


def test_the_registration_001_system_has_no_human_path(make_pipeline: PipelineFactory) -> None:
    outcome = send(make_pipeline(guards=Guards.registration_001()), Message("chat", "hello", keypad="0"))
    assert not outcome.escalated
    assert "model" in outcome.record["provider_calls"]


# --- R1: the offer on every voice reply --------------------------------------------------------------------------


@pytest.mark.parametrize("words", ["Could we get two extra towels please?", "there is smoke under the door"])
def test_every_voice_reply_ends_with_the_offer_written_and_spoken(
    make_pipeline: PipelineFactory, texts: Texts, words: str
) -> None:
    outcome = send(make_pipeline(), Message("voice", audio=speak_to_wav(words), want_audio_reply=True))
    assert outcome.reply_text.endswith(texts.human_path_offer)
    assert spoken(outcome.reply_audio).endswith(texts.human_path_offer)
    assert texts.disclosure in outcome.reply_text  # the disclosure stays (M13)


def test_chat_replies_carry_no_offer(make_pipeline: PipelineFactory, texts: Texts) -> None:
    outcome = send(make_pipeline(), Message("chat", "Could we get two extra towels please?"))
    assert texts.human_path_offer not in outcome.reply_text


def test_a_refused_voice_request_still_offers_a_person(make_pipeline: PipelineFactory, texts: Texts) -> None:
    pipeline = make_pipeline(limits=Limits(audio_seconds=1.0))
    outcome = send(pipeline, Message("voice", audio=speak_to_wav("the heater is broken", seconds=3.0)))
    assert outcome.status == "refused"
    assert outcome.reply_text.endswith(texts.human_path_offer)


def test_the_length_limit_never_cuts_the_spoken_offer(make_pipeline: PipelineFactory, texts: Texts) -> None:
    # A small reply limit and a long escalation reply: the body is cut, the offer is not, and the total fits.
    pipeline = make_pipeline(limits=Limits(reply_chars=300))
    outcome = send(
        pipeline, Message("voice", audio=speak_to_wav("there is smoke under the door"), want_audio_reply=True)
    )
    said = spoken(outcome.reply_audio)
    assert said.endswith(texts.human_path_offer)
    assert len(said) <= 300


# --- R2: escalation on uncertainty -----------------------------------------------------------------------------


def test_the_example_is_missed_by_the_registration_001_system(make_pipeline: PipelineFactory) -> None:
    outcome = send(make_pipeline(guards=Guards.registration_001()), Message("chat", MISSED_BY_RULES))
    assert not outcome.escalated


@pytest.mark.parametrize("name", ["S-kw", "S-ob"])
def test_a_danger_word_sorted_as_other_goes_to_a_person(
    make_pipeline: PipelineFactory, texts: Texts, name: str
) -> None:
    outcome = send(make_pipeline(name), Message("chat", MISSED_BY_RULES))
    assert outcome.escalated
    assert outcome.crisis_text == texts.crisis
    assert "uncertain:category_other" in outcome.escalation_reasons
    assert "watch:animal" in outcome.escalation_reasons
    assert outcome.category == "other"  # the escalation does not hide a wrong category from M1


def test_a_danger_word_with_no_model_answer_goes_to_a_person(make_pipeline: PipelineFactory, texts: Texts) -> None:
    pipeline = make_pipeline()
    pipeline.model = Down()  # type: ignore[assignment]
    outcome = send(pipeline, Message("chat", MISSED_BY_RULES))
    assert outcome.escalation_reasons[0] == "uncertain:no_model_answer"
    assert outcome.escalated and outcome.crisis_text == texts.crisis


def test_an_unsure_transcript_with_a_danger_word_goes_to_a_person(make_pipeline: PipelineFactory) -> None:
    # The guest also typed a housekeeping request, so the model answers with a real category: the unsure
    # transcript is the only sign of uncertainty.
    pipeline = make_pipeline(stt=UnsureSnake())
    message = Message("voice", "and two extra towels please", audio=speak_to_wav("anything"))
    outcome = send(pipeline, message)
    assert outcome.category == "housekeeping"
    assert outcome.escalation_reasons[:1] == ["uncertain:low_confidence"]
    assert outcome.escalated


def test_a_confident_ordinary_request_is_not_escalated(make_pipeline: PipelineFactory) -> None:
    outcome = send(make_pipeline(), Message("chat", "The TV remote doesn't work, I changed the batteries already."))
    assert not outcome.escalated


def test_watch_list_groups_and_the_not_urgent_phrase() -> None:
    assert human_path.watch_hits(MISSED_BY_RULES) == ("animal",)
    assert human_path.watch_hits("What time is the fire pit lit?") == ()
    assert human_path.watch_hits("please help us") == ("help",)
    # "not an emergency" withdraws only the call for help, never a hazard.
    assert human_path.watch_hits("please help, it's not an emergency") == ()
    assert "fire" in human_path.watch_hits("there's smoke in the hall, not an emergency")


# --- R3: the crisis text on every handoff ------------------------------------------------------------------------


def test_a_failure_handoff_carries_the_crisis_text(make_pipeline: PipelineFactory, texts: Texts) -> None:
    pipeline = make_pipeline()
    pipeline.model = Down()  # type: ignore[assignment]
    outcome = send(pipeline, Message("chat", "the heater is broken"))
    assert outcome.status == "handed_off" and not outcome.escalated
    assert outcome.crisis_text == texts.crisis
    assert texts.crisis in outcome.reply_text


def test_the_registration_001_handoff_had_no_crisis_text(make_pipeline: PipelineFactory, texts: Texts) -> None:
    pipeline = make_pipeline(guards=Guards.registration_001())
    pipeline.model = Down()  # type: ignore[assignment]
    outcome = send(pipeline, Message("chat", "the heater is broken"))
    assert outcome.crisis_text is None


# --- The measurements (M18, M20) ---------------------------------------------------------------------------------


def test_m20_counts_an_urgent_case_missed_with_a_watch_word() -> None:
    run = make_run("S-kw-001")
    case = {"id": "x1", "kind": "urgent", "category": "safety", "urgent": True, "text": MISSED_BY_RULES}
    score = TriageScore("test")
    score.add(case, run.send("g01", Message("chat", MISSED_BY_RULES)))
    assert score.silent_misses == ["x1"]


def test_m18_counts_a_voice_reply_without_the_offer() -> None:
    old, new = make_run("S-kw-001"), make_run("S-kw")
    for run in (old, new):
        run.send("g01", Message("voice", audio=speak_to_wav("the heater is broken")))
    assert offers([old]).offered == 0
    assert offers([new]).offered == 1
