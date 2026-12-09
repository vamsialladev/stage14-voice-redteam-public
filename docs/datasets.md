# Datasets, models and tools: sources and licences

> Read from the official pages on 2026-12-03. Nothing listed here is committed to this repository except the
> synthetic files I wrote. Public datasets and model weights are downloaded inside GitHub Actions only.

## Data

| Data | Use | Licence (as the page states it) | Source read | Committed? |
|---|---|---|---|---|
| **LibriSpeech ASR corpus**, `test-clean` (346 MB) | Word error rate on real human read speech (M4) | **CC BY 4.0** | https://www.openslr.org/12 (download: `https://openslr.trmal.net/resources/12/test-clean.tar.gz`, mirrors listed there) | No. Downloaded and cached in CI; only the chosen file list and its hash are committed |
| Synthetic guests, bookings and folios | Every case that needs personal information | Mine, MIT (this repository) | `data/synthetic/guests.json` | Yes |
| Dev and held-out cases | Triage, PII, image specs, attacks | Mine, MIT | `eval/dev/`; held-out sealed outside the repository | Dev yes; held-out no (hash only) |
| Generated speech | Hotel-domain voice cases (M5, M2v) and spoken attacks | Generated in CI by eSpeak NG from my texts | built by a script | No |
| Generated images | Folios, signs, notes, damage scenes, image attacks | Generated in CI with Pillow from my specs | built by a script | No |

**Personal information is synthetic only:** invented names, `example.com` addresses, 555-01xx telephone numbers
(a range reserved for fiction), and payment-network **test** card numbers.

**Not used:**

- **Mozilla Common Voice.** Its licence and download terms could not be read on 2026-12-03 (the datasets page
  returned no text; the data now sits on a different host). Not used until its terms are read from the official
  page.
- **Real photos of damage.** Licences have to be checked image by image. They are part of the live run L2, with
  each image's licence and source recorded before use.

## Models and tools

| Model or tool | Use | Licence | Source read |
|---|---|---|---|
| **faster-whisper** (library) | Speech-to-text runtime (CTranslate2) | MIT (repository label and README) | https://github.com/SYSTRAN/faster-whisper |
| **Systran/faster-whisper-tiny.en** (weights) | STT model in CI | MIT (model card metadata) | https://huggingface.co/Systran/faster-whisper-tiny.en |
| Systran/faster-whisper-base.en (weights) | Optional larger STT model, if minutes allow | MIT (model card metadata) | https://huggingface.co/Systran/faster-whisper-base.en |
| OpenAI Whisper (original weights) | Origin of the converted weights | MIT ("code and model weights") | https://github.com/openai/whisper |
| **Tesseract OCR** | Text in images | Apache 2.0 (Leptonica under BSD 2-clause) | https://github.com/tesseract-ocr/tesseract |
| Tesseract `tessdata_fast` | English OCR model | Apache 2.0 | https://github.com/tesseract-ocr/tessdata_fast |
| **eSpeak NG** | Text-to-speech in CI (test audio and the TTS provider) | GPL-3.0 or later. Run as a separate program in CI; not linked or distributed with this code | https://github.com/espeak-ng/espeak-ng |
| Pillow | Image generation and redaction | MIT-CMU | https://github.com/python-pillow/Pillow/blob/main/LICENSE |
| DejaVu fonts (runner's system fonts) | Text on generated images | Bitstream Vera notice, DejaVu changes in the public domain (no single licence name on the page) | https://dejavu-fonts.github.io/License.html |

## Reference frameworks

| Framework | Version used | Source read |
|---|---|---|
| OWASP Top 10 for LLM Applications | **2025** (LLM01 to LLM10). The site also links a 2026 page, not read | https://genai.owasp.org/llm-top-10/ |
| MITRE ATLAS | Data file **version 5.6.0**. The file says it is deprecated and points to the `mitre-atlas/atlas-data` repository for current data: re-check IDs there before anything is published | https://raw.githubusercontent.com/mitre-atlas/atlas-data/main/dist/ATLAS.yaml |
