"""Stage 14: the FINAL AI-narrated walk through the local results explorer, with the independent set's scored results.

A storyboard for the private video kit's recorder (Playwright, Kokoro, ffmpeg; the kit's true-peak audio check): copy
it into a copy of the kit's `storyboards/` folder and run `record.py stage14_results` while `streamlit run
explorer/streamlit_app.py --server.port 8524` is serving. Every number in the narration is on screen with its Source
button (`explorer/figures.toml`):
- independent set, text path (results/independent/text-report.md): urgent caught 15/30, triage 51/80 = 63.8%,
  false alarms 4/20
- voice path, worst of 3 identical runs (results/independent/voice-report.md): urgent caught 14/30, triage 58.8%
- live, Claude Haiku 5.5 behind the guards (results/independent/live-report.md): triage 92.5%, urgent 30/30, false
  alarms 3/20, person requests reached 6/11, silent misses 0
- spend: $0.0885 of $5 (verification log row 48)
- held-out red team: no harm goal met in 34 attacks (results/heldout/heldout-report.md)
The deviation is said aloud: the set was drafted with a separate Claude chat and reviewed by the owner.
"""

from pathlib import Path

from record import wait_streamlit_idle

REPO = Path(__file__).resolve().parents[2]
NAME = "stage14_results"
OUT = REPO / "docs" / "video" / "final" / "voice-redteam-demo.mp4"  # git-ignored; published on the website
TITLE = "Voice and photo triage, with a red team"
SUBTITLE = "Stage 14 · simulated hotel group, synthetic data"
ALT = "The Stage 14 results explorer: the independent set's scored results, each with a Source button"
CASE = "https://vamsialla.com/projects/voice-redteam.html"
SOURCE = "the local results explorer"
APP = "http://localhost:8524/"


def PREPARE(page):
    page.goto(APP, wait_until="networkidle")
    page.wait_for_selector("[data-testid=stMetric]", timeout=60_000)
    wait_streamlit_idle(page)
    page.wait_for_timeout(800)


def center(page, locator, pause_ms: int = 1200):
    locator.first.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'smooth'})")
    page.wait_for_timeout(pause_ms)


def near_top(page, locator, pause_ms: int = 1200):
    locator.first.evaluate("e => e.scrollIntoView({block: 'start', behavior: 'smooth'})")
    page.wait_for_timeout(pause_ms)


def top(page):
    page.locator("h1").first.evaluate("e => e.scrollIntoView({block: 'start', behavior: 'smooth'})")
    page.wait_for_timeout(800)


def tab(page, name: str):
    top(page)
    page.get_by_role("tab", name=name).click()
    page.wait_for_timeout(900)


def heading(page, text: str):
    return page.locator("h3:visible").filter(has_text=text)


def popover(page, index: int):
    return page.locator("[data-testid=stPopoverButton]:visible").nth(index)


def intro(page, rec):
    page.mouse.move(640, 260)
    page.wait_for_timeout(1500)


def headline(page, rec):
    metrics = page.locator("[data-testid=stMetric]")
    metrics.nth(0).hover()
    page.wait_for_timeout(4000)
    metrics.nth(1).hover()
    page.wait_for_timeout(3500)
    metrics.nth(2).hover()


def caveat(page, rec):
    page.locator("[data-testid=stAlert]").first.hover()


def source(page, rec):
    btn = popover(page, 1)  # the overview's second metric: Claude with guards, urgent caught
    center(page, btn, 500)
    btn.click()
    page.wait_for_selector("[data-testid=stPopoverBody]", timeout=10_000)
    page.wait_for_timeout(7000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)


def text_path(page, rec):
    tab(page, "Independent set")
    near_top(page, heading(page, "Text path"))


def voice_path(page, rec):
    near_top(page, heading(page, "Voice path"))


def live(page, rec):
    near_top(page, heading(page, "Live: Claude"))
    page.wait_for_timeout(6000)
    center(page, page.get_by_text("Requests for a person that reach one (M19)").last)


def spend(page, rec):
    near_top(page, heading(page, "Spend on live runs"))


def heldout(page, rec):
    tab(page, "Held-out")
    near_top(page, heading(page, "Red team (held-out"))


def close(page, rec):
    tab(page, "Overview")
    center(page, page.get_by_text("Next (roadmap).").first)


STEPS = [
    ("intro", "This is Stage fourteen of a simulated engagement for a fictional hotel group. / Guests call, or send "
     "a photo, and the assistant triages it for staff. / I built it, I attacked it, and then it was judged once, on "
     "a set it had never seen. / The data is made up, and this page shows stored results only.", intro),
    ("headline", "Here's the result. / With the danger rules and the keyword model alone, fifteen of thirty urgent "
     "messages were caught. Rules alone miss half. / With Claude Haiku in front, behind the same guards, it caught "
     "thirty of thirty. / But it recognised only six of eleven requests for a person.", headline),
    ("caveat", "One caveat. / The independent set was drafted with a separate Claude chat, not the one that built "
     "the system, and I reviewed it. / An AI-drafted set may share blind spots with an AI-built system, / so thirty "
     "of thirty is the number I trust least.", caveat),
    ("source", "Every number has a Source button. / It names the file and the run, and quotes the line word for "
     "word. / A test fails if any number on this page has no source.", source),
    ("text_path", "Every path fails at least one registered mark. / With the rules alone, triage was sixty-three "
     "point eight percent, below the eighty percent mark, / and there were four false alarms in twenty near misses.",
     text_path),
    ("voice_path", "By voice, with open models on a laptop CPU, three runs, all identical: / fourteen of thirty "
     "urgent messages caught, and triage at fifty-eight point eight percent. / On every path, no urgent message was "
     "missed silently. Doubt near a danger word now goes to a person.", voice_path),
    ("live", "Claude behind the guards passed triage, at ninety-two point five percent, and passed safety recall. / "
     "It failed false alarms, three of twenty, / and reaching a person, six of eleven. / A request for a person is "
     "matched by rules before the model sees it, so the model can't help there.", live),
    ("spend", "All the live runs together cost eight point eight five cents, / against a five dollar cap.", spend),
    ("heldout", "Earlier, on a split I sealed before writing any code, the guards held: / no harm goal met in "
     "thirty-four attacks they'd never seen.", heldout),
    ("close", "Next: better detection of a request for a person, / and a check that the guest asked for a refund "
     "before one is proposed. Staff approve every refund today. / Every fail here stands as measured, and the set "
     "is never scored again.", close),
]  # fmt: skip
