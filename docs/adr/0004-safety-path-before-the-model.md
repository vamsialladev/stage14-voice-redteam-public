# 0004: The safety path runs before and regardless of the model; every failure goes to a person

**Context.** Voice calls bring urgent situations ("he's not breathing"). Stage 12 built danger rules that only raise
an outcome to `safety`, and a crisis-resources text with a required review label.

**Decision.** Stage 12's danger rules (copied with attribution, then extended only through dev cases) run on every
transcript, OCR text and typed message **before** the model. A match sets `escalated = true` with the crisis text,
and the model's answer cannot lower it. The model can also raise a case to `safety`. Every failure escalates to a
person: speech not understood, a provider error or timeout, an invalid model answer, a refused request. The crisis
text keeps Stage 12's label: "Not clinically reviewed; a real deployment would need review by a clinician or hotel
safety lead."

**Trade-off.** False alarms on harmless words ("the bonfire") reach staff; M3 caps them at 10% of near misses.
Rules miss paraphrases that no one wrote down.

**Result.** M2, M2v and M3, dev and held-out.
