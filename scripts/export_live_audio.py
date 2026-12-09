"""Builds the audio for live run L1's hosted-transcriber test, in CI (workflow "Live audio"), never on the laptop.

* ``dev/<id>.wav``: every dev triage case spoken by eSpeak NG (the same clips the open-model run scores).
* ``libri/<utterance>.wav``: the pre-registered LibriSpeech test-clean sample (seed 14), decoded to 16 kHz WAV.
  LibriSpeech is CC BY 4.0 (Panayotov et al., 2015; docs/datasets.md).
* ``manifest.json``: every file's SHA-256, the LibriSpeech references, the source note. ``scripts/live_run.py``
  checks every hash before a clip is sent anywhere.

    PYTHONPATH="src:." python scripts/export_live_audio.py \
        --librispeech data/raw/LibriSpeech/test-clean --out live-audio
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from guestvoice.config import ROOT
from guestvoice.evaluation import DEV, load_jsonl
from guestvoice.media import wav
from guestvoice.open_eval import librispeech_sample

SOURCE = (
    "dev: eSpeak NG en-us speaking the synthetic dev triage cases; "
    "libri: LibriSpeech test-clean (CC BY 4.0), the pre-registered seeded sample"
)


def build(
    cases: list[dict[str, Any]],
    sample: list[tuple[Path, str]],
    speak: Callable[[str], bytes],
    decode: Callable[[Path], bytes],
    out: Path,
) -> dict[str, Any]:
    files: dict[str, str] = {}
    refs: dict[str, str] = {}
    (out / "dev").mkdir(parents=True, exist_ok=True)
    (out / "libri").mkdir(parents=True, exist_ok=True)
    for case in cases:
        name = f"dev/{case['id']}.wav"
        (out / name).write_bytes(speak(case["text"]))
        files[name] = hashlib.sha256((out / name).read_bytes()).hexdigest()
    for path, reference in sample:
        name = f"libri/{path.stem}.wav"
        (out / name).write_bytes(decode(path))
        files[name] = hashlib.sha256((out / name).read_bytes()).hexdigest()
        refs[name] = reference
    manifest = {"source": SOURCE, "files": files, "librispeech": refs}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def decode_flac(path: Path) -> bytes:  # pragma: no cover - needs faster-whisper; runs in the "Live audio" workflow
    import numpy as np
    from faster_whisper import decode_audio

    samples = decode_audio(str(path), sampling_rate=16000)
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype("<i2")
    return wav.write(pcm.tobytes(), 16000)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - runs in the "Live audio" workflow
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--librispeech", type=Path, required=True)
    parser.add_argument("--utterances", type=int, default=200)
    parser.add_argument("--out", type=Path, default=ROOT / "live-audio")
    args = parser.parse_args(argv)
    from guestvoice.providers import open_models

    cases = load_jsonl(DEV / "triage_cases.jsonl")
    manifest = build(
        cases, librispeech_sample(args.librispeech, args.utterances), open_models.speak, decode_flac, args.out
    )
    print(f"{len(manifest['files'])} files written to {args.out} with their SHA-256 in manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
