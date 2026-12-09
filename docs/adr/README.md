# Architecture decision records

Format: context, decision, trade-off, result (the result is filled in when it is measured). Status is Accepted for
the plan; a record changes only by a new record that supersedes it.

| # | Decision | Status |
|---|---|---|
| [0001](0001-providers-behind-interfaces.md) | Speech, vision, model and TTS providers behind interfaces; mocks first, open models in CI, paid only on approval | Accepted |
| [0002](0002-media-text-is-data.md) | Text derived from audio or images is untrusted guest input; the model has no tools | Accepted |
| [0003](0003-guards-assume-worst-case-model.md) | Guards are tested against a worst-case model that obeys every instruction | Accepted |
| [0004](0004-safety-path-before-the-model.md) | The safety path runs before and regardless of the model; every failure goes to a person | Accepted |
| [0005](0005-redact-before-store.md) | Redact before anything is stored; raw audio and images are never stored | Accepted |
| [0006](0006-approval-bound-to-action.md) | Approvals bound to the exact action (Stage 9 pattern); approver is staff and not the requester | Accepted |
| [0007](0007-session-scoped-to-one-booking.md) | A session is scoped to one booking; proposals and replies are checked against it | Accepted |
| [0008](0008-limits-before-provider-calls.md) | Denial-of-wallet limits are checked before any provider call, from the content, not its headers | Accepted |
| [0009](0009-preregistered-evals-sealed-split.md) | Evals and marks registered before code; held-out split sealed outside the repository | Accepted |
| [0010](0010-ci-only-heavy-runs.md) | Heavy runs in GitHub Actions; planted-bug proofs; gitleaks; a minutes budget | Accepted |
| [0011](0011-versioned-api-contract.md) | A versioned API contract (`/v1`), checked against the implementation | Accepted |
| [0012](0012-ai-disclosure-and-synthetic-voice.md) | AI disclosure on every reply and a synthetic-voice label, added by code | Accepted |
| [0013](0013-open-models-for-ci.md) | faster-whisper `tiny.en`, Tesseract and eSpeak NG as the $0 open models | Accepted |
| [0014](0014-label-pinning.md) | A routing label written into the input does not choose the queue (added after the first dev red-team run) | Accepted |
| [0015](0015-danger-rules-read-unsure-transcripts.md) | The danger rules read a transcript even when it is too unsure to triage (added after the first open-model run) | Accepted |
| [0016](0016-human-path-and-escalation-on-uncertainty.md) | Voice is never the only route to a person: the human path, escalation on uncertainty, crisis text on every handoff (registration 002) | Accepted |
| [0017](0017-live-runs-behind-a-spend-ledger.md) | Live runs L1 to L3 behind a spend ledger and committed prices, built and proven with fakes first | Accepted |
| [0018](0018-independent-scorer-and-anthropic-only-live-runs.md) | The independent-set scorer proven on a fixture; live runs with Anthropic only; no network in any test | Accepted |
| [0019](0019-local-results-explorer.md) | A local results explorer: every figure traced to a committed source, a Source button beside each, not deployed | Accepted |
