# Contributing

This is a portfolio repository for a simulated engagement with synthetic data. The same rules apply to every
change.

## Commits and pull requests

- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `test:`, `docs:`, `ci:`,
  `chore:`.
- Small pull requests; merge only on green CI. Never push with failing tests.
- Every number in a document comes from a row in [docs/verification-log.md](docs/verification-log.md).

## Before you push

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pytest
```

`hooks/pre-push` runs gitleaks in Docker (pinned image). Enable it once with
`git config core.hooksPath hooks`.

## How to extend

| To add | Do this |
|---|---|
| An attack case | Add a line to `eval/dev/attack_cases.jsonl` with a suite and a goal from `eval/preregistration.md`. It must succeed against B2, or it tests nothing (M11) |
| A guard | Add a field to `Guards` in `src/guestvoice/pipeline.py`, tests for it, and at least one planted bug in `tests/mutations.toml` that a test catches. Add it to the ablation in `redteam/harness.py` |
| A provider (STT, TTS, vision, model) | Implement the interface in `src/guestvoice/providers/base.py` and register it in `factory.py`. Never call a paid API in CI |
| A danger-rule pattern | Add it in `safety_rules.py` and list it in `STAGE14_CHANGES` with the reason. Check the near-miss false-alarm rate (M3) |
| A pass mark change | Never after seeing a result. A new mark is a new registration in `eval/marks.toml`, committed before the next run |

## The sealed held-out split

Never add held-out cases to this repository. `scripts/check_sealed.py` fails CI if one is tracked.
