"""Stage 14 results explorer: the stored results, each with a Source button.

Hosted on Streamlit Community Cloud from the public snapshot (main file explorer/streamlit_app.py, no secrets).
No model is called, no key is read, nothing is stored. Every figure comes from `explorer/figures.toml`, which
`guestvoice.results_explorer.problems()` checks against the committed files it quotes. Run it locally:

    .venv\\Scripts\\python -m streamlit run explorer/streamlit_app.py

Simulated client engagement for a fictional hotel group; synthetic data. The independent set is scored once and was
drafted with a separate Claude chat; the page says so at the top and the foot.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import streamlit as st  # noqa: E402

from guestvoice import results_explorer as rx  # noqa: E402

COLOURS = {
    "PASS": "green",
    "FAIL": "red",
    "EXPECTED FAIL": "orange",
    "FIXTURE": "violet",
    "REGISTERED": "blue",
    "REPORTED": "gray",
    "NOT RUN": "gray",
}
# The four headline figures, with a short label that fits a metric; the full label is in the help and the Source.
OVERVIEW = {
    "i-kw-m2": "Rules alone: urgent messages caught",
    "i-live-m2": "Claude with guards: urgent caught",
    "i-live-m19": "Claude with guards: person requests reached",
    "h-harm": "Held-out: harm goals met, guarded",
}
GROUP_NAMES = {
    "dev": "Dev results",
    "heldout": "Held-out",
    "independent": "Independent set",
    "registered": "Registered",
}


def badge(verdict: str) -> str:
    return f":{COLOURS[verdict]}-badge[{verdict}]"


def source_button(figure: rx.Figure, key: str) -> None:
    """The Source button: the file, the log row or key, the run, and the exact source text."""
    with st.popover("Source", key=f"src-{key}"):
        st.markdown(f"**{figure.label}**: {figure.value}  \nFrom {rx.where(figure)}")
        if figure.quote:
            st.caption("Quoted word for word from the source:")
            st.code(figure.quote, language=None, wrap_lines=True)
        st.caption("The source text:")
        st.code(rx.excerpt(figure), language=None, wrap_lines=True)


def figure_rows(figures: list[rx.Figure], prefix: str) -> None:
    for figure in figures:
        name, value, mark, verdict, source = st.columns([5, 3, 2, 2, 1.4], vertical_alignment="center")
        name.markdown(figure.label + (f"  \n:gray[{figure.note}]" if figure.note else ""))
        value.markdown(f"**{figure.value}**")
        mark.markdown(f"mark {figure.mark}" if figure.mark else ":gray[–]")
        verdict.markdown(badge(figure.verdict))
        with source:
            source_button(figure, f"{prefix}-{figure.id}")


def group_tab(figures: list[rx.Figure], group: str) -> None:
    for section, members in rx.sections(figures, group).items():
        st.subheader(section)
        figure_rows(members, group)


def overview_tab(figures: list[rx.Figure]) -> None:
    lookup = rx.by_id(figures)
    columns = st.columns(len(OVERVIEW))
    for column, (figure_id, short) in zip(columns, OVERVIEW.items(), strict=True):
        figure = lookup[figure_id]
        with column:
            st.metric(short, figure.value, help=f"{figure.label}. Mark {figure.mark}.")
            st.markdown(badge(figure.verdict))
            source_button(figure, f"overview-{figure.id}")
    st.markdown(
        "**The headline.** Rules alone miss half the urgent messages. The model with guards caught every urgent "
        "message but recognised only some of the requests for a person. Every path fails at least one registered "
        "mark, and each FAIL stands as measured."
    )
    st.markdown(
        "**How it got here.** On the cases I wrote while building it, triage and safety pass. On a split I sealed "
        "before writing any code, the guards stopped every attack, but the danger rules and the keyword model missed "
        "most urgent messages. After that, every voice reply offers a person and doubt near a danger word escalates "
        "(registration 002): no urgent message was missed silently on the independent set, at the price of more "
        "false alarms."
    )
    st.markdown(
        "**Next (roadmap).** Better detection of a request for a person, which fails on typed text as well as by "
        "voice, and a check that the guest asked for a refund before one is proposed."
    )


def evidence_tab(figures: list[rx.Figure]) -> None:
    st.markdown(
        "Every figure on these pages, with the committed file it comes from. Search or filter, then open a "
        "figure's Source button on its own tab."
    )
    left, right = st.columns([3, 2])
    with left:
        text = st.text_input("Search figures, files or runs", key="search")
    with right:
        groups = st.multiselect("Part", list(GROUP_NAMES), format_func=GROUP_NAMES.get, key="groups")
    shown = rx.search(figures, text, groups)
    st.caption(f"Showing {len(shown)} of {len(figures)} figures.")
    st.dataframe(
        [
            {
                "ID": f.id,
                "Part": GROUP_NAMES[f.group],
                "Figure": f.label,
                "Value": f.value,
                "Verdict": f.verdict,
                "Source": f.source + (f" (row {f.row})" if f.row is not None else ""),
                "Run": f.run,
            }
            for f in shown
        ],
        hide_index=True,
        width="stretch",
    )


def main() -> None:
    st.set_page_config(page_title="Stage 14 results explorer", page_icon="🎧", layout="wide")
    st.title("Stage 14 results explorer")
    st.markdown(
        "Voice and photo guest triage with a red team. **Simulated client engagement** for a fictional hotel group; "
        "**synthetic data**. **Stored results only:** no model is called, no key is used, nothing is stored. Every "
        "figure has a **Source** button with the file, the verification-log row and the run it comes from."
    )
    st.warning(f"**{rx.CAVEAT}.**")
    figures = rx.load()
    tabs = st.tabs(["Overview", "Dev results", "Held-out", "Independent set", "Registered", "Evidence"])
    with tabs[0]:
        overview_tab(figures)
    with tabs[1]:
        st.caption("Cases I wrote while building it, so these flatter the system. Mock providers unless it says so.")
        group_tab(figures, "dev")
    with tabs[2]:
        st.caption(
            "A split sealed before any code, scored once on the mock and rule paths, never scored again. I "
            "wrote it too, so it is a weak check, not independent evidence."
        )
        group_tab(figures, "heldout")
    with tabs[3]:
        st.caption(
            "Sealed before scoring, scored once from one commit with no tuning, never scored again. Drafted with a "
            "separate Claude chat and reviewed by the owner. Case IDs and messages stay out of this page."
        )
        group_tab(figures, "independent")
    with tabs[4]:
        st.caption("Registered before scoring. These are marks and plans, not results.")
        group_tab(figures, "registered")
    with tabs[5]:
        evidence_tab(figures)
    st.divider()
    st.caption(
        f"{rx.CAVEAT}. Local and read-only: no model calls, no keys, no sign-in, no analytics. Simulated "
        "organisation; synthetic data. Vamsi Alla."
    )


main()
