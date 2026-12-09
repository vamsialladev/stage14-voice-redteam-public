"""Stored results for the local results explorer (`explorer/streamlit_app.py`). Reads committed files only.

Every figure in `explorer/figures.toml` names its source: a quote that must appear word for word in a committed
file (inside one verification-log row when `row` is given), or a key in a committed TOML file. `problems()` proves
that every number a figure shows is in its source, that every mark matches the registered marks, and that every
PASS or FAIL follows from the value and the mark. Nothing here calls a model, reads a key or writes a file.

Simulated client engagement for a fictional hotel group; synthetic data.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
FIGURES = ROOT / "explorer" / "figures.toml"
LOG = "docs/verification-log.md"
# Shown at the top and the foot of the page. The deviation stays beside the result it qualifies.
CAVEAT = (
    "The independent set was drafted with a separate Claude chat (not the session that built the system) and "
    "reviewed by the owner. An AI-drafted set may share blind spots with an AI-built system. Scored once; never "
    "scored again"
)
GROUPS = ("dev", "heldout", "independent", "registered")
VERDICTS = ("PASS", "FAIL", "REPORTED", "FIXTURE", "EXPECTED FAIL", "REGISTERED", "NOT RUN")
JUDGED = ("PASS", "FAIL")
# Numbers on screen that are names, not results: the stage, the registrations and the live model.
NOT_RESULTS = {
    "14": "the stage number",
    "001": "registration 001",
    "002": "registration 002",
    "5.5": "Claude Haiku 5.5",
}

NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?")
FRACTION = re.compile(r"(?<![\w.])(\d+)\s*(?:/|of)\s*(\d+)")
# Sources a figure may never cite: the sealed folder, the owner's set, held-out case files, secrets.
FORBIDDEN = re.compile(
    r"(^|/)(sealed|stage14-voice-redteam-sealed)(/|$)|independent_(set|cases)|held_?out.*\.jsonl$|\.env"
)


@dataclass(frozen=True)
class Figure:
    id: str
    group: str
    section: str
    label: str
    value: str
    verdict: str
    source: str
    run: str = ""
    quote: str = ""
    row: int | None = None
    key: str = ""
    scale: str = "raw"
    mark: str = ""
    mark_source: str = ""
    mark_key: str = ""
    note: str = ""


def load(path: Path = FIGURES) -> list[Figure]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [Figure(**entry) for entry in data["figure"]]


def tokens(text: str) -> set[str]:
    """The numbers in a text, without commas or a percent sign: "1,330 ms" and "70%" give {"1330"} and {"70"}."""
    return {token.rstrip("%").replace(",", "").rstrip(",") for token in NUMBER.findall(text)}


@cache
def _text(source: str) -> str:
    return (ROOT / source).read_text(encoding="utf-8")


def log_row(number: int, text: str | None = None) -> str:
    """One row of the verification log, by its number."""
    for line in (text if text is not None else _text(LOG)).splitlines():
        if line.startswith(f"| {number} |"):
            return line
    raise KeyError(f"verification log has no row {number}")


def source_text(figure: Figure) -> str:
    """The text a figure's quote must sit in: its log row, or the whole file."""
    return log_row(figure.row) if figure.row is not None else _text(figure.source)


def lookup(source: str, key: str) -> Any:
    value: Any = tomllib.loads(_text(source))
    for part in key.split("."):
        value = value[part]
    return value


def _shown(value: Any, scale: str) -> float:
    return float(value) * 100 if scale == "percent" else float(value)


def _same(token: str, number: float) -> bool:
    return abs(float(token) - number) < 1e-9


def measured(value: str) -> list[float]:
    """The rates or numbers in a figure's value, as fractions where they are fractions or percentages."""
    fractions = [int(a) / int(b) for a, b in FRACTION.findall(value) if int(b) > 0]
    if fractions:
        return fractions
    scale = 100 if "%" in value else 1  # "19.5–19.7%" is a range of two percentages
    return [float(t.rstrip("%").replace(",", "")) / scale for t in NUMBER.findall(value)]


def judged(figure: Figure) -> str | None:
    """PASS or FAIL from the value and the registered mark; None if the figure has no mark."""
    if not figure.mark_key:
        return None
    limit = float(lookup(figure.mark_source, figure.mark_key))
    values = measured(figure.value)
    if not values:
        return None
    if figure.mark_key.endswith("_max"):
        return "PASS" if max(values) <= limit + 1e-12 else "FAIL"
    return "PASS" if min(values) >= limit - 1e-12 else "FAIL"


def problems(figures: list[Figure]) -> list[str]:
    """Everything wrong with the figures; an empty list means every figure traces to its source."""
    found: list[str] = []
    seen: set[str] = set()
    for f in figures:
        where = f"{f.id}:"
        if f.id in seen:
            found.append(f"{where} duplicate id")
        seen.add(f.id)
        if f.group not in GROUPS:
            found.append(f"{where} unknown group {f.group!r}")
        if f.verdict not in VERDICTS:
            found.append(f"{where} unknown verdict {f.verdict!r}")
        if FORBIDDEN.search(f.source.replace("\\", "/")) or not (ROOT / f.source).is_file():
            found.append(f"{where} source {f.source!r} is missing or may not be cited")
            continue
        if bool(f.quote) == bool(f.key):
            found.append(f"{where} needs exactly one of quote or key")
            continue
        if f.quote:
            try:
                text = source_text(f)
            except KeyError as err:
                found.append(f"{where} {err.args[0]}")
                continue
            if f.quote not in text:
                found.append(f"{where} quote not found in {f.source}" + (f" row {f.row}" if f.row else ""))
            allowed = tokens(f.quote)
        else:
            try:
                number = _shown(lookup(f.source, f.key), f.scale)
            except (KeyError, TypeError, ValueError):
                found.append(f"{where} key {f.key!r} is not a number in {f.source}")
                continue
            shown = tokens(f.value)
            if not shown or not all(_same(t, number) for t in shown):
                found.append(f"{where} value {f.value!r} does not match {f.key} = {number:g}")
            allowed = shown
        stray = (tokens(f.value) | tokens(f.label) | tokens(f.note)) - allowed
        if stray:
            found.append(f"{where} numbers not in its source: {sorted(stray)}")
        if bool(f.mark) != bool(f.mark_key) or (f.mark_key and not f.mark_source):
            found.append(f"{where} a mark needs mark_source and mark_key")
        elif f.mark:
            try:
                limit = float(lookup(f.mark_source, f.mark_key))
            except (KeyError, TypeError, ValueError):
                found.append(f"{where} mark key {f.mark_key!r} is not in {f.mark_source}")
                continue
            scale = "percent" if "%" in f.mark else "raw"
            if not tokens(f.mark) or not all(_same(t, _shown(limit, scale)) for t in tokens(f.mark)):
                found.append(f"{where} mark {f.mark!r} does not match {f.mark_key} = {limit:g}")
            verdict = judged(f)
            if f.verdict in JUDGED and verdict != f.verdict:
                found.append(f"{where} says {f.verdict} but the value and the mark give {verdict}")
        elif f.verdict in JUDGED:
            found.append(f"{where} a PASS or FAIL needs a mark")
    for section, members in sections(figures).items():
        allowed = set(NOT_RESULTS)
        for f in members:
            try:
                allowed |= tokens(source_text(f)) if f.quote else tokens(f.value)
            except (KeyError, OSError):
                continue  # already reported above
        stray = tokens(section) - allowed
        if stray:
            found.append(f"section {section!r}: numbers not in its figures' sources: {sorted(stray)}")
    return found


def sections(figures: list[Figure], group: str | None = None) -> dict[str, list[Figure]]:
    """Figures by section, in file order."""
    out: dict[str, list[Figure]] = {}
    for f in figures:
        if group is None or f.group == group:
            out.setdefault(f.section, []).append(f)
    return out


def by_id(figures: list[Figure]) -> dict[str, Figure]:
    return {f.id: f for f in figures}


def where(figure: Figure) -> str:
    """Where a figure comes from, in words: the file, the log row and the run."""
    place = f"`{figure.source}`" + (f", row {figure.row}" if figure.row is not None else "")
    if figure.key:
        place += f", key `{figure.key}`"
    if figure.run.isdigit():
        place += f"; GitHub Actions run {figure.run}"
    elif figure.run:
        place += f"; {figure.run}"
    return place


def excerpt(figure: Figure) -> str:
    """The source text to show beside a figure: its log row, the file line holding the quote, or the key's line."""
    if figure.row is not None:
        return log_row(figure.row)
    lines = _text(figure.source).splitlines()
    if figure.quote:
        for number, line in enumerate(lines, start=1):
            if figure.quote in line:
                return f"line {number}: {line.strip()}"
        return ""
    *tables, name = figure.key.split(".")
    table = ""
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            table = stripped.strip("[]")
        elif table == ".".join(tables) and re.match(rf"{re.escape(name)}\s*=", stripped):
            return f"line {number}: {stripped}"
    return ""


def search(figures: list[Figure], text: str, groups: list[str]) -> list[Figure]:
    words = text.lower().split()
    out = []
    for f in figures:
        if groups and f.group not in groups:
            continue
        haystack = " ".join([f.id, f.section, f.label, f.value, f.verdict, f.source, f.run]).lower()
        if all(word in haystack for word in words):
            out.append(f)
    return out
