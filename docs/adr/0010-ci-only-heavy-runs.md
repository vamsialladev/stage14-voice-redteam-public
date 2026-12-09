# 0010: Heavy runs in GitHub Actions; planted-bug proofs; gitleaks; a minutes budget

**Context.** The laptop is shared between sessions. Model downloads, datasets and long runs belong in CI. The
repository is private, so GitHub secret scanning is not available on this plan, and Actions minutes are counted.

**Decision.**

- Tests, the red-team regression, planted-bug proofs and every open-model run happen in GitHub Actions on Linux
  runners. Workflows trigger on pull requests and by hand, not on every push to `main`, to save minutes.
- gitleaks from the pinned image `ghcr.io/gitleaks/gitleaks:v8.30.1` scans the full history in CI and in a
  pre-push hook, from the first commit (`7ed9341`).
- Each guard has planted bugs in `tests/mutations.toml`; a CI job plants each and requires a test to fail (Stage 12,
  ADR 0012).
- Minutes are summed from the Actions timing API after each run and written to the handoff. Above 300 minutes,
  work stops and the owner is asked.
- Merge only when every check passes.

**Trade-off.** Slower feedback than a local loop; quick lint and unit runs still happen locally before a push.

**Result.** Minutes used are in session-handoff.md (private working notes, not in this snapshot).
