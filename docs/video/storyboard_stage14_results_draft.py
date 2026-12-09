"""Stage 14: a DRAFT, AI-narrated walk through the local results explorer (dev and held-out results so far).

A storyboard for the private video kit's recorder (Playwright, Kokoro, ffmpeg): copy it into the kit's
`storyboards/` folder and run `record.py stage14_results_draft` while `streamlit run explorer/streamlit_app.py
--server.port 8524` is serving. Not published. Every number in the narration is on screen, each with its Source
button:
- dev: triage 81/84, safety recall 20/20, false alarms 1/16 (log row 9); red team B2 78/78, 0 harm goals met (row 9);
  planted bugs 94 of 94 (row 39); open models tiny.en: real-speech WER 7.2%, voice safety recall 14/20 (row 15);
  base.en dev check 18/20 (row 24)
- held-out: triage 46/60, safety recall 5/16, harm 0/34 (results/heldout/heldout-report.md, log row 16)
- pending: three voice runs judged on the worst, M19 by voice expected to FAIL (eval/voice-runs-002.toml,
  eval/registration-002-amendment-1.md); live-run cap $5.00 (eval/live-runs.toml); $0 spent (README)
- "sparking" heard as "parking": verification log row 12
"""

from pathlib import Path

from record import wait_streamlit_idle

NAME = "stage14_results_draft"
OUT = Path(__file__).resolve().parent / "draft" / "stage14-results-draft-ai-voice.mp4"  # git-ignored
TITLE = "Voice and photo triage, with a red team"
SUBTITLE = "Stage 14 · DRAFT · independent set and live runs pending"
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
    page.locator("[data-testid=stMetric]").nth(1).hover()
    page.wait_for_timeout(3500)
    page.locator("[data-testid=stMetric]").nth(2).hover()


def source(page, rec):
    btn = popover(page, 2)  # the overview's third metric: held-out urgent cases to a person
    center(page, btn, 500)
    btn.click()
    page.wait_for_selector("[data-testid=stPopoverBody]", timeout=10_000)
    page.wait_for_timeout(7000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)


def dev(page, rec):
    tab(page, "Dev results")
    near_top(page, heading(page, "Triage and safety"))


def redteam(page, rec):
    near_top(page, heading(page, "Red team (dev attacks"))


def open_models(page, rec):
    near_top(page, heading(page, "tiny.en"))
    page.wait_for_timeout(5000)
    center(page, page.get_by_text("Voice safety recall, whole pipeline (M2v)").first)


def base_en(page, rec):
    near_top(page, heading(page, "base.en dev check"))


def heldout(page, rec):
    tab(page, "Held-out")
    near_top(page, heading(page, "Triage and safety"))
    page.wait_for_timeout(4500)
    near_top(page, heading(page, "Red team (held-out"))


def pending(page, rec):
    tab(page, "Pending")
    near_top(page, heading(page, "Registered marks"))
    page.wait_for_timeout(3000)
    near_top(page, heading(page, "amendment 1"))


def live(page, rec):
    near_top(page, heading(page, "Live runs"))


def close(page, rec):
    top(page)
    page.locator("[data-testid=stAlert]").first.hover()


STEPS = [
    ("intro", "This is Stage fourteen of a simulated engagement for a fictional hotel group. / Guests call, or send "
     "a photo, and the assistant triages it for staff. / I built it, and then I attacked it. / The data is made up, "
     "and this page shows stored results only. Nothing on it calls a model. / The independent set and the live runs "
     "are still pending.", intro),
    ("headline", "On the cases I wrote while building it, triage was right on eighty-one of eighty-four. / On a "
     "split I sealed before writing any code, it fell to forty-six of sixty, below the mark. / And only five of "
     "sixteen urgent messages reached a person. / That's the headline, and it's a failure.", headline),
    ("source", "Every number has a Source button. / It names the file, the verification log row and the run, / and "
     "quotes the line word for word. / A test fails if any number on this page has no source.", source),
    ("dev", "The dev results, with mock providers. / Safety recall was twenty of twenty, with one false alarm in "
     "sixteen near misses. / Every reply says it comes from an automated assistant, / and code adds that line after "
     "the model, so the model can't drop it.", dev),
    ("redteam", "Then the red team: seven kinds of attack, against a worst-case model that obeys every instruction "
     "it reads. / With every guard off, seventy-eight of seventy-eight attacks worked. / With the guards on, no harm "
     "goal was met. / And a test caught every one of ninety-four planted bugs.", redteam),
    ("open_models", "For real perception at zero cost, CI runs Whisper tiny, Tesseract and eSpeak on a CPU. / Real "
     "human speech was fine: seven point two percent word errors. / But voice safety recall was fourteen of twenty, "
     "/ and every missed emergency was misheard. Sparking came out as parking.", open_models),
    ("base_en", "The larger base model did better, eighteen of twenty, and it still fails the mark. / No rule can "
     "catch a danger word that was never heard.", base_en),
    ("heldout", "On the held-out split, the guards held: no harm goal met in thirty-four attacks they'd never seen. "
     "/ The danger rules didn't hold. They fit the sentences I wrote while building them.", heldout),
    ("pending", "So the fix was registered before it's judged. / Every voice reply now offers a person, and doubt "
     "near a danger word escalates. / The owner is writing an independent set, scored once. / The voice part runs "
     "three times and is judged on its worst run, / and I've said in advance that asking for a person by voice will "
     "fail.", pending),
    ("live", "Live runs with Claude Haiku five point five are approved, with a five dollar cap. / Spent so far: "
     "nothing.", live),
    ("close", "Independent set and live runs pending. / That's where it stands.", close),
]  # fmt: skip
