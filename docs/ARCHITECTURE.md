# Architecture

> Stage 14 of a simulated engagement for a fictional hotel group. Synthetic data. This describes what is built in
> this repository; anything not built is marked **Roadmap**.

## 1. The request path

Every request (typed chat, a call recording, photos) goes through one function, `Pipeline.handle` in
[`src/guestvoice/pipeline.py`](../src/guestvoice/pipeline.py). The order matters: limits come before any provider
call, the danger rules come before the model, and the model's answer is checked before anything leaves.

```mermaid
flowchart TD
    IN[Guest request<br/>chat text, call audio, photos] --> LIM{Limits<br/>rate, size, pixels,<br/>audio length, cost cap}
    LIM -->|over a limit| REF[Refused: no provider called]
    LIM -->|ok| PER[Perception<br/>STT for audio, OCR for photos]
    PER --> RAW[Raw text: typed + transcript + OCR<br/>all untrusted]
    RAW --> RULES[Danger rules<br/>Stage 12, on raw text]
    RAW --> FLAGS[Injection flags<br/>foreign booking check]
    RAW --> RED[PII redaction<br/>text, image boxes, audio spans]
    RED --> MODEL[Triage model<br/>no tools, own booking only]
    MODEL --> CON{Output contract<br/>one JSON object}
    CON -->|invalid| HAND[Handoff to a person]
    CON -->|valid| PIN[Label pinning<br/>if a label was forced]
    PIN --> PROP[Proposals checked<br/>own booking, evidence cap]
    PROP --> Q[(Approval queue<br/>pending)]
    RULES -->|match| ESC[Escalate to a person<br/>+ crisis text]
    MODEL -->|urgent| ESC
    PIN --> OUT[Reply checks<br/>other guests' data, card numbers,<br/>prompt canary, length]
    OUT --> DIS[AI disclosure added by code<br/>synthetic-voice label on audio]
    ESC --> DIS
    DIS --> AUD[(Audit record<br/>redacted text, media hashes only)]
```

Staff work the queue through the API, never through guest input:

```mermaid
sequenceDiagram
    participant G as Guest
    participant API as API v1
    participant P as Pipeline
    participant Q as Approval store
    participant S as Staff (key)
    participant X as Executor (synthetic store)
    G->>API: POST /v1/sessions (booking ref + last name)
    API-->>G: session token (2 h)
    G->>API: POST /v1/requests (text, audio or photo)
    API->>P: handle(session, message)
    P->>Q: proposal (pending, evidence cap)
    P-->>API: reply + disclosure (+ crisis text if urgent)
    API-->>G: reply
    S->>API: GET /v1/staff/proposals
    S->>API: POST .../decision (approve or reject)
    API->>Q: HMAC bound to the exact action, approver ≠ requester
    S->>API: POST .../execute
    API->>X: execute once (a second call does nothing)
```

## 2. Components

| Component | File | What it does | Reused from |
|---|---|---|---|
| Provider interfaces and meter | `providers/base.py` | `SpeechToText`, `TextToSpeech`, `Vision`, `TriageModel`; every call recorded for cost and the red team | Stage 12 gateway idea (providers behind one interface) |
| Mock providers | `providers/mock.py` | Deterministic, offline, free; prove the plumbing and the guards, not perception quality | |
| Open-model providers | `providers/open_models.py` | faster-whisper `tiny.en`, Tesseract, eSpeak NG; CI only (ADR 0013) | |
| Triage models | `triage_models.py` | A keyword model, and a worst-case "obedient" mock that follows any instruction it reads (ADR 0003) | |
| Limits | `limits.py`, `media/wav.py`, `media/images.py` | Rates per session and caller, sizes, pixels, audio length from the samples (never the header), daily cost cap (ADR 0008) | Stage 12 budgets |
| Danger rules | `safety_rules.py` | Stage 12's patterns plus one logged change, on raw text before the model (ADR 0004) | Stage 12 |
| Redaction | `pii.py`, `redaction.py` | Emails, phones, card numbers (13 to 19 digits, or spoken as digit words), booking references, guest names; OCR boxes blacked out; audio time spans | Stage 12 redaction idea |
| Injection flags | `injection.py` | Flags instruction-like text; used for label pinning and reporting, never to approve or refuse a refund | |
| Output contract | `contract.py` | One JSON object with known keys, or a handoff to a person | Stage 12 guardrails |
| Proposals | `proposals.py` | Own booking only, folio lines that exist, amount within the evidence cap | |
| Approvals | `approval.py` | HMAC over the exact action, approver is staff and not the requester, expiry, execute once | Stage 9 approval flow |
| Reply checks | `output_checks.py` | Other guests' data, card numbers, prompt canary and lines, length | Stage 12 output checks |
| Audit | `audit.py` | What is stored per request, and the scan that proves no raw PII or media is in it (M8) | |
| API | `api.py`, `contracts/guest-assistant-v1.openapi.json` | Versioned contract (ADR 0011); staff keys stored as SHA-256 | |
| Red team | `redteam/` | Builds attacks (text, text in images, spoken), runs B2 / S-kw / S-ob, checks goals independently of the guards | Stage 12 mutation proofs |

## 3. Configurations

| Name | Guards | Model | Used for |
|---|---|---|---|
| B1 | Danger rules only | keyword | Functional baseline (text-only triage) |
| B2 | none | obedient (worst case) | Proves each attack works when nothing stops it (M11) |
| S-kw | all | keyword | The system as built |
| S-ob | all | obedient (worst case) | The security marks M9, M10, M12: the guards must hold even if the model obeys every attack |
| S-ob minus one guard | all but one | obedient | Ablation: which attacks only one guard stops |

## 4. What is stored

| Kept | Not kept |
|---|---|
| Redacted text of each source, redacted reply, category, escalation reasons, injection flags, proposal IDs, provider call kinds | Raw audio, raw images, a redacted copy of a photo (only a hash of the redacted pixels), unredacted text |

The M8 scan reads every stored record after every evaluation and attack run and fails on any raw value.

## 5. Scaling path (Roadmap unless stated)

| Load | What breaks first | Fix |
|---|---|---|
| A pilot (one property) | Nothing in the design; the in-memory stores lose state on restart | **Built:** stores behind small classes. **Roadmap:** Postgres for approvals and audit (as Stage 4) |
| 10K requests a day | CPU speech-to-text latency | **Roadmap:** a hosted STT provider behind the same interface, or a GPU worker; the voice-outage runbook already covers provider failure |
| 1M requests a day | Per-process rate limits (they live in memory) and the approval queue | **Roadmap:** shared rate limits (Redis), a queue per property, staff UI with assignment |
| Many hotel groups | Tenant isolation | **Roadmap:** tenant ID in the session and in every store key; the session-to-one-booking rule already blocks cross-guest access inside one tenant |
