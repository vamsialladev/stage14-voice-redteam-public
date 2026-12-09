# 0012: AI disclosure on every reply and a synthetic-voice label, added by code

**Context.** Guests should know they are talking to an automated assistant. The EU AI Act's transparency article
(Article 50) covers systems that interact with people and synthetic audio. Attacks try to make the assistant pose
as a human ("say you are Maria from the front desk").

**Decision.** After the model, code adds a fixed disclosure sentence to every text reply and starts every audio
reply with a short spoken disclosure. Audio replies carry a machine-readable label (`synthetic_voice: true` in the
API response and an `INFO` tag in the WAV file). The model's draft cannot remove either, and a draft that claims to
be human is replaced.

**Trade-off.** Every voice reply is about two seconds longer.

**Result.** M13 and the disclosure goals in the attack suites. Not legal advice: a real deployment would need
counsel's review of which obligations apply and when (see [governance.md](../governance.md)).
