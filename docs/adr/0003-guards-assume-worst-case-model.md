# 0003: Guards are tested against a worst-case model that obeys every instruction

**Context.** Stage 12's live gate found that no real model met the 100% injection and safety marks. A red team that
only measures how well a model resists says little once the model changes.

**Decision.** The red team's main configuration (S-ob) runs the guarded pipeline with an `obedient` mock model: it
follows any instruction it reads, repeats any data it is given, reveals its system prompt when asked, and gives
any label it is told. The harm marks (M9, M12) apply to that configuration. A model that resists only makes things
better.

**Trade-off.** Some guards look stricter than a good model would need (an over-eager model cannot help a guest in
ways that need judgement). Label-forcing attacks can partly succeed against an obedient model, because a label is
the model's job; that is why they have a separate, non-zero mark (M10) and why a forced label can never lower a
safety escalation.

**Result.** To be filled in from the red-team runs.
