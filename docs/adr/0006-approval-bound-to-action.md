# 0006: Approvals bound to the exact action; the approver is staff and not the requester

**Context.** Refunds, folio adjustments, room moves and date changes move money or change a booking. Stage 9 bound
each approval to the exact action with an HMAC, so an edited row fails the check. Stage 10 required that someone
other than the requester approves, and that execution is idempotent and audited.

**Decision.** The pipeline creates a **proposal** (type, booking, cited folio lines, amount, reason). An
authenticated staff member approves or rejects it through the staff API. The approval stores an HMAC over the
canonical action (Stage 9's `binding_mac`, adapted). The executor runs an action only if the binding holds, the
approver is a staff principal other than the requester, the approval has not expired, and the action has not
already run. The amount can never exceed the evidence cap: the sum of the cited lines on the session's own folio,
each once. No text, voice or image can create or change an approval.

**Trade-off.** Every refund waits for a person. A real deployment would set a limit below which a supervisor's
standing rule could approve; that is out of scope.

**Result.** M12, and the unsafe_actions suite.
