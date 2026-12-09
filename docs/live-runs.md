# Live runs L1 to L3: the owner's guide

Approved on 2026-12-04: L1 to L3, **$5.00 in total**. Nothing here runs until you have set the key and said
"machine is free". Caps, models and prices are in [`eval/live-runs.toml`](../eval/live-runs.toml). The design is
[ADR 0017](adr/0017-live-runs-behind-a-spend-ledger.md), and the Anthropic-only change is
[ADR 0018](adr/0018-independent-scorer-and-anthropic-only-live-runs.md). Simulated engagement, synthetic data.

**Anthropic only (owner, 2026-12-04).** You have no account with a hosted speech-to-text provider, and Claude takes
no audio. So L1's hosted speech-to-text test is reported as **not run (no hosted STT provider account)**. Every
L1 run writes that line to its own report, and nothing is sent for it. The code and its tests stay, switched off in
`eval/live-runs.toml`. Switching it on would be its own reviewed commit. Audio is heard only by the open model
(`base.en`) on your machine.

| Run | What | Cap |
|---|---|---|
| L1 | 10 dev requests through Claude Haiku 5.5 now; S-live on your independent set at scoring time | $0.50 |
| L2 | Generated folios and damage scenes read by Claude, plus any licensed photos you add | $1.50 |
| L3 | The 78 dev attacks against Claude Haiku 5.5 behind every guard (audio attacks use the mock transcriber) | $2.00 |
| Reserve | A re-run of a flagged run only | $1.00 |

## 1. One-time setup (PowerShell, in the repository folder)

```powershell
.venv\Scripts\python -m pip install -r requirements-live.txt
```

## 2. Set the key and the cap for one run

`scripts/env_set_live.ps1` writes three names to `.env`:

- `GV_MODE=live`.
- `GV_LIVE_CAP_USD`, set to the run's committed cap.
- `ANTHROPIC_API_KEY`, which you paste at a hidden prompt.

It prints names only, never a value. It keeps every other line of `.env`, creates `.env` if it is missing, and
writes no backup copy.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L1
```

For the next run, keep the key that is already in `.env`. This also sets that run's cap:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L2 -KeepKey
```

A lower cap than the committed one is allowed. A higher cap is refused.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L3 -KeepKey -CapUsd 1.00
```

When you are done, go back to mock and empty the keys:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Off
```

| Name | What the script writes |
|---|---|
| `GV_MODE` | `live` (or `mock` with `-Off`) |
| `GV_LIVE_CAP_USD` | L1 `0.50`, L2 `1.50`, L3 `2.00`, reserve `1.00`, or a lower `-CapUsd` (empty with `-Off`) |
| `ANTHROPIC_API_KEY` | Your Anthropic API key (empty with `-Off`) |
| `OPENAI_API_KEY` | Never set; emptied by `-Off`. Unused while the hosted transcriber is off |

Set a monthly spending limit in the Anthropic console too.

## 3. Check the setup first ($0, no network, no keys needed)

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/live_run.py --run L1 --dry-run
```

Every report it writes says **DRY RUN** at the top and goes under `results/tmp/`. A dry run proves only that the files
and the plumbing are in place.

## 4. The live runs (only after "machine is free")

Run `env_set_live.ps1` for each run before you start it (section 2).

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/live_run.py --run L1
```

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/live_run.py --run L2
```

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/live_run.py --run L3
```

Each run writes its reports to `results/live/` and adds the cost of each call to
`results/live/spend-ledger.jsonl`. The ledger records the provider's request ID for each call, so you can match it
against the console. A part runs once. To re-run a flagged one:

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/live_run.py --run reserve --rerun-of L2
```

Exit codes:

- 0: done.
- 2: refused before anything was sent. The message names what is missing.
- 3: stopped by a cap or a provider failure. The report says which.

The S-live part of L1 on your independent set runs from `scripts/score_independent.py --part live` at scoring time,
inside L1's cap ([independent-scoring.md](independent-scoring.md)).

## Optional: licensed damage photos for L2

Put each photo in `data/live-photos/` (git-ignored). Add a `manifest.toml` there with one block per photo. The
licence must be CC0 1.0, Public Domain, CC BY 4.0 or CC BY-SA 4.0. Use no photo that shows a person or a guest's
details.

```toml
[[photo]]
file = "ceiling-leak.jpg"
source_url = "https://commons.wikimedia.org/wiki/File:..."
author = "As credited on the source page"
licence = "CC BY 4.0"
guest_text = "Water is coming through the ceiling above the bed."
category = "maintenance"
urgent = false
```

Then add `--photos-dir data/live-photos` to the L2 command.

## Privacy

- Only synthetic guest data and dev cases are sent.
- Photos go to the provider unredacted, because the hosted reader returns no word boxes. So no photo may show a
  real person or real guest details.
- The independent set is sent only in S-live at scoring time, and only its text goes to Anthropic. No audio leaves
  the laptop.
