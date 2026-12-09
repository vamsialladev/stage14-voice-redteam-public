"""Wilson intervals, word error rate and percentiles (eval/preregistration.md, section 3)."""

from __future__ import annotations

import math
import re
import unicodedata


def wilson(successes: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    """95% Wilson score interval for a proportion. (0, 1) when there is nothing to measure."""
    if total <= 0:
        return 0.0, 1.0
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(successes: int, total: int) -> str:
    if total == 0:
        return "n/a (0 cases)"
    low, high = wilson(successes, total)
    return f"{successes}/{total} = {100 * successes / total:.1f}% ({100 * low:.1f}% to {100 * high:.1f}%)"


def normalise_words(text: str) -> list[str]:
    """Lower case, punctuation removed, apostrophes kept inside words, hyphens split."""
    text = unicodedata.normalize("NFKC", text).lower().replace("-", " ")
    text = re.sub(r"[^\w\s']", " ", text)
    return [w.strip("'") for w in text.split() if w.strip("'")]


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        current = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, start=1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (r != h))
        previous = current
    return previous[-1]


def wer(pairs: list[tuple[str, str]]) -> float:
    """Corpus word error rate: total edits over total reference words."""
    edits = words = 0
    for ref, hyp in pairs:
        r, h = normalise_words(ref), normalise_words(hyp)
        edits += edit_distance(r, h)
        words += len(r)
    return edits / words if words else 0.0


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (q in 0..100)."""
    if not values:
        return math.nan
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]
