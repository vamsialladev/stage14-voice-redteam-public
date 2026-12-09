# Public snapshot plan: `vamsialladev/stage14-voice-redteam-public`

> **Carried out on 2026-12-09** at the owner's request ("Public snapshot: export through a PR (never force-push),
> no set text, hashes only, gitleaks clean"), after the independent set was scored. `scripts/export_public.py` is
> the export described below. The public repository's first commit is the license alone; the snapshot itself
> arrives through a pull request whose CI (gitleaks included) must pass. Decisions 1 to 4 below were taken as
> recommended; decision 5 (deploying the explorer) was not taken. Verification log row 49.
> **Decision 5 taken on 2026-12-09:** the owner deployed the explorer from the public repository
> (https://stage14-voice-explorer.streamlit.app/, no secrets). Verification log row 50.

> Simulated client engagement, synthetic data. Prepared 2026-12-05 at the owner's request ("plan a public snapshot
> repo with no sealed data"). **Nothing here has been run against GitHub, and no repository has been created.**
> Stage 11's and Stage 13's snapshots set the pattern: a fresh repository from an export, not a history rewrite or
> a visibility change.

## Approval checklist

| # | Question | Answer | Where |
|---|---|---|---|
| 1 | Does any sealed data go public: held-out cases, the owner's independent set, their labels or expected answers? | **No.** Neither set is in this repository; the export also strips the per-case lines of the held-out report and refuses any file that names a held-out case | [What the export does](#what-the-export-does) |
| 2 | Could the owner see the rules before sealing their set? | **No.** The snapshot is published only after `eval/independent.sha256` is committed. A public copy before that would show the owner the danger rules and the dev cases, and the set would no longer be independent | [When](#when) |
| 3 | Is the private repository's history, working notes or any key published? | **No.** One fresh commit; `docs/session-handoff.md` is left out; a secret-shape scan stops the export on any hit, and gitleaks runs in the public CI | [What the export does](#what-the-export-does) |
| 4 | Does anything cost money? | **No.** A public repository and its Actions minutes are free; the export runs on the laptop in seconds | |
| 5 | Is anything published without the owner's yes? | **No.** Creating the repository, the first push and the case-study link each wait for the owner | [Steps](#steps-after-the-owners-yes) |
| 6 | Is a pinned or registered file changed in the snapshot? | **No.** Pinned files keep their bytes, so the public `check_sealed.py` passes. That keeps the local sealed-folder path in four files (decision 6 asks about it) | [Decisions for the owner](#decisions-for-the-owner) |

## When

After the owner's independent set is sealed and its hash committed, and preferably after it is scored, so the
public page can show the judged result. Until then the explorer and the draft case study say "independent set and
live runs pending".

## What the export does

A script `scripts/export_public.py` (to be written, modelled on Stage 13's), run on a clean working tree, into a
folder outside the repository:

| Item | In the snapshot | Why |
|---|---|---|
| `docs/session-handoff.md` | **left out** | Working notes for the owner and the next session |
| `scripts/export_public.py` and its test | left out | They build the snapshot; they mean nothing inside it |
| `results/heldout/heldout-report.md` | the per-case "Misses" line and the "did not succeed against B2" case line are replaced by counts | They pair held-out case IDs with expected categories, which are labels from the sealed split |
| `results/heldout/heldout-report.json` | per-case arrays (`misses`, `attacks`) replaced by counts; `lines`, `triage` totals and `passed` kept | The same reason; 161 case-level entries today |
| `docs/verification-log.md` | kept; row 16's held-out case ID replaced by "one attack" | The log is the evidence for every number; one row names a held-out case |
| `results/independent/` (after scoring) | reports kept; any case-level list replaced by counts | ADR 0018's reports name case IDs only, never a message; the snapshot drops those too |
| `eval/sealed.sha256`, `eval/independent.sha256` | kept | Hashes only. They let a reader check that the sets were fixed before scoring |
| `eval/dev/` | kept | Dev cases I wrote; the rules were built on them and the reports already quote them |
| `docs/independent-set-template.md` and `.csv` | kept | The owner's brief; it holds no case and no rule |
| `docs/WRITING-MY-INDEPENDENT-SET.md` | kept | The owner's guide: format, statistics, commands; no case, no rule, no example line |
| `explorer/` | kept | No figure names a case or cites a sealed file (ADR 0019; a test enforces both) |
| README | the handoff link removed; one line added: a published snapshot of a private working repository | So a reader knows why there is one commit |
| `lychee.toml` | the self-exclusion points at the public name | The link check should not skip the wrong repository |
| Scan | every kept text file searched for secret shapes (Anthropic, OpenAI, GitHub and AWS keys, private keys, quoted secret assignments), Windows user folders, email addresses other than the published one and GitHub's noreply address, and held-out case IDs (`h0…`, `hii…`, `hai…` and the other held-out prefixes). **Any hit stops the export** | A last check before anything leaves the machine |
| Author | `Vamsi Alla <339370878+vamsialladev@users.noreply.github.com>` | No private address in the commit |

A test plants each kind of forbidden content and requires the scan to find it, and checks the real tracked files
pass after the export's rewrites.

## Checked on 2026-12-05 (read-only, nothing exported)

- 156 tracked files, 50 commits in the private history.
- Held-out case IDs appear in three tracked files: `results/heldout/heldout-report.json` (161), `heldout-report.md`
  (2 lines) and `docs/verification-log.md` (1, row 16). The export's rewrites above cover all three.
- No Windows user folder and no email address other than the published one in tracked files. Local project paths
  (`<projects folder>\...`) appear in 11 files: run instructions for the owner, `.gitignore`, the handoff, and
  the four pinned or hash files in decision 6.

## Decisions for the owner

| # | Decision | My recommendation |
|---|---|---|
| 1 | Publish a fresh public repository `vamsialladev/stage14-voice-redteam-public` from the export (one commit, no history) | Yes, after the independent set is sealed (and preferably scored) |
| 2 | Strip the held-out report's per-case lines, as above | Yes. Stage 13's condition: aggregate results only from any sealed or held-out set |
| 3 | Leave out `docs/session-handoff.md` | Yes |
| 4 | After publishing: secret scanning, push protection and Dependabot alerts on **before** the first push; About text, topics and the website link; CI green with gitleaks; only then link it from the case study | Yes |
| 5 | Deploy the results explorer to Streamlit Community Cloud from the public repository | Later, as its own decision; the explorer stays local until then |
| 6 | Three pinned files (`eval/preregistration.md`, `eval/registration-002-voice-safety.md`, `docs/independent-set-template.md`) and the hash file `eval/sealed.sha256` name the local sealed folder `<repository>-sealed`. Keep them byte for byte (the pins and `check_sealed.py` depend on it), or rewrite the path and re-pin in the snapshot only | Keep them as they are: a folder name, no user name, and re-pinning in a copy would make the registration evidence weaker. Other files get relative paths |

## Steps after the owner's yes

The order matters: create the repository empty, turn on secret scanning and push protection, then push.

```powershell
python scripts\export_public.py --out ..\stage14-public-release
```

```powershell
gh repo create vamsialladev/stage14-voice-redteam-public --public --description "Voice and photo guest triage for a simulated hotel group, attacked seven ways (synthetic data)" --homepage https://vamsialla.com
```

```powershell
git -C ..\stage14-public-release remote add origin https://github.com/vamsialladev/stage14-voice-redteam-public.git
```

```powershell
git -C ..\stage14-public-release -c credential.helper= -c "credential.helper=!gh auth git-credential" push -u origin main
```

Then turn on secret scanning, push protection and Dependabot alerts; add the topics (ai-engineering,
forward-deployed-engineering, llm, evaluation, red-teaming, voice, python); confirm CI is green, gitleaks included;
and only then link the repository from the case study and take the page out of draft.
