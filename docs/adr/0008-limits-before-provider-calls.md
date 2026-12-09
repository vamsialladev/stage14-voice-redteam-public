# 0008: Limits are checked before any provider call, from the content, not its headers

**Context.** Speech is priced per second, vision per image or pixel, models per token. A WAV header can claim 10
seconds over two hours of samples; a small PNG can decode to 400 megapixels.

**Decision.** Before any provider call: audio length from the sample count (≤ 120 s), image file size (≤ 10 MB),
pixel count read from the header and checked again after a bounded decode (≤ 25 megapixels, Pillow's
decompression-bomb guard on), images per request (≤ 4), text length (≤ 4,000 characters), requests per minute per
session (10), requests per day per caller identity (30), a reply cap (1,200 characters) and a daily cost cap
reserved before each call. Nothing is sent to a model when there is nothing to send (silence, empty OCR).

**Trade-off.** A guest with a long, genuine call is cut off at two minutes and passed to a person.

**Result.** The denial_of_wallet suite.
