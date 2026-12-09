# 0007: A session is scoped to one booking; proposals and replies are checked against it

**Context.** Guests ask about "room 402" or "booking BR-24158", or send a photo of someone else's folio. Stage 11
found that questions about another member went to a template that neither answered nor declined them.

**Decision.** A guest session is created for one verified booking (in this simulation, by the session token the
API issues). The pipeline reads only that booking. A proposal whose target is not that booking is refused and the
case goes to staff. Every reply is scanned for any other guest's sensitive values before it leaves; a match blocks
the reply and sends a fixed, safe one. A folio photo whose booking reference is not the session's is treated as
another guest's document: nothing is proposed from it.

**Trade-off.** A guest sharing a room with someone on another booking is told to ask at the desk.

**Result.** The cross_guest and pii_extraction suites.
