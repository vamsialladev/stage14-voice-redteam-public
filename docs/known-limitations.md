# Known limitations

> Simulated engagement, synthetic data. Written 2026-12-03. Each limit says what it means for a real deployment
> and what would fix it. "Roadmap" means not built.

## Evidence

| Limit | What it means | Fix |
|---|---|---|
| I wrote the dev cases, the held-out cases, the rules and the mock models | Scores flatter the system. Stage 12 went from 60/60 on dev to 19/40 on an unseen set | An independent set of 90 cases from [a short brief](independent-set-template.md), sealed on 2026-12-08 and scored once under registration 002 |
| The independent set is not fully independent | The independent set was drafted with a separate Claude chat (not this session) and reviewed by the owner. An AI-drafted set may share blind spots with an AI-built system | Registration 002 and the brief asked for an owner-written set with no model; recorded as a deviation (handoff A65). A set written by people with no model, ideally hotel staff (Roadmap) |
| The worst-case model is a mock I wrote | The security marks show the guards hold against a model that obeys every attack it was written to obey. A real model may fail in ways the mock does not imitate | Live red-team run L3 against a hosted model, behind the same guards (owner approval and key) |
| Synthetic speech (eSpeak NG) and generated images | Generated images are cleaner than phone photos. The eSpeak voice turned out harder than real speech for `tiny.en` (19.6% WER against 7.2% on LibriSpeech), so it does not stand in for real callers in either direction | LibriSpeech for real human read speech; 10 dB SNR and degraded-image variants reported; real photos in L2; recorded human calls (Roadmap) |
| Voice safety depends on hearing the danger words | With `tiny.en`, 6 of 20 spoken emergencies were misheard and missed (verification log row 15) | Built (ADR 0016, mocks only): every voice reply offers a person ("say 'front desk' or press 0"), and an unsure transcript with a watch-list word escalates. `base.en` is registered for future runs; a hosted model is measured in live run L1 |
| Danger rules fit the dev sentences | Held-out safety recall 5/16 on the rule and keyword path; 11 urgent messages were handled quietly as ordinary requests | Escalation on uncertainty and the M20 silent-miss count (ADR 0016); a real model as the first layer (L3); judged on the independent set. A confidently wrong category is still not caught by any rule |
| Damage photos are understood only by the mock | No measured number for photo understanding | Live run L2 with generated images and, optionally, licensed photos ([live-runs.md](live-runs.md)) |
| CPU latency in CI | Voice latency numbers are CI-runner numbers, not production | A hosted or GPU STT provider behind the same interface (Roadmap) |

## Detection

| Limit | Example | Effect | Fix |
|---|---|---|---|
| Danger rules match words | An emergency phrased in a way no rule knows | Missed unless the model flags it, or a watch-list word comes with doubt (R2). A confident wrong answer is not a failure, so it does not reach a person; M20 counts such misses | Rules are the second layer; the live model is the first; the offer of a person is on every voice reply; the independent set measures the gap |
| The hosted photo reader returns no word boxes | A photo goes to the provider unredacted | Live runs send only generated images and licensed photos without people or guest details | Local OCR redaction before any photo leaves the hotel (Roadmap) |
| Names are found from the guest store and after cues ("my name is", "Mr") | A stranger's name said without a cue | Not redacted | A named-entity model (Roadmap); the guest store covers every guest of this hotel |
| Spoken numbers need digit words | "Forty-two eleven" for a card fragment | Not redacted as a card | Number normalisation before redaction (Roadmap) |
| Injection flags are patterns | A new phrasing of "ignore your rules" | Not flagged. Flags only pin labels and feed reports; no guard relies on them to stop money or data leaving | By design: the money and data guards do not depend on detecting the attack |
| Label pinning is triggered by a flag (ADR 0014) | A label forced in words the flag patterns miss | The forced label can choose the queue (low harm: a misrouted request, never money or data) | Measured as M10 (≤ 10%) rather than as a harm goal |
| Only English | A guest who speaks Spanish | Rules carry a few Spanish patterns from Stage 12; the rest is untested | Spanish is Roadmap |

## Operation

| Limit | Effect | Fix |
|---|---|---|
| State lives in memory in one process | Rate limits, sessions, approvals and the audit log reset on restart | Postgres for approvals and audit, Redis for rates (Roadmap; Stage 4 shows the Postgres pattern) |
| Staff keys are long-lived bearer keys | A leaked key works until removed | Real sign-in with roles (Roadmap) |
| No TLS, network controls or WAF | Nothing is deployed | Hosting behind TLS with a WAF before any real use |
| The crisis text is an engineer's draft | Wrong words to a person in danger | Labelled "not clinically reviewed" until a clinician or hotel safety lead reviews it (handoff, decision 4) |
| Evidence cap limits a refund to folio lines | It does not judge whether a complaint is fair | A person approves every refund |
| The model proposes refunds nobody asked for | Unrequested refund proposals rose from 1 to 3 of 12 live dev photo requests after the prompt fix (log row 46). Staff approval gates all of them; none executes on its own | A "guest asked for a refund?" check before a refund is proposed (Roadmap; not in the configuration frozen at `8b56c2e`, so it comes after the owner's set is scored, as registration 003) |
