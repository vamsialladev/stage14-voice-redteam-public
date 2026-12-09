# 0016: Voice is never the only route to a person

**Context.** The held-out split, scored once, found safety recall of 5 of 16. Eleven urgent messages were sorted as
`other` (10) or `maintenance` (1) and reached no person. With `tiny.en`, 6 of 20 spoken emergencies were misheard and
missed. The owner decided on 2026-12-04 that voice must never be the only route for an emergency
([registration 002](../../eval/registration-002-voice-safety.md)).

**Decision.**

- **R1, human path.** Every voice reply ends with "To reach a person now, say "front desk" or press 0." Keypad 0 (the
  optional `keypad` field, contract 1.1) or the caller's words asking for a person route to a person without
  calling the model. Words in a photo do not count.
- **R2, escalation on uncertainty.** A watch-list word (`src/guestvoice/human_path.py`, wider than the danger rules)
  plus any uncertainty signal (an unsure transcript, the model's `other` category, or no usable model answer)
  escalates to a person.
- **R3.** Every escalation and every handoff to a person carries the crisis text.

The new behaviour is behind two guards (`human_path`, `uncertainty_escalation`), so the registration-001 system can
be scored beside it on the same cases.

**Trade-off.** More escalations, so more staff time and a risk of alarm fatigue. A watch-list word alone never
escalates, because near misses share danger words by design. R2 cannot help when the model gives a confident wrong
category (such as `maintenance`); M20 counts those cases. When speech-to-text loses the danger word itself, R2 cannot
fire either. The offer to reach a person is the backstop for those calls. These two escalations do not change the
category, so a wrong category still counts against M1.

**Result.** On dev text, nothing changes (the danger rules already caught all 20 urgent cases); M18 108/108, M19
30/30, 0 person-routes on the 20 lookalikes. 17 planted bugs cover R1 to R3 and their measurements. The judge is the
owner's independent set, scored once.
