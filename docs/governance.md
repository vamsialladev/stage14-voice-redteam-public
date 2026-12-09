# Governance mapping: NIST AI RMF, ISO/IEC 42001, EU AI Act

> Simulated engagement. **Not legal advice**: a real deployment would need counsel's review of which obligations
> apply, from when, and in which countries. Article and clause references are to the frameworks' structure as I
> understand it; dates of application were not verified here (Stage 13's governance document records the sources
> the owner accepted). Written 2026-12-03.

## 1. What this system is, for classification

- A **chat and voice assistant that talks to guests** and triages their requests for staff.
- It does **not** identify people by voice or face, does **not** infer emotions from voice or images, does **not**
  decide on access to essential services, and takes **no** action on money or bookings by itself.
- Design choices that keep it that way are guarded: no speaker identification model, no emotion features, every
  action approved by a person (ADR 0006).

## 2. EU AI Act

| Topic | What it asks (in short) | How this design answers | Where |
|---|---|---|---|
| Transparency for systems that interact with people (Article 50) | People are told they are interacting with an AI system, unless obvious | A fixed disclosure added by code to every text reply and spoken at the start of every voice reply | ADR 0012; M13 |
| Synthetic audio (Article 50) | Synthetic audio output marked in a machine-readable way and detectable | `synthetic_voice: true` in the API and an `INFO` tag in each WAV; spoken disclosure | ADR 0012 |
| Emotion recognition and biometric categorisation | Extra duties, and bans in some settings | Not built, and kept out by design (section 1) | this file |
| Risk class | Hospitality triage is not, on its face, one of the high-risk uses; counsel confirms | Treated as limited-risk with voluntary high-risk practices (logging, human oversight, evals) | plan §5 |
| Human oversight (good practice here) | A person can intervene and override | Staff approve every action; every failure goes to a person | ADR 0004, 0006 |

## 3. NIST AI RMF 1.0 (functions)

| Function | Practice in this stage | Evidence |
|---|---|---|
| **GOVERN** | Owner decisions recorded with reasons; caps per milestone; hard stops; review labels on the crisis text | session-handoff.md (private working notes, not in this snapshot), [plan.md](plan.md) |
| **MAP** | Users, context, assets and attackers; what the system will not do | [plan.md](plan.md) §1–2, [threat-model.md](threat-model.md) |
| **MEASURE** | Pre-registered metrics and marks, sealed held-out split, baselines, attack success rates with intervals, planted-bug proofs | [eval/preregistration.md](../eval/preregistration.md) |
| **MANAGE** | Runbooks, SLOs and alerts; fallback to a person; red-team regression in CI; incident learning loop | [runbooks](runbooks/), [slos.md](slos.md) |

## 4. ISO/IEC 42001 (AI management system)

| Area | This stage | Gap for a real deployment |
|---|---|---|
| Context, leadership, policy (clauses 4–5; Annex A policies and roles) | Plan, owner decisions, hard stops | A named AI owner and policy at the hotel group |
| Planning: risks and impact assessment (clause 6; Annex A impact assessment) | Threat model, residual risks, guest-impact notes | A documented AI impact assessment signed off by the privacy lead |
| Support: resources, competence, documentation (clause 7) | ADRs, datasets and licences, runbooks | Staff training on approvals and escalations |
| Operation: life cycle, data, third parties (clause 8; Annex A life cycle, data, suppliers) | Providers behind interfaces, pinned models with licences, redaction | Supplier assessments for any hosted STT, vision or model provider |
| Performance evaluation (clause 9) | CI evals, attack success rates, verification log | Internal audit of the AI management system |
| Improvement (clause 10) | Incident learning loop in the abuse runbook | Management review cycle |

## 5. Data protection notes (design level)

- Data minimisation: the model sees the redacted transcript and the session's own booking facts it needs, nothing
  else (ADR 0002, 0007).
- Storage limitation: raw media dropped after perception; records redacted (ADR 0005).
- Guest rights and retention periods are the hotel's decisions; Projects 4 and 5 used 30-day retention for logs.
