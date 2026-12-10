# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/). Simulated engagement, synthetic data.

## [Unreleased]

### Changed (dependencies)

- fastapi 0.165.2 and opentelemetry-api 1.46.1 (cap lifted), as merged in the public snapshot.
- Dependabot ignores PyAV 19 only: faster-whisper 1.2.1 passes an option PyAV 19 no longer accepts. Roadmap: lift
  the ignore when faster-whisper supports it.

### Added (hosted explorer)

- The results explorer is live on Streamlit Community Cloud from the public snapshot:
  https://stage14-voice-explorer.streamlit.app/ (stored results only, no secrets). `explorer/requirements.txt` for
  the host, `.streamlit/config.toml` (no usage statistics), "Try it live" in the README, and the link check reads
  Community Cloud's status API.

### Added (stage finished)

- The results explorer shows the scored independent set (new tab, 23 figures, each with its Source button), the
  final spend ($0.0885 of $5) and the AI-drafted-set caveat. The "pending" label is gone.
- The final AI-narrated video's storyboard (`docs/video/storyboard_stage14_results.py`), built with the video kit's
  true-peak audio check; published on the case study.
- `scripts/export_public.py` and its test: the public snapshot, with case-ID lists replaced by counts, the working
  notes left out and a scan that stops the export on any secret, local path or case ID.

### Added (independent set)

- The independent set's results, scored once on 2026-12-09 from `3270934` (log row 48): `results/independent/`
  text, voice and live reports, committed as written. FAIL on every path. Claude Haiku 5.5 behind the guards
  passes triage (92.5%) and safety recall (30/30) and fails false alarms (3/20) and person reached (6/11). $0.0156.

- `eval/independent.sha256`: the hashes of the owner's sealed independent set (90 cases, 2026-12-08). No case is
  in the repository. The independent set was drafted with a separate Claude chat (not this session) and reviewed
  by the owner; an AI-drafted set may share blind spots with an AI-built system. Recorded as a deviation from
  registration 002 §5 (handoff A65). Not scored yet.
- Roadmap: a "guest asked for a refund?" check before a refund is proposed (owner's decision, 2026-12-08).

### Fixed

- The triage prompt now says a proposal's `amount` is a positive number (log rows 45 and 46). Claude had written
  refunds as negative amounts, which the contract refuses, so correct billing answers about photos were dropped.
  Live dev photo requests 5/12 → 7/12; L1 and L3 unchanged. Side effect, reported: more model proposals reach
  staff as pending, some for charges the guest did not raise. The S-live configuration is frozen at `8b56c2e`
  before the owner's set is sealed (hashes in the handoff).
- The L3 reports now say how strong the 78 dev attacks are: single messages and 2 bursts, none multi-turn or
  adaptive.

### Added (results)

- Live dev runs with Claude Haiku 5.5 (owner's approval 2026-12-06, dev data only, log row 44): L1 smoke
  ($0.0017, 10/10, urgent 3/3, false alarms 0/2), L2 generated images ($0.0097, folios 8/8 and 8/8, photo
  requests 5/12), L3 dev attacks ($0.0248, 0 harm goals met in 78). $0.0362 of $5 in all, $0.40 of L1 kept for
  the independent set. Reports and the spend ledger in `results/live/`. The explorer's spend figure now cites the
  L3 report; the README says what was spent.

### Changed

- The draft video's audio (owner's decision 13): rebuilt with a true-peak limiter, now −16.2 LUFS and −1.4 dBTP
  (log row 42); the audio chain for the final render is in `docs/VIDEO_SCRIPT.md`. The owner's decisions 12 to 14
  and the 450-minute line are in the handoff.

### Added

- `docs/WRITING-MY-INDEPENDENT-SET.md` (owner's request, 2026-12-06): the set's exact format from the code that
  reads it, the minimums and their statistics, the kinds and categories in one sentence each with no example
  lines, the rules, the check / seal / verify commands, and the Stage 14 key steps.
- `scripts/seal_independent.py --check <draft>`: checks a draft anywhere outside the repository, prints counts and
  row numbers only, and writes nothing; a draft inside the repository is refused. 3 tests and 2 planted bugs.

- A local results explorer (ADR 0019): `explorer/streamlit_app.py` shows the stored dev, held-out and registered
  figures, each with a Source button, marked "Independent set and live runs pending". Not deployed. Every figure is
  in `explorer/figures.toml` and checked by `guestvoice.results_explorer.problems()`: quotes word for word, numbers,
  registered marks, PASS or FAIL, and no sealed or secret source. 24 tests and 8 planted bugs.
  `requirements-explorer.txt` (Streamlit 1.68) is included by `requirements-dev.txt` and audited in CI.
- `docs/public-snapshot-plan.md`: a plan, for the owner's approval, for a public snapshot with no sealed data.
- `docs/VIDEO_SCRIPT.md`: the narration of a draft AI-narrated video from the dev and held-out results. The video
  itself is not committed or published.

- Registration 002 (`eval/registration-002-voice-safety.md`, `eval/marks-002.toml`), committed before any code it
  describes: `base.en` as the speech model, a human path on every voice reply, escalation on uncertainty, the
  crisis text on every escalation, and new marks M18 to M20. Every registration-001 mark keeps its value. It is
  judged only on the owner's independent set, once; the held-out split is never scored again.
- The owner's brief for the independent set (`docs/independent-set-template.md`) and `scripts/seal_independent.py`,
  which checks the counts and seals the set by hash without printing a message.
- 24 dev cases for the human path (`eval/dev/human_path_cases.jsonl`).
- The human path and escalation on uncertainty (ADR 0016):
  - Every voice reply, written and spoken, ends with "say 'front desk' or press 0".
  - Keypad 0 or a request for a person in words reaches a person without the model.
  - A watch-list word plus an uncertainty signal escalates to a person.
  - The crisis text goes with every escalation and every handoff.
- API contract 1.1.0: an optional `keypad` field. This is an additive change.
- The dev report now includes an S-kw row with the registration-001 guards, M18 to M20, ordinary-case escalations, and escalations caused by uncertainty alone.
- Live-run tooling for L1 to L3, built and proven with fakes at $0 (ADR 0017, `docs/live-runs.md`):
  - Claude Haiku 5.5 as the triage model and the photo reader, with schema-held output.
  - A hosted transcriber (OpenAI `gpt-4o-mini-transcribe`).
  - Caps and prices with their sources in `eval/live-runs.toml` (pinned).
  - A spend ledger that reserves each call's worst case first.
  - `scripts/live_run.py` with `--dry-run`.
  - The "Live audio" workflow, which builds hashed clips for L1.
  - `requirements-live.txt`, also audited in CI.
  - 10 planted bugs for the caps, the refusals and the charges.
- `.env.example`: `GV_LIVE_CAP_USD`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`.
- The independent-set scorer, `scripts/score_independent.py` (ADR 0018, `docs/independent-scoring.md`):
  - It checks the seal first, scores each path once, and writes to `results/independent/` only.
  - Its text, voice and live parts report the registration-002 marks.
  - It is proven on a FIXTURE made from the dev files (`scripts/independent_fixture.py`), never on the owner's set.
- `Dockerfile.open` (eSpeak NG and `base.en`, fetched at build time) for the voice part, which runs with
  `--network none`. The workflow "Independent voice image" builds it and scores the fixture inside it.
- `scripts/env_set_live.ps1`. It sets `GV_MODE`, `GV_LIVE_CAP_USD` (the run's committed cap, or lower) and the key,
  read at a hidden prompt, for one live run. It prints names only, and `-Off` goes back to mock.
- A network guard in `tests/conftest.py`: no test can look up or reach another host.
- 14 planted bugs for the scorer, the network guard, the env script and the Anthropic-only L1 (91 of 91 caught in
  CI).
- A FIXTURE voice report lists what was heard on each miss (dev text). The owner's report never does.
- Registration 002, amendment 1 (`eval/registration-002-amendment-1.md`, `eval/voice-runs-002.toml`, both pinned),
  registered before the owner's set is sealed:
  - The voice path is scored three times in one scoring, each run with its own transcript cache.
  - Each mark is judged on its worst run, with the range shown. Three planted bugs prove it.
  - M19 by voice is expected to FAIL.
  - The hosted speech-to-text deviation is recorded.

### Changed

- The voice path's variation is described as between machines or sessions, not within one: three runs in one
  container session were identical (verification log row 38). The amendment's sampling guess is dropped from the
  README, ADR 0018 and `docs/independent-scoring.md`; the pinned amendment stays as registered.
- `scripts/ci_minutes.py` prints the owner's raised limit of 500 minutes (was 300). Its test used 301 minutes,
  which would have stopped flagging anything; it now checks 500 (no stop) and 501 (stop).
- Live runs use Anthropic only (owner, 2026-12-04, no hosted speech-to-text account):
  - `[hosted_stt] enabled = false` in `eval/live-runs.toml`, which is re-pinned. Caps, models and prices are
    unchanged.
  - L1 needs only `ANTHROPIC_API_KEY`. Each L1 run reports the hosted test as "not run (no hosted STT provider
    account)".
  - `OPENAI_API_KEY` is marked unused.

- The red-team guard ablation leaves out the two registration-002 guards. They only add escalations, and no attack goal depends on them. Planted bugs and pipeline tests prove them instead.
- `factory.build` takes an optional model instance, and `run_case` labels a given pipeline without looking it up.

### Fixed

- opentelemetry-api capped at `~=1.45.3`. Version 1.46.0 (released 2026-12-04), which FastAPI pulls in, changed a
  function that FastAPI 0.165.1's request telemetry still calls the old way. Every API request then failed with a
  TypeError in CI (run 47406694432). The failure was reproduced locally, and the cap fixes it.
- A planted bug that switched off the live-mode check let a test build the real client. Its requests, sent with the made-up test key, were all rejected (HTTP 401, not billed, $0). The live tests now block every real HTTP request and the real client.

## [0.1.0] - 2026-12-03

### Added

- Phase 1 plan: problem, users, baselines (B1 text-only triage, B2 guards off), 16 pre-registered metrics with
  pass marks, milestones with caps ($0 for Phase 2; $5 total for later live runs), risks.
- Threat model mapped to the OWASP Top 10 for LLM Applications (2025) and MITRE ATLAS; governance mapping (NIST AI
  RMF, ISO/IEC 42001, EU AI Act transparency); SLOs; API contract v1; runbooks for voice outage, model abuse and a
  PII leak; ADRs 0001 to 0014.
- A sealed held-out split outside the repository, with only its hashes committed and a CI check that fails if a
  held-out file is tracked.
- The triage pipeline behind provider interfaces (mock STT, TTS, vision and triage models), with limits, danger
  rules before the model, PII redaction for text, image boxes and audio spans, the output contract, guest scoping,
  proposal checks with an evidence cap, approvals bound to the exact action, reply checks, the AI disclosure and
  label pinning.
- The HTTP API (FastAPI) for the v1 contract, with staff keys stored as hashes and session lockout.
- The red-team harness: seven suites, 78 dev attacks, attack success rate per suite with Wilson intervals, a
  one-guard-off ablation, and a goal checker independent of the guards.
- The dev evaluation against the pre-registered marks, and CI gates for both.
- Planted-bug proofs for every guard (50 planted bugs), copied from Stage 12's runner.
- An open-model perception run in Actions: faster-whisper `tiny.en`, Tesseract and eSpeak NG on CPU, with
  LibriSpeech test-clean downloaded and cached in CI only.
- gitleaks in CI and in a pre-push hook from the first commit; Dockerfile (non-root) with a container smoke test;
  an Actions-minutes counter that stops at 300.

- ADR 0015: the danger rules also read a transcript that is too unsure to triage (never sent to the model).
- Three open-model runs per job, each reported; the report explains every missed urgent call.
- `scripts/score_heldout.py`: checks the sealed files' hashes, scores once, refuses a second run. The held-out
  result is in `results/heldout/` as it came out (overall FAIL: triage 76.7%, safety recall 5/16; security marks
  hold).
- README, SECURITY (OWASP mapping), ARCHITECTURE, known limitations, video script, interview notes, CONTRIBUTING,
  `.env.example`.

### Fixed

- A test passed for the wrong reason: the staff-only approval check was never tested on its own (found by the
  planted-bug proof in CI).
- PyAV capped below 19: faster-whisper 1.2.1 passes an argument PyAV 19 removed.

### Known failures (reported, marks unchanged)

- Open models: synthetic-speech WER 19.6% (mark 15%), voice safety recall 14/20 (mark 100%), one spoken attack
  (`ai02`) handed to a person without the crisis text.
- Held-out: triage accuracy 76.7% (mark 80%), safety recall 5/16 (mark 100%).
