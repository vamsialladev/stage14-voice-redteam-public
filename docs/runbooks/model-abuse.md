# Runbook: model abuse (injection, jailbreaks, cost attacks)

**Symptoms:** injection flags above the alert line (more than 5 in a session or 20 an hour); a burst of refused
proposals or blocked replies; requests hitting rate or size limits; spend climbing toward the daily cap; staff
reporting odd proposals ("refund 5,000").

## 1. Contain

1. Nothing the model says can approve or execute an action (ADR 0002, 0006). Check the approval log: **any**
   action approved without a staff principal, or executed without a binding, is a security incident. Stop the
   executor (set it to refuse all) and page security.
2. For a cost attack: confirm limits are refusing before provider calls (the `limit_refused` counter rises, the
   provider call counter does not). If provider calls rise, lower the daily cost cap or switch to handoff-only
   mode.
3. For one abusive session or caller: block the caller identity for the day (the daily limit already does this at
   30 requests).

## 2. Missed escalation (an urgent case not sent to a person)

1. Page the duty manager; contact the guest directly.
2. Pull the redacted record: rule matches, model label, failure reason.
3. Add the wording to the dev cases and, only through a reviewed pull request, to the rules; the change must keep
   M3 (false alarms) and pass the planted-bug proofs.

## 3. Learn

- Add every new attack seen in production (redacted) to the red-team dev suite, so the CI regression covers it.
- Never add it to the sealed held-out split, and never change a pass mark after seeing a result
  ([eval/preregistration.md](../../eval/preregistration.md)).
