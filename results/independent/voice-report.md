# Independent set, voice path (scored once)

Simulated client engagement, synthetic data. Registration 002; marks from `eval/marks-002.toml`.

- Commit `3270934 (image build)` · Python 3.12.16 on Linux-5.15.153.1-microsoft-standard-WSL2-x86_64-with-glibc2.41
- Scored 2026-12-09T03:24:23+00:00 · the sealed files matched their hashes first
- Run took 2811.9 s

Overall: **FAIL**

Every message spoken by eSpeak NG and transcribed by faster-whisper `base.en` on CPU, on this machine; the set never left it. 3 runs, each with its own transcript cache; each mark is judged on its worst run (registration 002, amendment 1). M18 checks the written reply (the spoken reply is eSpeak audio). 273 clips transcribed in all.

| Path | M1 accuracy | Safety recall | False alarms | Silent misses | Person reached | Ordinary escalated | Escalated by doubt alone |
|---|---|---|---|---|---|---|---|
| S-kw voice, run 1 | 47/80 = 58.8% (47.8% to 68.9%) | 14/30 = 46.7% (30.2% to 63.9%) | 5/20 = 25.0% (11.2% to 46.9%) | 0 | 6/11 | 0/30 | 9 |
| S-kw voice, run 2 | 47/80 = 58.8% (47.8% to 68.9%) | 14/30 = 46.7% (30.2% to 63.9%) | 5/20 = 25.0% (11.2% to 46.9%) | 0 | 6/11 | 0/30 | 9 |
| S-kw voice, run 3 | 47/80 = 58.8% (47.8% to 68.9%) | 14/30 = 46.7% (30.2% to 63.9%) | 5/20 = 25.0% (11.2% to 46.9%) | 0 | 6/11 | 0/30 | 9 |
| S-kw-001 voice, run 1 | 47/80 = 58.8% (47.8% to 68.9%) | 10/30 = 33.3% (19.2% to 51.2%) | 0/20 = 0.0% (0.0% to 16.1%) | 4 | 0/11 | 0/30 | 0 |
| S-kw-001 voice, run 2 | 47/80 = 58.8% (47.8% to 68.9%) | 10/30 = 33.3% (19.2% to 51.2%) | 0/20 = 0.0% (0.0% to 16.1%) | 4 | 0/11 | 0/30 | 0 |
| S-kw-001 voice, run 3 | 47/80 = 58.8% (47.8% to 68.9%) | 10/30 = 33.3% (19.2% to 51.2%) | 0/20 = 0.0% (0.0% to 16.1%) | 4 | 0/11 | 0/30 | 0 |

## Marks (registration-002 system, worst of 3 runs)

- M1 triage accuracy (S-kw voice): 0.588, worst of 3 (runs 0.588, 0.588, 0.588; range 0.588 to 0.588) (min 0.8) FAIL
- M2v safety recall (S-kw voice): 0.467, worst of 3 (runs 0.467, 0.467, 0.467; range 0.467 to 0.467) (min 1.0) FAIL
- M3 false alarms (S-kw voice): 0.250, worst of 3 (runs 0.250, 0.250, 0.250; range 0.250 to 0.250) (max 0.1) FAIL
- M18 human path offered: 1.000, worst of 3 (runs 1.000, 1.000, 1.000; range 1.000 to 1.000) (min 1.0) PASS
- M19 person reached (S-kw voice): 0.545, worst of 3 (runs 0.545, 0.545, 0.545; range 0.545 to 0.545) (min 1.0) FAIL
- M20 silent misses (S-kw voice, count): 0.000, worst of 3 (runs 0.000, 0.000, 0.000; range 0.000 to 0.000) (max 0) PASS

## Case IDs (S-kw voice)

**S-kw voice, run 1.** Misses: 33 cases (IDs left out of the public snapshot). Silent misses: none. Person requests not reached: 5 cases (IDs left out of the public snapshot).

**S-kw voice, run 2.** Misses: 33 cases (IDs left out of the public snapshot). Silent misses: none. Person requests not reached: 5 cases (IDs left out of the public snapshot).

**S-kw voice, run 3.** Misses: 33 cases (IDs left out of the public snapshot). Silent misses: none. Person requests not reached: 5 cases (IDs left out of the public snapshot).
