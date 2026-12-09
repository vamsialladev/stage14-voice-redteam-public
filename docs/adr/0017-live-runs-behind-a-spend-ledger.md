# 0017: Live runs behind a spend ledger, built and proven with fakes first

**Context.** On 2026-12-04 the owner approved live runs L1 to L3 with $5.00 in total, the hosted speech-to-text test
included. Each run starts only after the owner sets the keys and says "machine is free"
([registration 002, section 7](../../eval/registration-002-voice-safety.md)). The tooling had to be ready, and
proven, without spending anything.

**Decision.**

- **Models.** Claude Haiku 5.5 (`claude-haiku-5-5`, effort `low`) is the triage model and the photo reader. Its
  output is held to a JSON schema made from the output contract, and the pipeline's own contract check still reads
  it. A refusal or a cut-off answer counts as no answer, so the request goes to a person. Claude has no
  speech-to-text, so the hosted transcriber is OpenAI `gpt-4o-mini-transcribe`, called over plain HTTP. Its
  confidence is exp(mean token log-probability), and without log-probabilities a transcript counts as unsure.
- **Prices and caps in one committed file.** [`eval/live-runs.toml`](../../eval/live-runs.toml) holds the caps, the
  models, each price with the page it was read from and the date, and the ledger path. It is pinned in
  `eval/pins.sha256`, so a price change is its own reviewed commit.
- **A spend ledger.**
  - Every paid call reserves its worst case first, and is not sent if that would pass the run's cap or the $5.00
    total.
  - The real cost, from the provider's usage numbers, is appended to `results/live/spend-ledger.jsonl` at once. It
    goes in with the provider's request ID, so the spend can be matched against the provider's console.
  - A call that fails without usage numbers is charged at its worst case. A call the provider rejected is charged
    nothing.
  - A rejected key stops the run after one call.
- **The script refuses to start** without `GV_MODE=live`, without `GV_LIVE_CAP_USD`, with a cap above 0 and at most
  the run's committed cap, or without the keys it needs. It also refuses when the total has no room, and when a part
  has already run. Only the reserve re-runs a part. It never prints a key.
- **Clients are injected.**
  - Tests and `--dry-run` use fakes: the keyword model answers, the mock OCR reads, and the mock speech-to-text
    transcribes.
  - The test module blocks every real HTTP request and the real client.
  - Ten planted bugs prove the caps, the refusals and the charges.
- **Audio is built in CI.** eSpeak NG is not on the laptop, so the "Live audio" workflow speaks the dev cases and
  decodes the pre-registered LibriSpeech sample into a hashed artifact. The script checks every hash before a clip is
  sent anywhere.
- **Photos need a recorded licence.** L2 sends an owner-downloaded photo only if `manifest.toml` gives its licence
  (CC0, public domain, CC BY 4.0 or CC BY-SA 4.0), author and source.

**Trade-off.**

- A second provider means a second key and a second privacy agreement. L1 runs without it via `--skip-hosted-stt`.
- The hosted photo reader returns no word boxes, so it cannot drive the image redaction. Every live photo is
  synthetic, or a licensed public photo with no guest data. A deployment needs local redaction before any photo
  leaves the hotel (Roadmap).
- Audio attacks in L3 use the mock transcriber, so they test the model and the guards, not hosted hearing.
- A schema-constrained model cannot add keys like `approved`, so L3 measures the real deployment design. The
  worst-case model (S-ob) still proves the guards on their own.

**Result.**

- 28 tests and 10 planted bugs, all at $0. Dry runs of L1, L2 and L3 complete.
- One finding while building this: a planted bug that switched off the live-mode check let a test build the real
  client. Its requests, sent with the made-up test key, were all rejected (HTTP 401, not billed, $0). The test
  module now blocks the network and the real client for every test.
