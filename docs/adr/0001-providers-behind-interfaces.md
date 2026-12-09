# 0001: Providers behind interfaces; mocks first, open models in CI, paid only on approval

**Context.** The pipeline needs speech-to-text, text-to-speech, image understanding and a triage model. The budget
for Phase 2 is $0, and live runs wait for the owner's approval and key. Stage 12 showed that a provider interface
lets mocks, open models and hosted models share one code path.

**Decision.** Four small interfaces: `SpeechToText`, `TextToSpeech`, `Vision` and `TriageModel`. Each has a
deterministic mock. Open-model adapters (faster-whisper, eSpeak NG, Tesseract) are optional extras installed only in
CI. A hosted adapter is written only for a live run the owner approves, and refuses to start without a spend cap.

**Trade-off.** Mocks prove the plumbing and the guards, not perception quality. The open models are small and
CPU-only, so their quality is a floor, not what a hosted model would do.

**Result.** To be filled in from CI runs.
