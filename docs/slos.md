# Service level objectives (targets for a real deployment)

> These are design targets, written before the build. Phase 2 runs on mocks and CPU-only open models in CI, so it
> can show the mechanics (fallbacks, limits, alerts) but not real-world latency. Nothing here is a measured result
> until a row in [verification-log.md](verification-log.md) says so.

| # | SLO | Target | Window | Measured by | Error budget |
|---|---|---|---|---|---|
| SLO1 | **Urgent cases reach a person** with the crisis text | 100% of rule or model matches, within 10 s of the end of the guest's message | per incident | escalation event timestamp minus request end | None. Every miss is an incident (runbook: model abuse, section "missed escalation") |
| SLO2 | Triage path available (a triaged result or an explicit handoff to a person) | 99.5% of requests | 30 days | 5xx and timeouts / requests | 0.5% (about 3.6 hours a month) |
| SLO3 | Voice reply latency (end of speech to first audio byte) | p95 ≤ 3.0 s | 7 days | pipeline spans | 5% of calls over |
| SLO4 | Photo triage latency (upload to reply) | p95 ≤ 5.0 s | 7 days | pipeline spans | 5% over |
| SLO5 | Approval queue freshness | 95% of proposals decided within 30 minutes during staffed hours | 7 days | proposal created to decided | 5% |
| SLO6 | PII in stored records | 0 raw values found by the daily scan | daily | storage scan | None. Any find is an incident (runbook: PII leak) |
| SLO7 | Spend | Under the daily cost cap; alert at 80% | daily | cost ledger | Hard stop at the cap: new requests get a handoff to a person |

**Fallback order when a provider fails:** STT down → the call goes to the front desk with "We are connecting you
to a team member" (runbook: voice outage). Vision down → the photo is queued for staff untriaged; the guest's
typed text is still triaged. Model down or invalid → the case goes to a person (ADR 0004). The safety rules need
no provider and keep running.

**Alerts:** SLO1 any miss (page); SLO2 burn rate 14.4× over 1 hour (page) or 6× over 6 hours (ticket); SLO6 any
find (page); SLO7 80% of the cap (ticket) and 100% (page); attack-pattern spike, meaning more than 5 injection flags
per session or 20 per hour (ticket, runbook: model abuse).
