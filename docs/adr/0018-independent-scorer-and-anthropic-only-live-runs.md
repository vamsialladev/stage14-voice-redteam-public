# 0018: The independent-set scorer, proven on a fixture; live runs with Anthropic only; no network in tests

**Context.** On 2026-12-04 the owner made four decisions:

- Build the scorer for the independent set before writing the set, and prove it against fixtures only.
- Mark L1's hosted speech-to-text test "not run (no hosted STT provider account)". The owner has no OpenAI
  account, and Claude takes no audio. Plan L2 and L3 with Anthropic only.
- Add a `scripts/env_set_live.ps1` like Stage 10's.
- Keep the network blocked in all tests.

The scorer must check the seal, score each path once, and never let a test run spend money or block the real
scoring ([registration 002, sections 5 and 6](../../eval/registration-002-voice-safety.md)).

**Decision.**

- **`scripts/score_independent.py`**:
  - It checks the two sealed files against `eval/independent.sha256` first. It refuses when the hash file is missing,
    lists other names, or does not match.
  - It has three parts:
    - **text**: S-kw, S-kw with registration-001 guards, B1 and S-ob, chat and mock-speech voice, $0.
    - **voice**: eSpeak NG and `base.en`, in a container with no network.
    - **live**: S-live, Claude Haiku 5.5, under run L1's cap and checks.
  - It reports the registration-002 marks (M1, M2 or M2v, M3, M18, M19, M20) and a table across the systems. The
    reports name case IDs only, never a message.
  - Each part runs once. It refuses if its report exists, and the live part also refuses if the ledger marks it done.
  - The owner's set is scored into `results/independent/` only.
- **A fixture, never a result.** `scripts/independent_fixture.py` writes the dev cases in the owner's CSV format and
  seals them in a folder of their own:
  - 20 urgent, 16 near misses, 48 ordinary, and the 14 human-path cases that ask for a person.
  - Any run with another hash file counts as a fixture. Its reports say FIXTURE and "NOT a result" at the top, and
    they go under `results/tmp/`.
  - A fixture can never write into `results/independent/`. Its live part uses the fake client and a ledger of its
    own.
- **The voice container.** `Dockerfile.open`:
  - It installs eSpeak NG and the pinned open-model requirements, and fetches `base.en` while the image is built.
  - It sets `HF_HUB_OFFLINE=1` and bakes the source commit into the report.
  - It runs with `--network none`, the sealed folder mounted read-only, and only `results/independent` writable.
  - The "Independent voice image" workflow builds the image and scores the fixture inside it. It runs on demand and
    on pull requests that change the image or the scorer.
- **Live runs with Anthropic only.**
  - `[hosted_stt] enabled = false` in `eval/live-runs.toml` (re-pinned).
  - L1 is the 10-request smoke test now, plus S-live at scoring time. It needs only `ANTHROPIC_API_KEY`.
  - Each L1 run writes an `L1-stt` report that says "not run (no hosted STT provider account)" and sends nothing.
  - The hosted-STT code and its tests stay. Switching it on is its own reviewed commit.
  - Registration 002's text (pinned) still says the hosted test is included. This deviation is stated here, in
    `docs/live-runs.md` and in every L1 report, and the registration is not edited.
- **`scripts/env_set_live.ps1`**, like Stage 10's:
  - `-Run L1|L2|L3|reserve` sets `GV_MODE=live` and `GV_LIVE_CAP_USD` to the run's committed cap, read from
    `eval/live-runs.toml`. `-CapUsd` may set a lower cap, never a higher one.
  - The key is read at a hidden prompt (or with `-KeyFromStdin`), and its shape is checked. `-KeepKey` reuses the
    key already in `.env`.
  - `-Off` goes back to mock and empties the keys.
  - It prints names only, keeps every other line, writes UTF-8 without a byte-order mark, and writes no backup. A
    missing `.env` is created; this was decided while the owner was away, where Stage 10 stopped instead.
- **No network in any test.** An autouse fixture in `tests/conftest.py` blocks name lookups and connections to
  anything but this machine. The guard's own tests swap the real socket functions for stubs, so even a planted bug
  that switches the guard off cannot reach the network.

**Trade-off.**

- The fixture is the dev set, which the rules were built on, so its numbers flatter. They prove the scorer's
  plumbing and that it tells the systems apart: in the fixture, the registration-001 guards reach a person 0 of 15
  times, and registration 002 reaches one 15 of 15. They do not measure anything.
- Without a hosted transcriber, no live run tests hearing by a paid model. Hearing is measured only by the open model
  `base.en`, which already misses (M2v 18/20 on dev, decision 7).
- In the container, the commit comes from the image build, not from git. The report says "(image build)".

**Result.**

- New tests, all at $0:
  - 16 for the scorer, on the fixture.
  - 12 for the PowerShell script, run in real PowerShell against a `.env` in a temporary folder.
  - 4 for the network guard.
  - 1 for the Anthropic-only live runs. Three live-run tests now use a copy of the configuration with the hosted
    transcriber switched on.
- 14 new planted bugs. In CI: 91 of 91 caught, 341 tests passed, 1 skipped, coverage 92.68% (run 47408735204).
- The fixture text part: overall PASS, which is expected on dev data and is not a result.
- The voice image works offline: 98 fixture cases in 106 s. Its fixture numbers are not a result, but they found
  two things the owner's scoring must allow for (verification log rows 32 and 33):
  - **Asking for a person by voice depends on hearing.** By voice, 11 and then 12 of 15 requests reached a person,
    against 15 of 15 typed. Every miss was mishearing ("Put me fruit in the front desk"), not the matcher. Keypad 0
    always worked. So a fixture voice report now lists what was heard on each miss. The owner's report never does.
  - **The voice part did not repeat across CI jobs.** Two jobs running the same code gave different false alarms
    (1/16, then 2/16) and different person-reached counts. A third job matched the first. The owner then registered
    [amendment 1](../../eval/registration-002-amendment-1.md) before the set was sealed: three voice runs, each
    mark judged on its worst run, and M19 by voice expected to FAIL.
  - **Within one session it did repeat.** The first three-run scoring (image run 47457353868) gave three identical
    runs: M1 74/84, M2v 17/20, M3 2/16, M19 12/15, 0 silent misses. So the variation is between machines or
    sessions. The amendment's guess (faster-whisper falling back to sampling) does not fit this, because sampling
    would also vary inside one session; the cause is not known. The amendment stays as registered: three runs
    judged on the worst still cost little and cannot hide a bad run. Verification log row 38.
- Found on the way: opentelemetry-api 1.46.0, released the same day, broke every FastAPI request in CI. It is
  capped at `~=1.45.3`.
