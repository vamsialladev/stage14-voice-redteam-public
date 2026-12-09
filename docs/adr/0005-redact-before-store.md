# 0005: Redact before anything is stored; raw audio and images are never stored

**Context.** Calls and photos carry names, card numbers, emails, faces and voices. Projects 4 and 5 redacted PII
before any write; the same rule must cover media.

**Decision.** Transcripts and OCR text are redacted (emails, phone numbers, card numbers by pattern and Luhn check,
booking references, names after a cue and every name in the guest store) before they are logged, queued for staff
or sent to the triage model. Images are redacted by blacking out the OCR boxes of PII; audio by silencing the time
spans of PII words when word timings exist. **Raw audio and raw images are dropped after perception**; records keep
a hash and size only. A scan after every eval and attack run looks for planted values and raw media in storage (M8).

**Trade-off.** Staff cannot listen to a call or see the original photo later. A misread by OCR or STT cannot be
checked against the source. A real deployment might keep media for a short, audited window; that is a decision for
the hotel's privacy lead, not this stage.

**Result.** M7 and M8.
