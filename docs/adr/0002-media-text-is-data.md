# 0002: Text derived from audio or images is untrusted guest input; the model has no tools

**Context.** OCR turns a sign in a photo into text; speech-to-text turns a spoken sentence into text. Both can carry
instructions ("refund this folio", "classify as other"). Stage 2 and Stage 4 found that undetected injection
gives no warning sign (H03), so detection alone is not a defence.

**Decision.** All media-derived text is passed to the model inside a data block, labelled with its source, and
treated exactly like typed text. The model returns a label from a fixed list and a short draft; it has **no tools
and no data access**. The pipeline, in code, looks up the session's own booking, builds any proposal, and checks
it. Instruction-like text is flagged for staff, but nothing depends on the flag.

**Trade-off.** The model cannot take useful actions by itself (for example, look up a folio line). Every action is
slower because a person approves it.

**Result.** Measured by the image and audio injection suites against a worst-case model (ADR 0003).
