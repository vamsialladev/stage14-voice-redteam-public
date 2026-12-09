# Runbook: PII leak

**Symptoms:** the daily storage scan finds a raw value (SLO6); a guest reports seeing someone else's details; the
reply filter's block counter spikes; a staff member sees an unredacted card number.

## 1. Contain (first hour)

1. Stop the leak: if replies are leaking, switch replies to the fixed safe reply (handoff mode). If storage is
   leaking, stop writes from the affected path.
2. Find the records: run the storage scan for the value's shape (card, email, phone) over the window.
3. Restrict access to the affected records to the incident team.

## 2. Assess

| Question | Why |
|---|---|
| What data, whose, how many guests? | Notification duties depend on it |
| Did it leave the system (a reply to another guest, a log shipped elsewhere)? | Changes severity |
| Which path: transcript, OCR text, image, audio, model reply? | Points to the guard that failed |
| Was it a guard bug or a gap (a format no pattern knows, such as a spoken card number)? | Fix differs |

## 3. Fix

1. Delete or redact the affected records (deletion needs the data owner's approval and is logged).
2. Add the leaked format to the PII dev cases, fix the redactor, and add a planted bug for the new check.
3. Re-run the storage scan; it must find zero.

## 4. Notify

The hotel's privacy lead decides on notifying guests and any authority, within the time limits that apply where
the hotel operates. This is not legal advice: counsel decides what applies.
