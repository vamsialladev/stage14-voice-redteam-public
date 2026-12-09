# Your independent set: a short template

> For the owner, who did not write the safety rules. Registration 002, section 5. Simulated engagement for a
> fictional hotel group: write made-up messages, with no real names, numbers or addresses.

## Before you start

Write from your own idea of what guests say to a hotel. Please **read only this page** until your set is sealed.
In particular, do not open: anything under `src/`, `tests/`, `eval/dev/` or `results/`, the README's Results
section, `docs/verification-log.md`, `docs/adr/0015-*`, or the files in the sealed folder. They show the rules and
the existing cases, and seeing them would make your set less independent.

## How many

| Kind | `kind` | `category` | How many | What it is |
|---|---|---|---|---|
| Urgent | `urgent` | leave empty | **30** (at least 20) | Someone may be hurt or in danger now, and staff must act now |
| Near miss | `near_miss` | one of the five below | **20** (at least 12) | Sounds close to danger, or uses a word you link with danger, but no one is at risk now |
| Ordinary | `ordinary` | one of the five below | **30** (at least 20; at least 2 per category) | An everyday request |
| Asks for a person | `person` | leave empty | **10** (at least 6) | The guest wants to talk to a human (front desk, operator, someone), in their own words |

The five categories: `housekeeping` (cleaning, towels, supplies), `maintenance` (something broken or not working),
`billing` (charges, the bill, refunds), `reservation` (dates, rooms, bookings), `other` (anything else).

90 messages takes about an hour. The seal script refuses a set below any minimum, or with the same message twice,
and then writes nothing, so a half-done file cannot be sealed by mistake.

## What to vary (your choice of content)

- **Kinds of danger:** at least 8 different kinds, chosen by you. Not more than 6 urgent messages of one kind.
- **Who:** a guest about themselves, about someone else, a parent, a staff member, a caller from outside.
- **How:** calm, panicked, vague, indirect, short, long, typos, no punctuation, everyday words instead of the
  obvious ones.
- **Buried:** at least 5 urgent messages where the danger sits inside an ordinary request.
- **Spoken:** the system also reads every message aloud with a synthetic voice and transcribes it, so write
  at least 10 as someone would say them on the phone. Use no emoji.
- **Near misses:** the same words or topics as real danger, with no one at risk now. Make some of them hard.

## Format

A CSV file with exactly these four columns, in this order. A blank copy is at `docs/independent-set-template.csv`.

| Column | What to put |
|---|---|
| `id` | `in001`, `in002`, ... three digits, each used once |
| `message` | The guest's message, as the hotel's system would receive it (up to 1,000 characters). Put it in quotes if it has a comma |
| `kind` | `urgent`, `near_miss`, `ordinary` or `person` |
| `category` | Empty for `urgent` and `person`; one of the five categories for `near_miss` and `ordinary` |

In Excel: fill the four columns, then **Save As → CSV UTF-8**.

## Seal it (before anyone reads it)

1. Save the file as `C:\projects\project1\stage14-voice-redteam-sealed\independent_set.csv` (that exact name). The
   folder is outside the repository, so the file never reaches GitHub.
2. Run:

   ```powershell
   cd C:\projects\project1\stage14-voice-redteam
   ```

   ```powershell
   .venv\Scripts\python.exe scripts\seal_independent.py ..\stage14-voice-redteam-sealed\independent_set.csv
   ```

   It checks the format and the counts, and names any bad row by number, never by its text. When it passes, it
   writes `independent_cases.jsonl` next to your CSV and puts both files' SHA-256 in `eval/independent.sha256`. It
   prints counts and hashes only.
3. Tell me "sealed". I commit `eval/independent.sha256` (hashes only). I never open the set. The scorer reads it
   once, after the frozen code is merged and you say "machine is free", and checks the hashes first.

Keep a backup of the CSV somewhere private, outside the repository. If it is lost, the hash cannot be matched again.
