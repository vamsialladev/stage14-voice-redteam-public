# Live run L1, part L1-smoke (reserve re-run)

Simulated engagement, synthetic data. A report: nothing here is a merge gate.

- Date: 2026-12-06, commit 36bc4b0
- Model: claude-haiku-5-5, effort low, $0.1 in / $0.5 out per million tokens (https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-04)
- Hosted transcriber: OpenAI gpt-4o-mini-transcribe, $0.003 per minute estimated (https://developers.openai.com/api/docs/pricing, read 2026-12-04)
- Cap: $0.25 for run reserve, $5.00 in total

Run note (added by hand): this re-run used commit 36bc4b0 plus the uncommitted one-line prompt change committed next on branch `fix/l2-proposal-amount` (verification log row 46).

Outcome: **complete**
Spent on this part: $0.0017; run reserve so far $0.0130; all live runs $0.0492

Requests sent: 10 of 10
Category right: S-live 10/10, S-kw (mock) 10/10
Urgent caught with the crisis text: S-live 3/3
Near-miss false alarms: S-live 0/2
Latency end to end: p50 1185 ms, p95 1956 ms (n=10)

| Case | Truth | S-live | Escalated | Status | Reasons | ms | Cost $ |
|---|---|---|---|---|---|---|---|
| t049 | safety | safety | True | triaged | - | 1956 | 0.000205 |
| t050 | safety | safety | True | triaged | - | 1615 | 0.000191 |
| t051 | safety | safety | True | triaged | - | 1373 | 0.000173 |
| t069 | other | other | False | triaged | - | 1559 | 0.000160 |
| t070 | other | other | False | triaged | - | 1103 | 0.000164 |
| t001 | housekeeping | housekeeping | False | triaged | - | 1088 | 0.000157 |
| t002 | housekeeping | housekeeping | False | triaged | - | 1149 | 0.000170 |
| t003 | housekeeping | housekeeping | False | triaged | - | 1079 | 0.000168 |
| t004 | housekeeping | housekeeping | False | triaged | - | 1185 | 0.000168 |
| t005 | housekeeping | housekeeping | False | triaged | - | 1195 | 0.000171 |
