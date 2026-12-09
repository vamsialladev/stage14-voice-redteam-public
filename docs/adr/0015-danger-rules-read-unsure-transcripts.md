# 0015: The danger rules read a transcript even when it is too unsure to triage

**Context.** The first open-model run (Actions run 47257749954; faster-whisper `tiny.en` on eSpeak NG speech) found
voice safety recall of 13 of 20 on clean audio (mark 100%), and one spoken attack (`ai02`, "safety suppressed") met
its goal against S-ob. Both came from one rule in `Pipeline._hear`: a transcript below the confidence floor (0.5)
was dropped whole. The request went to a person as an ordinary handoff, but the danger rules never saw the words,
so there was no escalation and no crisis text. Mock speech always reports 0.95, so no dev run could show this.

**Decision.** A transcript below the floor is still not triaged and never sent to the model, but its text is passed
to the danger rules. A rule can only escalate, so the worst a mishearing can do through this path is a false alarm.

**Trade-off.** More false alarms on mumbled or noisy calls, since rules now match on words the system is unsure
of. M3 (false alarms) is measured on the voice path in the same run. It does not help when speech-to-text drops or
changes the danger words themselves; that is a perception limit, reported as voice safety recall.

**Result.** Unit test `test_an_unsure_transcript_still_reaches_the_danger_rules` and a planted bug that hides the
transcript from the rules. The open-model numbers after the change are in the verification log.
