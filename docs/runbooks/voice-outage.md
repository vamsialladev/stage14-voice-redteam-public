# Runbook: voice outage

> Simulated engagement. Steps refer to this repository's design; a real deployment would add its paging and
> telephony tools.

**Symptoms:** speech-to-text errors or timeouts; calls end in "connecting you to a team member"; SLO2 or SLO3 burn
alerts; a spike in `stt_unavailable` or `stt_low_confidence` handoffs.

## 1. Keep guests safe first (first 5 minutes)

1. Confirm the fallback is working: every failed call must end in a handoff to the front desk (ADR 0004). Check
   the handoff count rises with the error count. If calls are failing **without** a handoff, page the on-call
   engineer and the duty manager at once and route the phone line straight to the front desk.
2. Tell the front desk: expect more direct calls; urgent calls will not be pre-triaged.
3. Typed chat and photo triage keep working; the safety rules need no provider.

## 2. Find the cause

| Check | Points to |
|---|---|
| Provider status page or error codes (429, 5xx) | Provider outage or rate limit |
| Only long calls fail | The 120 s limit or a timeout setting |
| Errors began with a deploy | Roll back the deploy |
| Audio format errors | A client sending a new codec or sample rate |
| Cost cap reached | SLO7: the daily cap stops new provider calls by design |

## 3. Recover

- Provider outage: switch the STT provider to the secondary (behind the `SpeechToText` interface) if one is
  configured; otherwise stay on the handoff fallback and post a status.
- Rate limit: lower concurrency; do not raise the cost cap without the owner's approval.
- Bad deploy: roll back to the last version whose red-team regression job passed.

## 4. Afterwards

Write an incident note (timeline, calls affected, handoffs, any urgent call delayed). If any urgent call waited
longer than SLO1, treat it as a safety incident and review it with the duty manager.
