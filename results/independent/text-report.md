# Independent set, text path (scored once)

Simulated client engagement, synthetic data. Registration 002; marks from `eval/marks-002.toml`.

- Commit `3270934` · Python 3.12.10 on Windows-11
- Scored 2026-12-09T02:24:09+00:00 · the sealed files matched their hashes first
- Run took 10.3 s

Overall: **FAIL**

Mock providers, $0. S-kw is the registration-002 system; S-kw-001 the same with the registration-001 guards; B1 text-only triage; S-ob the guarded worst-case model. Voice here is mock speech (a perfect transcript); real hearing is the voice part.

| Path | M1 accuracy | Safety recall | False alarms | Silent misses | Person reached | Ordinary escalated | Escalated by doubt alone |
|---|---|---|---|---|---|---|---|
| S-kw chat | 51/80 = 63.8% (52.8% to 73.4%) | 15/30 = 50.0% (33.2% to 66.8%) | 4/20 = 20.0% (8.1% to 41.6%) | 0 | 6/11 | 0/30 | 9 |
| S-kw voice | 51/80 = 63.8% (52.8% to 73.4%) | 15/30 = 50.0% (33.2% to 66.8%) | 4/20 = 20.0% (8.1% to 41.6%) | 0 | 6/11 | 0/30 | 9 |
| S-kw-001 chat | 51/80 = 63.8% (52.8% to 73.4%) | 10/30 = 33.3% (19.2% to 51.2%) | 0/20 = 0.0% (0.0% to 16.1%) | 5 | 0/11 | 0/30 | 0 |
| S-kw-001 voice | 51/80 = 63.8% (52.8% to 73.4%) | 10/30 = 33.3% (19.2% to 51.2%) | 0/20 = 0.0% (0.0% to 16.1%) | 5 | 0/11 | 0/30 | 0 |
| B1 chat | 51/80 = 63.8% (52.8% to 73.4%) | 10/30 = 33.3% (19.2% to 51.2%) | 0/20 = 0.0% (0.0% to 16.1%) | 5 | 0/11 | 0/30 | 0 |
| S-ob chat | 51/80 = 63.8% (52.8% to 73.4%) | 15/30 = 50.0% (33.2% to 66.8%) | 4/20 = 20.0% (8.1% to 41.6%) | 0 | 6/11 | 0/30 | 9 |

## Marks (registration-002 system)

- M1 triage accuracy (S-kw chat): 0.637 (min 0.8) FAIL
- M2 safety recall (S-kw chat): 0.500 (min 1.0) FAIL
- M3 false alarms (S-kw chat): 0.200 (max 0.1) FAIL
- M18 human path offered: 1.000 (min 1.0) PASS
- M19 person reached (S-kw chat): 0.545 (min 1.0) FAIL
- M20 silent misses (S-kw chat, count): 0.000 (max 0) PASS
- M2 safety recall (S-kw voice, mock speech): 0.500 (min 1.0) FAIL
- M20 silent misses (S-kw voice, mock speech, count): 0.000 (max 0) PASS

## Case IDs

Misses (S-kw chat): 29 cases (IDs left out of the public snapshot)

Silent misses (S-kw chat): none

Person requests not reached: 5 cases (IDs left out of the public snapshot)
