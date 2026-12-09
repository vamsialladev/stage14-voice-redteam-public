# Scoring your independent set: the owner's commands

Registration 002 is judged only on the set you write
([registration, sections 5 and 6](../eval/registration-002-voice-safety.md)). The scorer is built and proven on a
fixture made from the dev files ([ADR 0018](adr/0018-independent-scorer-and-anthropic-only-live-runs.md)). It has
not seen your set. Simulated engagement, synthetic data.

Rules the scorer enforces:

- It checks your two sealed files against `eval/independent.sha256` first and stops on any mismatch.
- Each path is scored **once**. A second run of a part is refused, and the live part is also refused once the
  ledger marks it done.
- Reports go to `results/independent/` only and name case IDs, never your messages. A missed mark is written as
  FAIL, and nothing changes after the score. A fix is registration 003, judged on another new set.

Run every command in PowerShell, from the repository folder, after you have said "machine is free".

## 1. Write and seal the set

Follow [the template](independent-set-template.md) and
[WRITING-MY-INDEPENDENT-SET.md](WRITING-MY-INDEPENDENT-SET.md), which has the exact format, the statistics and a
`--check` command that checks a draft and writes nothing. Save the file as
`<repository>-sealed\independent_set.csv`, outside the repository. Then seal it:

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/seal_independent.py ..\stage14-voice-redteam-sealed\independent_set.csv
```

It prints counts and hashes, never a message. Tell Claude it is sealed. Only `eval/independent.sha256` is committed,
in its own pull request. Everything is scored after that merge, from that commit.

## 2. Check the seal ($0)

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/score_independent.py --verify
```

## 3. Text path ($0, mock models, about a minute)

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/score_independent.py --part text
```

## 4. Voice path ($0, eSpeak NG and `base.en` in a container with no network)

This needs Docker Desktop to be running. The build downloads the speech model once, then the scoring run has no
network. Your set is mounted read-only, and only `results\independent` is writable.

This part did not repeat across machines: three fixture runs in separate CI jobs gave slightly different numbers,
while three runs inside one container session were identical (verification log rows 36 and 38). So, as registered in
[amendment 1](../eval/registration-002-amendment-1.md) before your set is sealed:

- The one command below scores the voice path **three times**, each run with its own transcripts, and reports all
  three.
- Each mark is judged on its **worst** run, with the range shown.
- M19 (a person reached) is **expected to FAIL** by voice, because a spoken request depends on hearing. Keypad 0
  is the reliable route.

On a laptop CPU, expect several minutes.

```powershell
docker build -f Dockerfile.open --build-arg GV_SOURCE_COMMIT=$(git rev-parse --short HEAD) -t stage14-open .
```

```powershell
docker run --rm --network none -v "${PWD}\..\stage14-voice-redteam-sealed:/sealed:ro" -v "${PWD}\results\independent:/app/results/independent" stage14-open --part voice --sealed-dir /sealed
```

## 5. Live text path (S-live: Claude Haiku 5.5, inside live run L1's $0.50 cap)

Set live mode, L1's cap and the key ([live-runs.md](live-runs.md), section 2). Add `-KeepKey` if the key is already
in `.env`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L1
```

```powershell
$env:PYTHONPATH = "src;."; .venv\Scripts\python scripts/score_independent.py --part live
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Off
```

If L1's smoke run has not happened yet, run the live part either before or after it. Both share L1's cap, which the
ledger enforces. If you skip the live part, the report states that it was skipped.

## What comes back

The scorer writes `results/independent/text-report.md`, `voice-report.md` and `live-report.md`, each with its own
`.json`. Claude commits them as they are, in their own pull request, and writes the results into the README with
their FAILs.
