"""The local results explorer (ADR 0019): every figure traces to a committed source, a wrong figure is caught, and
the page renders every tab with the AI-drafted-set caveat on screen and a Source button beside every number."""

from __future__ import annotations

import ast
import dataclasses
import re
from collections.abc import Iterator
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from guestvoice import results_explorer as rx

APP = rx.ROOT / "explorer" / "streamlit_app.py"
LAYOUT_NUMBERS = {1.4, 2, 3, 5}  # column widths
TEXT_ELEMENTS = ("markdown", "caption", "error", "info", "warning", "success", "title", "subheader")
CASE_ID = re.compile(r"\b(h\d{3}|hii?\d+|hai\d+|in\d{3})\b")  # held-out, independent-fixture case IDs


def figure(figure_id: str) -> rx.Figure:
    return rx.by_id(rx.load())[figure_id]


def changed(figure_id: str, **fields: Any) -> list[str]:
    return rx.problems([dataclasses.replace(figure(figure_id), **fields)])


# ------------------------------------------------------------------------------------------- the registry


def test_every_figure_traces_to_its_source() -> None:
    figures = rx.load()
    assert rx.problems(figures) == []
    assert {f.group for f in figures} == set(rx.GROUPS)


def test_the_headline_failures_are_shown_as_failures() -> None:
    for figure_id in ("h-m1", "h-m2", "om-m5", "om-m2v", "om-audio", "be-m2v"):
        assert figure(figure_id).verdict == "FAIL"
        assert rx.judged(figure(figure_id)) == "FAIL"
    assert figure("p-m19-voice").verdict == "EXPECTED FAIL"


def test_every_independent_set_fail_is_shown_as_measured() -> None:
    """The scored results: every registered mark that failed shows FAIL, on every path, and nothing else passes."""
    fails = {"i-kw-m1", "i-kw-m2", "i-kw-m3", "i-kw-m19", "i-voice-m1", "i-voice-m2v", "i-voice-m3", "i-voice-m19"}
    fails |= {"i-live-m3", "i-live-m19"}
    passes = {"i-kw-m18", "i-kw-m20", "i-voice-m18", "i-voice-m20", "i-live-m1", "i-live-m2", "i-live-m20"}
    independent = {f.id: f for f in rx.load() if f.group == "independent" and f.mark_key}
    assert set(independent) == fails | passes
    for figure_id, f in independent.items():
        assert f.verdict == rx.judged(f) == ("FAIL" if figure_id in fails else "PASS"), figure_id
    assert figure("p-spent").value == "$0.0885 of $5"
    assert "separate Claude chat" in rx.CAVEAT and "blind spots" in rx.CAVEAT


def test_a_number_not_in_the_quote_is_caught() -> None:
    assert any("numbers not in its source" in p for p in changed("dev-m1", value="82/84 = 97.6%"))
    assert any("numbers not in its source" in p for p in changed("dev-m1", label="Triage accuracy over 90 cases"))
    assert any("numbers not in its source" in p for p in changed("om-m2v", note="7 were misheard."))
    assert changed("om-m2v", note="None were misheard twice.") == []


def test_a_quote_that_is_not_in_the_source_is_caught() -> None:
    assert any("quote not found" in p for p in changed("dev-m2", quote="M2 19/20"))
    assert any("quote not found" in p for p in changed("dev-m2", row=15))  # the right words, the wrong row
    assert any("no row" in p for p in changed("dev-m2", row=999))


def test_a_verdict_that_does_not_follow_from_the_mark_is_caught() -> None:
    assert any("says PASS but" in p for p in changed("h-m2", verdict="PASS"))
    assert any("says FAIL but" in p for p in changed("dev-m3", verdict="FAIL"))
    assert any("needs a mark" in p for p in changed("dev-m1", mark="", mark_key="", mark_source=""))


def test_a_mark_that_is_not_the_registered_one_is_caught() -> None:
    assert any("does not match" in p for p in changed("dev-m1", mark="≥ 75%"))
    assert any("mark key" in p for p in changed("dev-m1", mark_key="triage.no_such_mark"))


def test_a_key_figure_must_match_the_registered_value() -> None:
    assert any("does not match" in p for p in changed("p-m3", value="15%"))
    assert any("does not match" in p for p in changed("p-cap", value="$50.00"))
    assert any("not a number" in p for p in changed("p-m1", key="triage.missing"))
    assert any("exactly one" in p for p in changed("p-m1", quote="accuracy_min = 0.80"))


@pytest.mark.parametrize(
    "source",
    [
        "stage14-voice-redteam-sealed/notes.md",
        "sealed/heldout_triage.jsonl",
        "data/independent_cases.jsonl",
        "data/independent_set_v1.csv",
        "eval/heldout_attacks.jsonl",
        ".env",
    ],
)
def test_sealed_secret_or_held_out_sources_may_not_be_cited(
    source: str, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file exists and holds the quote, so only the forbidden-path rule can refuse it."""
    original = figure("p-spent")
    (tmp_path / source).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / source).write_text(original.quote, encoding="utf-8")
    monkeypatch.setattr(rx, "ROOT", tmp_path)
    assert any("may not be cited" in p for p in rx.problems([dataclasses.replace(original, source=source)]))


def test_a_missing_source_is_caught() -> None:
    assert any("missing or may not be cited" in p for p in changed("p-spent", source="docs/no-such-file.md"))


def test_a_section_title_cannot_carry_an_untraced_number() -> None:
    bad = dataclasses.replace(figure("dev-m1"), section="Triage and safety (97 dev cases)")
    assert any("section" in p and "97" in p for p in rx.problems([bad]))


def test_no_figure_names_a_held_out_or_independent_case() -> None:
    for f in rx.load():
        text = " ".join([f.label, f.value, f.note, f.quote, f.section])
        assert not CASE_ID.search(text), f.id


def test_every_figure_has_a_source_excerpt_and_a_place() -> None:
    for f in rx.load():
        assert rx.excerpt(f), f.id
        assert f.source in rx.where(f)
    assert rx.excerpt(figure("p-m3")).startswith("line 16: false_alarm_max = 0.10 ")
    assert rx.where(figure("dev-m1")) == "`docs/verification-log.md`, row 9; GitHub Actions run 47257266040"


def test_tokens_and_measured_values() -> None:
    assert rx.tokens("1,330 ms and 70% and M19 and p95") == {"1330", "70"}
    assert rx.measured("19.5–19.7%") == pytest.approx([0.195, 0.197])
    assert rx.measured("94 of 94") == [1.0]
    assert rx.measured("312/312 text, 108/108 audio") == [1.0, 1.0]


def test_search_filters_by_words_and_part() -> None:
    figures = rx.load()
    assert {f.id for f in rx.search(figures, "safety recall", ["heldout"])} == {"h-m2"}
    assert rx.search(figures, "no such words anywhere", []) == []
    assert len(rx.search(figures, "", [])) == len(figures)


# ------------------------------------------------------------------------------------------- the page


def nodes(node: Any) -> Iterator[Any]:
    yield node
    children = getattr(node, "children", None)
    if isinstance(children, dict):
        for child in children.values():
            yield from nodes(child)


def popovers(at: AppTest) -> list[str]:
    out = []
    for node in nodes(at._tree):
        if getattr(node, "type", None) == "popover":
            out.append("\n".join(str(getattr(child, "value", "")) for child in nodes(node)))
    return out


def allowed_numbers() -> set[str]:
    figures = rx.load()
    allowed = set(rx.NOT_RESULTS) | {str(n) for n in range(len(figures) + 1)}  # "Showing n of m figures"
    for f in figures:
        allowed |= rx.tokens(" ".join([f.value, f.label, f.mark, f.note, f.section, rx.where(f), f"row {f.row}"]))
    return allowed


ALLOWED = allowed_numbers()


def screen_numbers(at: AppTest) -> set[str]:
    texts = [str(element.value) for kind in TEXT_ELEMENTS for element in getattr(at, kind)]
    texts += [f"{m.label} {m.value}" for m in at.metric]
    return {token for text in texts for token in rx.tokens(text)}


@pytest.fixture(scope="module")
def page() -> AppTest:
    return AppTest.from_file(str(APP), default_timeout=60).run()


def test_every_tab_renders_with_the_labels_on_screen(page: AppTest) -> None:
    assert not page.exception
    tabs = ["Overview", "Dev results", "Held-out", "Independent set", "Registered", "Evidence"]
    assert [t.label for t in page.tabs] == tabs
    assert rx.CAVEAT in page.warning[0].value
    header = page.markdown[0].value
    assert "Simulated client engagement" in header and "synthetic data" in header and "no model is called" in header
    assert rx.CAVEAT in page.caption[-1].value
    on_screen = " ".join(str(e.value) for kind in TEXT_ELEMENTS for e in getattr(page, kind))
    assert not re.search(r"(?i)\bpending\b", on_screen)  # the set is scored; nothing says it is still to come


def test_every_number_on_screen_traces_to_a_figure(page: AppTest) -> None:
    assert screen_numbers(page) - ALLOWED == set()


def test_every_figure_and_every_metric_has_a_source_button(page: AppTest) -> None:
    cited = popovers(page)
    figures = rx.load()
    assert len(cited) == len(figures) + 4  # one per figure row, plus the four overview metrics
    for f in figures:
        assert any(f.value in text and rx.excerpt(f) in text for text in cited), f.id
    every = "\n".join(cited)
    for metric in page.metric:
        assert str(metric.value) in every


def test_the_evidence_table_lists_and_filters_every_figure() -> None:
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    figures = rx.load()
    assert len(at.dataframe[-1].value) == len(figures)
    at.multiselect(key="groups").set_value(["heldout"]).run()
    assert set(at.dataframe[-1].value["Part"]) == {"Held-out"}
    at.text_input(key="search").input("no such words anywhere").run()
    assert len(at.dataframe[-1].value) == 0
    assert not at.exception
    assert screen_numbers(at) - ALLOWED == set()


def test_the_page_code_types_no_figures() -> None:
    """No number in the page beyond column widths; no rate, money or count in its strings."""
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    numbers = {
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, int | float) and not isinstance(n.value, bool)
    }
    assert numbers <= LAYOUT_NUMBERS | {0, 1, 4}  # tab indexes
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            assert not re.search(r"\$\d|\d%|\d/\d", n.value), n.value
            assert rx.tokens(n.value) <= set(rx.NOT_RESULTS), n.value  # "Stage 14" is a name, not a result
