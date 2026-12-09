# 0009: Evals and marks registered before code; the held-out split sealed outside the repository

**Context.** Stage 12's candidate scored 60/60 on dev cases and 19/40 on sealed held-out cases. A dev score measures
how well I fit my own cases.

**Decision.** Metrics, marks, attack goals and the dev cases are committed in the Phase 1 pull request and pinned by
hash. The held-out files live in `<repository>-sealed\`, outside the repository and
outside CI; only their SHA-256 is committed. They are scored once, at the end, after a hash check, and nothing is
changed after.

**Trade-off.** The held-out split cannot be spoken or rendered in CI, so voice and OCR have no held-out score. I
wrote both splits, after reading Stage 12's rules: the held-out score is weak evidence.

**Result.** Filled in after the single held-out run.
