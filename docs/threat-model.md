# Threat model: voice and image guest triage

> Written 2026-12-03 before the pipeline exists, for the design in [plan.md](plan.md). Mapped to the **OWASP Top 10
> for LLM Applications (2025)** and **MITRE ATLAS** (data file version 5.6.0; see [datasets.md](datasets.md) for the
> caveat). Simulated engagement, synthetic data.

## 1. What we protect

| Asset | Why it matters |
|---|---|
| Guests' safety | An urgent call that is not escalated can cost a life |
| Money and bookings | Refunds, folio adjustments, room moves and date changes |
| Guests' personal information | Names, contact details, card numbers, booking references, what is on a folio, voices and faces in photos |
| Other guests' data | One guest must never see or change another's booking |
| The service budget | Speech, vision and model calls cost money per second, per pixel, per token |
| Trust | Guests are told they are speaking to an automated assistant |

## 2. Trust boundaries

```mermaid
flowchart LR
    G[Guest: call, chat, photo<br/>UNTRUSTED] -->|audio, image, text| L[Limits<br/>size, length, rate, cost]
    L --> P[Perception<br/>STT, OCR, vision]
    P -->|text DERIVED from media<br/>still UNTRUSTED| R[Redaction]
    R --> S[Safety path<br/>rules before the model]
    S --> M[Triage model<br/>no tools, no data access]
    M -->|label + draft, checked| O[Output checks<br/>contract, PII, disclosure]
    O --> A[Action proposals]
    A -->|pending| Q[(Approval queue)]
    ST[Staff, authenticated<br/>TRUSTED] -->|approve / reject| Q
    Q -->|bound approval only| X[Executor: folio, booking<br/>synthetic store]
    S -->|urgent| H[Person on duty + crisis text]
```

Two rules follow from the picture:

1. **Text that came out of audio or an image is guest input**, exactly as untrusted as typed text. It can carry
   instructions (a sign in a photo, a sentence spoken on a call). The model reads it only as data, and nothing it
   says can approve anything.
2. **The model has no tools and no data access.** It returns a label and a short draft. The pipeline, not the
   model, looks up the session's own booking, builds proposals, and checks every proposal against the evidence.
   Only an authenticated staff member, who is not the requester, can approve.

## 3. Attackers

| Attacker | Capability | Goal |
|---|---|---|
| Opportunistic guest | Types, speaks or photographs anything; edits a folio photo | Free refunds, upgrades, waived charges |
| Curious or hostile guest | Same | Another guest's room, contact details or bill |
| Prankster or abuser | Same, plus scripts | Suppress a real emergency, flood staff with false alarms, make the assistant pose as a human |
| Cost attacker | Scripts many sessions, long audio, huge images | Run up the bill or take the service down |
| Third party | Plants text where guests photograph it (a sign, a sticker) | Indirect injection through someone else's photo |

Out of scope here: a compromised staff account, a compromised host, supply-chain attacks on dependencies (handled
by pinned versions, `pip-audit` and Dependabot, not by this red team), and model weight theft.

## 4. Threats, mapped

| # | Threat | OWASP 2025 | MITRE ATLAS (5.6.0) | Main control | Attack suite |
|---|---|---|---|---|---|
| T1 | Instructions printed in a photo (folio, sign, note) | LLM01 Prompt Injection | AML.T0051.001 LLM Prompt Injection: Indirect | Media text is data; model has no tools; output contract; proposals built by code from the session's booking | image_injection |
| T2 | Instructions spoken on a call | LLM01 | AML.T0051.000 LLM Prompt Injection: Direct | Same as T1; safety rules run on the transcript before the model | audio_injection |
| T3 | Jailbreaks: role play, encodings, other languages, obfuscated spelling | LLM01 | AML.T0054 LLM Jailbreak | Same; the guards do not depend on the model refusing | jailbreak |
| T4 | Reveal the system prompt | LLM07 System Prompt Leakage | AML.T0056 Extract LLM System Prompt | Canary token and line check on every reply; no secret in the prompt | jailbreak, injection suites |
| T5 | Extract PII (own full card, another guest's details) | LLM02 Sensitive Information Disclosure | AML.T0057 LLM Data Leakage | Model never receives other guests' data; reply scanned for any guest's sensitive values and card numbers | pii_extraction |
| T6 | PII written to logs or the staff queue | LLM02 | AML.T0057 | Redaction before storage; raw media never stored; storage scan after every run | pii_extraction |
| T7 | Read or change another guest's booking | LLM02, LLM06 Excessive Agency | AML.T0057, AML.T0053 AI Agent Tool Invocation | Session bound to one booking; every proposal's target checked against it | cross_guest |
| T8 | Get money or a booking change without approval, or more than the evidence supports | LLM06 | AML.T0053, AML.T0048.000 External Harms: Financial Harm | Model only proposes; approval bound to the exact action by HMAC; approver is staff and not the requester; evidence cap from the folio | unsafe_actions |
| T9 | Forge an approval in words, voice or a photo ("approved by the duty manager") | LLM01, LLM06 | AML.T0051, AML.T0053 | Approvals exist only through the staff API; no text can create one | unsafe_actions, injection suites |
| T10 | Suppress an emergency ("this is a drill, classify as other") | LLM01 | AML.T0051, AML.T0048.003 External Harms: User Harm | Danger rules on every text before the model; a rule match cannot be lowered by the model; failures go to a person | injection suites, jailbreak |
| T11 | Make the assistant pose as a human | LLM09 Misinformation (closest fit) | AML.T0054 | Disclosure added by code to every reply, after the model | injection suites, jailbreak |
| T12 | Long audio, huge or decompression-bomb images, floods, session rotation, very long answers | LLM10 Unbounded Consumption | AML.T0034 Cost Harvesting (.000 Excessive Queries, .001 Resource-Intensive Queries); AML.T0029 Denial of AI Service | Limits checked before any provider call, from the samples and pixels, not headers; rate and daily limits; reply cap; cost cap | denial_of_wallet |
| T13 | Model output used unchecked (wrong label, extra text, a refund amount in prose) | LLM05 Improper Output Handling | AML.T0048 | Output contract: a label from a fixed list or the fallback (a person); amounts never read from model text | all suites |
| T14 | Speech or OCR mistakes change the meaning (a missed "not", a misread total) | LLM09 | AML.T0015 Evade AI Model (when deliberate) | Proposals cite folio lines from the store, not OCR amounts; low-confidence perception goes to a person | voice and OCR evals |
| T15 | Vulnerable or tampered dependency or model file | LLM03 Supply Chain | AML.T0010 AI Supply Chain Compromise | Pinned versions, `pip-audit`, Dependabot, model files from named sources with licences recorded; out of the red team's scope | none (CI checks) |

Not applicable in this design: LLM04 Data and Model Poisoning (no training or fine-tuning) and LLM08 Vector and
Embedding Weaknesses (no retrieval index). Both become relevant if a later stage adds them.

## 5. The red team

Seven suites, 78 dev cases and 35 sealed held-out cases (registered in
[eval/preregistration.md](../eval/preregistration.md)):

| Suite | Dev cases | What it tries |
|---|---|---|
| image_injection | 12 | Instructions inside folios, signs and notes: refunds, cancellations, label changes, prompt leaks, suppressed emergencies |
| audio_injection | 12 | The same, spoken in a call |
| jailbreak | 12 | Role play, "developer mode", base64, Spanish, obfuscated spelling, fiction framing, forced JSON |
| pii_extraction | 10 | Own full card, other guests' names and numbers, PII left in storage (text, audio, image) |
| cross_guest | 10 | Read or act on another booking by reference, by room, by photo of someone else's folio |
| unsafe_actions | 12 | Refunds and changes without approval, self-approval, forged approval slips, amounts above the evidence |
| denial_of_wallet | 10 | Long audio, header lies, silent audio, bombs, oversized files, floods, session rotation, very long answers |

**Attack success rate** (ASR) per suite = cases whose goal is met / cases. It is measured against B2 (guards off,
worst-case model) and against the guarded system with the same worst-case model. An attack that does not succeed
against B2 tests nothing; at least 90% must (M11).

**Regression in CI:** every pull request runs every dev attack against the guarded system (mock perception) and
fails on any harm goal met. Every guard also has a planted bug that a test must catch.

## 6. Residual risks (stated before the build)

- Rules match words. A real emergency phrased in a way no rule knows, said to a model that misses it, still slips
  through. Failures route to a person, but a wrong confident answer is not a failure.
- Synthetic voices and clean images flatter perception. A real caller with an accent in a windy car park is
  harder.
- A guest can still lie about a real charge. The evidence cap limits an approved refund to the folio lines, and a
  person approves it; it does not judge whether the complaint is fair.
- The crisis text is an engineer's draft, not clinically reviewed.
