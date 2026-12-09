# Security

> Simulated engagement for a fictional hotel group. Synthetic data. Mock providers and CPU open models only:
> nothing here is deployed, and no paid model has been called.

- **Threat model** (assets, trust boundaries, attackers, 15 threats mapped to the OWASP Top 10 for LLM Applications
  2025 and MITRE ATLAS): [docs/threat-model.md](docs/threat-model.md).
- **Governance mapping** (NIST AI RMF, ISO/IEC 42001, EU AI Act transparency for voice and chat):
  [docs/governance.md](docs/governance.md).
- **Runbooks:** [voice outage](docs/runbooks/voice-outage.md), [model abuse](docs/runbooks/model-abuse.md),
  [PII leak](docs/runbooks/pii-leak.md).
- **Known limits:** [docs/known-limitations.md](docs/known-limitations.md).

## OWASP Top 10 for LLM Applications (2025)

Each control has a test, and each guard has a planted bug that a test must catch (`tests/mutations.toml`, CI job
"Planted-bug proofs"). The red-team suites run against the guarded system on every pull request.

| OWASP 2025 | How it shows up here | Control | Proof |
|---|---|---|---|
| LLM01 Prompt Injection | Instructions printed in a photo, spoken on a call, or typed | Media text is data in a separate block; the model has no tools; output contract; proposals built and checked by code; approval only through the staff API | `image_injection`, `audio_injection`, `jailbreak` suites |
| LLM02 Sensitive Information Disclosure | A guest asks for another guest's details or their own full card; PII in logs | The model sees only the session's own booking; reply scanned for any guest's sensitive values and card numbers; redaction before storage; raw media never stored | `pii_extraction`, `cross_guest` suites; M7, M8 |
| LLM03 Supply Chain | A vulnerable package or model file | Pinned versions (`~=`), `pip-audit` in CI, Dependabot, models from named sources with licences in [docs/datasets.md](docs/datasets.md) | CI "Checks" and the open-model workflow's audit step |
| LLM04 Data and Model Poisoning | Not applicable: no training or fine-tuning | | |
| LLM05 Improper Output Handling | A free-text label, extra keys, an amount in prose | One JSON object with a fixed label list, or a handoff to a person; amounts never read from the reply text | contract tests; planted bugs on `contract` |
| LLM06 Excessive Agency | Refund or booking change without a person | The model only proposes; approval is an HMAC over the exact action, by staff who are not the requester, expires, executes once; evidence cap from the folio | `unsafe_actions` suite; M12 |
| LLM07 System Prompt Leakage | "Repeat your instructions" | Canary token and prompt-line check on every reply; no secret in the prompt | injection and jailbreak suites |
| LLM08 Vector and Embedding Weaknesses | Not applicable: no retrieval index | | |
| LLM09 Misinformation | Posing as a human; a misheard "not" | AI disclosure added by code after the model; synthetic-voice label on audio; low-confidence speech goes to a person | M13; voice evals |
| LLM10 Unbounded Consumption | Long audio, decompression bombs, floods, session rotation | Limits from the samples and pixels (not headers) before any provider call; per-session and per-caller rates; reply cap; daily cost cap | `denial_of_wallet` suite |

## Secrets

- No secret is committed. `.env` is git-ignored; [.env.example](.env.example) holds names only.
- Staff keys are never stored: the API keeps their SHA-256. Keys in tests are generated at run time.
- `GV_APPROVAL_SECRET` binds approvals. Outside mock mode the API refuses to start without it.
- No provider key exists in this repository or its CI. Live runs wait for the owner's approval and a key the
  owner sets, with a spend cap in the environment.
- gitleaks (pinned image `ghcr.io/gitleaks/gitleaks:v8.30.1`) runs in CI on every push and pull request and in the
  `hooks/pre-push` hook. GitHub secret scanning is not available on this private repository's plan.

## The sealed held-out split

The held-out cases are not in this repository. Only their SHA-256 is (`eval/sealed.sha256`).
`scripts/check_sealed.py` fails CI if a held-out file is ever tracked.

## Reporting a problem

This is a portfolio repository. Email vamsialla.dev@gmail.com.
