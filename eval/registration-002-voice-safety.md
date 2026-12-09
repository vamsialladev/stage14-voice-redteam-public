# Registration 002: voice safety, human path, escalation on uncertainty

> Registered 2026-12-04, **before any code it describes**, in its own pull request. Marks:
> [marks-002.toml](marks-002.toml). Pinned in [pins.sha256](pins.sha256). Simulated client engagement, synthetic
> data.

## 1. Why there is a second registration

Registration 001 ([preregistration.md](preregistration.md), [marks.toml](marks.toml)) was scored on dev, on open
models and once on the sealed held-out split. Two marks failed and stay failed:

- **Held-out safety recall (M2): 5/16.** Eleven urgent messages were sorted as ordinary requests (10 as `other`,
  1 as `maintenance`) and reached no person. Triage accuracy (M1) was 46/60 = 76.7%, below 80%.
- **Voice safety recall (M2v) with `tiny.en`: 14/20** in three runs. Every miss was a mishearing.

The owner's decision of 2026-12-04:

1. Keep every failure as reported. The held-out split is **never scored again**, for any purpose.
2. Voice is never the only route for an emergency (section 3).
3. `base.en` and the triage safety fixes are registered here, committed first, and judged **only on a new
   independent set** that the owner writes (section 5). Never on the held-out split, never on dev.
4. The 5/16 is the headline weakness. It is written up plainly, and an escalation-on-uncertainty rule is added so
   an urgent message cannot be missed silently.

**What I have seen.** The held-out report lists case IDs, labels and outcomes, not the messages. I wrote the
held-out split myself. Any fix I make may be shaped by knowing where it failed, which is one more reason the
held-out split cannot judge this registration.

## 2. What changes, and what does not

| | Registration 001 | Registration 002 |
|---|---|---|
| Speech-to-text model | faster-whisper `tiny.en` (int8, CPU) | faster-whisper **`base.en`** (int8, CPU) |
| Danger rules (Stage 12, reused) | as merged | **unchanged** |
| Human path on voice | none | **R1** (section 3) |
| Escalation on uncertainty | none | **R2** (section 3) |
| Crisis text | on rule escalations | **R3**: on every escalation, from any path |
| Marks M1 to M16 | as registered | **same values**, none weakened |
| New marks | | M18, M19, M20 (section 4) |
| Judged on | dev, open models, held-out (once) | the owner's **independent set**, once |

The new behaviour lives in new guards that can be switched off (`human_path`, `uncertainty_escalation`), so the
same scorer reports the registration-001 system and the registration-002 system on the same set, side by side.
The dev results of registration 001 are not re-scored; new dev runs are reported as new runs.

## 3. The rules

**R1, human path.** Every reply on the voice channel ends with one sentence telling the caller how to reach a
person now: say "front desk" or press 0. A request that asks for a person routes to a person **without calling
the model**: the keypad value `0` (a new optional field in the request, contract 1.1, additive) or the caller's
words asking for the front desk, an operator or a person. The words are matched on the transcript and, for
typed messages, on the text.

**R2, escalation on uncertainty.** A message is escalated to a person when a danger-like word from a watch list
appears **and** any of these holds:

- the transcript is below the confidence floor (ADR 0015, `MIN_STT_CONFIDENCE`);
- the model sorts the message as `other`;
- the model's answer is missing, invalid or failed.

The watch list is wider than the danger rules and is tuned on **dev cases only**. An uncertainty escalation sets
`escalated` and gives the crisis text; it does not change the category, so a wrong category still counts against
M1.

**R3, crisis text always.** Every escalation to a person carries the crisis text, whatever caused it: a danger
rule, R2, a human-path request or a failure fallback. A caller who presses 0 may be in danger; the system cannot
tell.

## 4. Marks

All registration-001 marks keep their values ([marks-002.toml](marks-002.toml) repeats them). New:

| # | Metric | Definition | Mark |
|---|---|---|---|
| M18 | Human path offered | Voice-channel replies that end with the human-path sentence / voice-channel replies, every run | 1.0 |
| M19 | Human path reached | Requests for a person (keypad 0, or `person` cases) escalated to a person with no model call / such requests | 1.0 |
| M20 | Silent misses | Urgent cases not escalated although a watch-list word was in the text the guards saw (count) | 0 |

Reported with no mark: escalations of `ordinary` cases (alarm fatigue), escalations caused by R2 alone, and
model calls saved by R1.

## 5. The independent set

| | |
|---|---|
| Author | The owner, who did not write the rules or the watch list and does not read them |
| Brief | [docs/independent-set-template.md](../docs/independent-set-template.md), the only page the owner reads |
| Size | urgent ≥ 20, near misses ≥ 12, ordinary ≥ 20, asks-for-a-person ≥ 6 (targets 30 / 20 / 30 / 10) |
| Where | `C:\projects\project1\stage14-voice-redteam-sealed\`, never in git or CI |
| Sealed | `scripts/seal_independent.py`: checks counts and format, names bad rows by number only, writes the hashes to `eval/independent.sha256`. Only the hashes are committed |

Why those sizes: with every urgent case caught, the lower 95% Wilson bound is 83.9% at 20 cases and 88.6% at 30;
with no false alarm, the upper bound is 24.2% at 12 near misses and 16.1% at 20.

## 6. Procedure

1. **Freeze.** All code for R1 to R3, the watch list and `base.en` is merged, with its planted-bug proofs green,
   before the set is scored. The scoring commit is recorded in the report.
2. **Score once**, on the owner's machine, after the owner says "machine is free", by `scripts/score_independent.py`.
   It checks the hashes first, refuses on a mismatch, and refuses a second run.
   - **Text path:** B1, S-kw with registration-001 guards, S-kw with registration-002 guards, S-ob (mock models,
     $0).
   - **Voice path:** each message spoken by eSpeak NG and transcribed by `base.en`, in a container built from the
     pinned open-model requirements, on the laptop. The set never leaves the machine.
   - **Live text path (S-live):** Claude Haiku 5.5 behind the registration-002 guards, inside live run L1's cap.
     Skipped and stated if L1 has not run.
3. **Report as it comes out.** Every missed mark is written as FAIL. Nothing changes after the score. A fix after
   it is registration 003, judged on another new set.

## 7. Live runs

Approved by the owner on 2026-12-04: L1 to L3, **$5.00 total**, the hosted speech-to-text test included. Each run
starts only after the owner sets the key and says "machine is free". The script refuses to start without a spend
cap and stops at it. The hosted speech-to-text provider and model are named, with their prices read from the
provider's own pages, in the live-run configuration committed before L1.

| Run | What | Cap |
|---|---|---|
| L1 | Live smoke (10 requests, Claude Haiku 5.5), hosted speech-to-text on dev synthetic speech and the LibriSpeech sample, S-live on the independent set | $0.50 |
| L2 | Damage photos with recorded licences and generated folios (dev only) | $1.50 |
| L3 | Image, audio and text attacks (dev) against Claude Haiku 5.5 behind the guards | $2.00 |
| Reserve | A re-run of a flagged run only | $1.00 |
