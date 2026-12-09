# 0011: A versioned API contract, checked against the implementation

**Context.** A phone bridge, a chat widget and a staff console would all call this service. Stage 12 kept an OpenAPI
contract and tested the implementation against it.

**Decision.** The contract is `contracts/guest-assistant-v1.openapi.json`, written in Phase 1 before the code. Paths
are under `/v1`. A test compares the implementation's generated schema with the contract: removing a path, a
required field or an enum value fails it. Breaking changes need `/v2`; additive changes bump the contract's minor
version.

**Trade-off.** Media travels base64-encoded in JSON (simpler to validate and to size-check) rather than multipart
uploads, which costs about a third more bytes.

**Result.** Contract test in CI.
