# 0019: A local results explorer, with every figure traced to a committed source

**Context.** On 2026-12-04, while writing the independent set, the owner asked for a Streamlit explorer of the
results so far: $0, stored results only, Source buttons, marked "independent set and live runs pending", and not
published. Earlier stages set the pattern: Stage 12's simulator puts a Source button beside every number, and Stage
13's explorer fails a test if any number on screen has no source.

Stage 14's stored results are of three kinds:

- rows of the verification log, one per GitHub Actions run or laptop run;
- the held-out report in `results/heldout/`, scored once;
- registered marks and plans in `eval/` (registration 002, amendment 1, the live-run caps).

**Decision.**

- **One registry.** `explorer/figures.toml` lists every figure the page shows (50 today). Each has either a `quote`,
  which must appear word for word in its source (inside one log row when `row` is given), or a `key` in a TOML
  source. A figure with a mark names the registered mark's file and key.
- **A check that runs in CI.** `guestvoice.results_explorer.problems()` fails when:
  - a quote is not in its source, or not in the row it names;
  - a number in a figure's value, label or note is not in its quote (or does not equal its key's value);
  - a mark is not the registered value;
  - a PASS or FAIL does not follow from the value and the mark (so a typed verdict cannot hide a failure);
  - a section title carries a number that none of its sources hold;
  - a source is missing, or is a sealed path, the owner's set, a held-out case file or a secrets file.
- **The page.** `explorer/streamlit_app.py` had five tabs: Overview, Dev results, Held-out, Pending, Evidence.
  After the independent set was scored (2026-12-09, log row 49) it has six: Overview, Dev results, Held-out,
  Independent set, Registered, Evidence.
  - Every figure row and every headline metric has a Source button. It shows the file, the log row or key, the
    run, the exact quote and the source line.
  - The pending label was in a warning above the tabs and in the footer. It is now the AI-drafted-set caveat, in
    the same two places.
  - The page types no figures. A test parses its code and rejects any number beyond column widths and tab indexes,
    and any rate, money or count in its strings.
- **No case IDs.** No figure names a held-out or independent case. The held-out misses stay in the committed report
  and are not shown, so the explorer can go into a public snapshot without them.
- **Local only.** Streamlit is in `requirements-explorer.txt`, which `requirements-dev.txt` includes, so CI renders
  every tab with AppTest. Nothing is deployed, and the page has no analytics, no sign-in and no model calls.
- **Update 2026-12-09 (log row 50): hosted.** At the owner's request the explorer runs on Streamlit Community Cloud
  from the public snapshot (https://stage14-voice-explorer.streamlit.app/), deployed by the owner with no secrets.
  The host installs `explorer/requirements.txt` (Streamlit only); `.streamlit/config.toml` turns usage statistics
  off. Still no analytics, no sign-in and no model calls; the page reads the committed files only.

**Tradeoff.**

- The registry is hand-written, so a new result needs a new entry. The check makes a wrong entry fail; it cannot
  make a missing one appear.
- Quotes from the verification log tie the page to the log's wording. Rewording a row breaks a figure, on purpose.
- Streamlit adds about 20 seconds to the CI install. The pip cache keeps it small, and one push per PR keeps runs
  few.

**Result (2026-12-05, laptop).**

- 50 figures, 0 problems. 24 tests, every tab rendered with AppTest.
- 8 new planted bugs, all caught. One survived at first: the forbidden-source test used paths that did not exist,
  so the "missing file" check refused them and the forbidden-path rule was never tested alone. The test now writes
  each forbidden file, holding the right quote, into a temporary folder (verification log row 40).
- The check caught its own author once: a fixture label said "3 runs", and its quote does not hold a 3.
