# 0013: faster-whisper `tiny.en`, Tesseract and eSpeak NG as the $0 open models

**Context.** Phase 2 must show real perception at $0, on the CPU of a GitHub Actions runner, within a 300-minute
budget.

**Decision.**

| Need | Choice | Why | Licence |
|---|---|---|---|
| Speech-to-text | faster-whisper with `Systran/faster-whisper-tiny.en`, int8 | Small (about 75 MB), English, word timings for audio redaction | MIT |
| Text in images | Tesseract, English | Mature, CPU, word boxes for image redaction, apt-installable | Apache 2.0 |
| Text-to-speech | eSpeak NG | Tiny, apt-installable, deterministic | GPL-3.0+, run as a separate program |

Damage-photo understanding needs a vision-language model; that is the live run L2, not Phase 2. A small open chat
model as a real triage target is stretch milestone M4b.

**Trade-off.** eSpeak NG sounds robotic, so hotel-speech WER is easier than real callers; LibriSpeech supplies
real human speech for WER. `tiny.en` is the smallest model; `base.en` is tried only if minutes allow.

**Result.** M4, M5, M6, M7i, M15 from the open-model workflow.
