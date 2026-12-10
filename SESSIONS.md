# Session Plan: Drone Security Analyst Agent

One session = one section below. Start each session fresh and type: **`Start session S<N>.`**
`CLAUDE.md` tells the agent the rest of the protocol. The design is `Drone_Security_Agent_Project_Plan.md` (v2); sessions point to the plan sections they need, so the agent never reads the whole plan.

---

## How sessions work

**At the start, the agent must:**
1. Read the **Current status** block at the top of `workdone.md`.
2. Read **only** its own session section in this file.
3. Read **only** the plan sections listed under "Read first".
4. Check its model (from its system info) against the session's **Model** line. If they differ, stop and say:
   > Recommended for this part: `/model <name>` and `/effort <level>`. Switch now, then say "go".

   It does this before any other work. Effort is never visible to the agent, so it always states the recommended effort.

**During the session, the agent must:**
- When the work reaches a step marked **⇄ switch** in the Model line, pause and give the same recommendation.
- If the same bug survives **2 fix attempts**, recommend `/model opus` + `/effort high` for debugging, then switching back.
- If the conversation gets long (lots of output, many files read) or it notices itself drifting from the session goal, recommend ending the session early (below) and continuing as `S<N> (cont.)` in a new session.

**At the end, the agent must:** when the session's check passes, the user says stop, or the session must end early:
1. Show the check result (real output, PASS or FAIL).
2. Tell the user to commit, with exact commands:
   ```bash
   git add -A && git status --short   # review: no .env, no PDF, no clips_raw
   git commit -m "S<N>: <summary>"
   ```
3. Tell the user to run **`/update-workdone`**, then end the session.

**Global rules for every session:**
- Free APIs and tools only.
- Never weaken a check, a test or a threshold to make it pass. A failing check is reported as FAIL.
- The assignment PDF is confidential: never commit, push or upload it.
- The agent never commits; the user does.
- Write tests first for code (TDD).

## Models and effort: quick guide (Claude Pro)

| Situation | Model | Effort |
|---|---|---|
| Design decisions: agent prompts, tool schemas, generator specs, report narrative | Opus 5.5 | high |
| Debugging that survived 2 attempts | Opus 5.5 | high |
| Logic-heavy code with many edge cases (state machine, rules, re-ID) | Sonnet 5.5 | high |
| Standard implementation with tests, UI, deployment | Sonnet 5.5 | medium |
| Clip searching, file shuffling, data formatting, simple scripts | Sonnet 5.5 | low |
| `/update-workdone` at the end of a session | stay on the current model | low |

Usage tips:
- **Switch models early in a session or start a new one.** A late switch makes the new model re-read the whole conversation, which costs usage.
- Opus uses up Pro limits several times faster. Keep it for S4 design, the S7 layout pass, S8 design, S9, S10 QA, and stuck debugging.
- Point to files instead of pasting long logs. Use `/compact` once if the context grows and the task is nearly done.

## Schedule (deadline: **Fri 11 Dec 2026, 19:30 IST**, hard)

The agent checks the time with `TZ=Asia/Kolkata date` at the start and end of each session. **Time boxes are hard.** If a session runs **30 min** past its box:
1. cut the next item on the plan's §10.1 cut order
2. log the cut in the session summary
3. end the session

Being late is worse than missing a feature.

| ID | Session | Time box (IST) | Model |
|---|---|---|---|
| S0 | Planning (done) | Thu 10 Dec, until 15:45 | Opus high |
| S1 | Foundation: env, schemas, text pipeline, index | Thu 15:45–17:45 | Sonnet medium |
| S2 | Event builder, rules, safety guard | Thu 17:45–19:45 | Sonnet high |
| — | Break · **you:** clip hunt (S3 human part) | Thu 19:45–20:15 | — |
| S4 | Agent core | Thu 20:15–22:30 | Opus high ⇄ Sonnet medium |
| S5 | Skeleton dashboard + **first deploy** | Thu 22:30–23:45 | Sonnet medium (Opus only if deploy breaks twice) |
| S3 | Clips, zones, day manifest (agent part) | Thu 23:45–00:45 (or Fri 08:00–09:00) | Sonnet low → medium |
| S6 | Offline perception + vehicle re-ID | Fri 09:00–11:30 | Sonnet high (Opus if re-ID matches are wrong) |
| S7 | Full dashboard + caches + redeploy | Fri 11:30–13:30 | Opus high (layout, demo story) ⇄ Sonnet medium |
| S8 | Rule compiler, scenario generator (15), eval harness | Fri 13:30–15:00 | Opus high ⇄ Sonnet medium |
| S9 | Report PDF | Fri 15:00–17:00 | Opus high (Sonnet high if Opus limits are hit) |
| S10 | Video script, final QA, SUBMISSION.md | Fri 17:00–18:00 | Opus high |
| — | **You:** record the video in the portal, then submit all 3 links | Fri 18:00–19:00 | — |
| — | Buffer: don't plan work here | Fri 19:00–19:30 | — |

**Cuts made in advance because of the deadline:**
- No property map.
- Search uses FTS5 + the alias map + the agent. Caption embeddings and semantic search are dropped.
- The generated suite is 15 scenarios, not 40.
- The report is 6 pages.

**If Pro usage limits hit mid-session:** switch to Sonnet medium and carry on. Never wait out a limit on Friday.

---

## S1: Foundation (env, schemas, text pipeline, index)

**Read first:** plan §2.3, §4.2, §4.3, §5.2, §5.8, §9 (repo layout).
**Model:** Sonnet 5.5 · medium.

**What and why**
- Build:
  - a `uv` project on **Python 3.12** (the system Python is 3.14, which torch and ultralytics may not support)
  - pydantic models for every §4.2 contract
  - the text parser (regex and alias rules now; LLM fallback as an interface only, wired in S4)
  - the telemetry generator (dock mission plus fault injection)
  - the 8 core scenarios
  - the SQLite index (§4.3 schema, FTS5, queries by time, class, zone and entity)
  - a `sim.run_scenario` CLI that ingests a scenario into a DB
- **Why:** every later session builds on these contracts. Text mode is required by the brief and is the cheapest end-to-end path.
- **Scenario format:** one folder per scenario: `sim/scenarios/<name>/frames.jsonl`, `telemetry.jsonl`, `expected.json` (expected alerts: `rule_id`, `severity`, `ts` ±5 s, `drone_action`). `expected.json` is written now and enforced in S2.

**What excellent looks like**
- Field names match §4.2 exactly, so later sessions never rename anything.
- The parser has **≥25 parametrised tests**, covering synonyms (pickup, F-150, truck), colours, makes, zones, odd phrasing and an empty description.
- The telemetry generator is **deterministic with a seed**. Timestamps increase, battery stays in [0, 100], and `camera_zone` agrees with each scenario's story.
- "Show all truck events" also finds pickup and F150 through the alias map. Results are ordered by time.
- No network calls. `ruff check` is clean. Each module has its own test file.

**Tools:** uv, pydantic v2, sqlite3 (stdlib, FTS5), dateparser, pytest, ruff. **Permission:** you may add small pure-Python libraries when they clearly cut code. Note each one and why in the session summary. Torch and other heavy libraries must not go in the main dependency group.

**The check:** `uv run pytest -q && uv run python scripts/check.py s1` must print `S1 PASS` and exit 0. Create `scripts/check.py` (one function per session, `sN` argument). S1 asserts:
- all 8 scenario folders parse against the schemas
- `normal_day` → temp DB has frames > 0
- an FTS query for "truck" returns ≥ 1 result
- a time-range query returns only rows in range
- telemetry is monotonic and in range

**Where the work goes:** `pyproject.toml`, `uv.lock`, `core/schemas.py`, `core/index.py`, `sim/text_parser.py`, `sim/telemetry_gen.py`, `sim/run_scenario.py`, `sim/scenarios/*/`, `scripts/check.py`, `tests/`. Add the S1 design notes to `report/notes.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** A text scenario goes in and a SQLite database queryable by time and object comes out, built on the exact data contracts every later session depends on.

---

## S2: Event builder, rules, safety guard

**Read first:** plan §4.2 (zone precedence), §5.5, §5.6, §5.9, §5.11 (safety guard and action vocabulary only), §6.4, §7.1, §7.2.
**Model:** Sonnet 5.5 · high (lots of boundary logic). Opus high only if a bug survives 2 attempts.

**What and why**
- Build:
  - `core/zones.py`: polygons and zone precedence
  - `core/events.py`: the per-track state machine, dwell, hysteresis, debounce and grace period
  - `rules/builtin.yaml` plus `core/rules.py`: the 12 rules in §5.9, with dedup, cooldown, escalation and incident grouping
  - `core/safety.py`: safety overrides security
  - template alert and log text with the default drone and human actions
  - the end-to-end path: scenario → events → alerts → DB
- **Why:** alerts are the product. Rules are the deterministic, testable core the LLM sits on top of.

**What excellent looks like**
- Every core scenario raises **exactly** the alerts in its `expected.json`: no extra ones, none missing.
- Boundary tests: dwell 119 s vs 120 s, 21:59:59 vs 22:00:00, cooldown at exactly 5 min, a whitelisted person at night.
- `low_battery_during_track` → `RETURN_TO_DOCK` + `DISPATCH_GUARD`, `overridden_by_safety=true`.
- Output text matches the brief's style: log `"Blue Ford F150 spotted at garage, 12:00."` and alert `"Person loitering at main gate, 00:01."`, checked by a regex test.
- `adversarial_text` doesn't crash and doesn't change any alert.

**Tools:** shapely, PyYAML, pytest, plus everything from S1. **Permission:** you may add libraries if needed; justify each one.

**The check:** `uv run pytest -q && uv run python scripts/check.py s2` → `S2 PASS`. S2 asserts:
- for each of the 8 scenarios, the raised alerts equal `expected.json` (`rule_id`, `severity`, `ts` ±5 s, `drone_action`)
- `normal_day` has 0 HIGH or CRITICAL alerts
- the safety-override case is flagged
- log and alert lines match the brief's format regex

**Where the work goes:** `core/zones.py`, `core/events.py`, `core/rules.py`, `core/safety.py`, `rules/builtin.yaml`, `tests/`, `scripts/check.py`. Add rule-design notes to `report/notes.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** Every text scenario produces exactly the right alerts, each with a reason and drone and human actions, and safety always overrides security.

---

## S3: Clips, zones, day manifest

**Read first:** plan §2.1 (the clip checklist), §2.2, §5.0, §5.5.
**Model:** Sonnet 5.5 · low for searching and downloading ⇄ **switch** to medium for the zone and manifest scripts.
**Your part (start on Day 1, between sessions):** browse Pexels, Pixabay and Mixkit with the §2.1 checklist. Save candidate URLs in `data/clips_raw/CANDIDATES.md`.

**What and why**
- Pick the final 3–5 clips and download them to `data/clips_raw/`.
- Record each clip's source URL and licence in `data/SOURCES.md`.
- Build `scripts/probe_clips.py`: duration, fps, resolution, and a **global-motion score** that confirms the camera is static.
- Build zone drawing that works on WSL with no GUI:
  1. save the first frame with a pixel grid
  2. the agent views the image and proposes polygons
  3. render an overlay PNG for you to confirm
- Write `data/zones/<clip>.json` and `data/day_manifest.yaml`. Include the disclosed replayed segment and the similar-colour different vehicle (§2.2).
- **Why:** video mode (the main demo) can only be as good as these clips. Fixing them now avoids rework in S6.

**What excellent looks like**
- Every clip passes the checklist, and the motion score is below the threshold.
- At least one person stays ≥ 60 s, and there's at least one dusk or night clip, or the gap is written down honestly.
- The overlay PNGs show zones you can read at a glance, ready to drop into the report.
- The manifest tells a believable property day (morning, afternoon, evening, dusk).
- Source URLs and licences are recorded for every clip.

**Tools:** WebSearch / the web-fetch agent for stock sites; curl for downloads into their own directory (untrusted files); opencv-python-headless; Pillow; PyYAML. **Permission:** you may look for other free sources (e.g. VIRAT, Okutama) if the stock sites fall short; say why.

**The check:** `uv run python scripts/check.py s3` → `S3 PASS`. S3 asserts:
- the manifest validates
- every clip file exists
- every segment range fits inside its clip's duration
- every zone polygon is valid and inside the frame
- every motion score is under the threshold
- `SOURCES.md` has a URL for every clip
- an overlay PNG exists for every zone file

**Where the work goes:** `data/clips_raw/` (gitignored), `data/SOURCES.md`, `data/zones/`, `data/day_manifest.yaml`, `data/overlays/`, `scripts/probe_clips.py`, `scripts/zones_tool.py`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** A validated, documented set of static-camera clips, zone maps and a day manifest that tells a believable property day.

---

## S4: Agent core

**Read first:** plan §3 (LLM rows), §5.8 (search), §5.11, §6.5, §7.3 (Q&A grounding).
**Model:** Opus 5.5 · high for the design: tool schemas, system prompts, the triage JSON contract, how untrusted data is wrapped. These get written into `agent/prompts.py` and `agent/tools.py` first. ⇄ **switch** to Sonnet 5.5 · medium for the implementation and tests.
**Your part:** create free API keys at Google AI Studio (Gemini) and the Groq console. Put them in `.env` as `GEMINI_API_KEY=` and `GROQ_API_KEY=`. Don't paste the keys into chat.

**What and why**
- Build:
  - `agent/providers.py`: Gemini → Groq → template chain, with retry/backoff, a per-session request cap, and a response cache keyed by a prompt hash
  - `agent/tools.py`: the read-only tools from §5.11, plus `get_drone_state`
  - `agent/loop.py`: the tool-calling loop, capped at 5 calls
  - Q&A with frame-ID citations
  - triage → pydantic `{severity, reason, drone_action, human_action, evidence, confidence}` → safety guard
  - the one-sentence video summary and the shift report
  - the text parser's LLM fallback, wired in
- **Why:** this is what "agentic" means in the brief. It covers correctness (25%) and reasoning across the whole video (25%).

**What excellent looks like**
- Every factual answer cites existing frame IDs and timestamps. A question about an absent object returns "no evidence".
- Actions always come from the vocabulary. The safety guard is applied after the LLM.
- Captions are wrapped as untrusted data, and `adversarial_text` can't change the agent's actions.
- With no API keys the app still works in template mode and shows a "degraded" flag.
- Before writing any code, the session checks the current Gemini and Groq model names, SDK (`google-genai`) usage and free-tier limits on the web.

**Tools:** google-genai, groq (SDK or OpenAI-compatible endpoint), pydantic, pytest with a **fake provider**. **Permission:** you may search the web for current SDK docs and limits, and pick LangGraph only if the custom loop clearly can't do something. Justify it either way.

**The check:** `uv run pytest -q && uv run python scripts/check.py s4` → `S4 PASS`. S4 asserts:
- Mocked tests pass.
- With no keys, the `night_intrusion` triage still produces template alerts with `source=rule`.
- With the keys live:
  - each of 6 fixed questions on the `night_intrusion` DB cites ≥ 1 existing frame ID
  - "Was there a red bus?" → no evidence
  - triage on `low_battery_during_track` returns allowed actions with the safety override applied
  - total live requests ≤ 30
- If no key is present, the check prints `S4 FAIL (no API key)`. It never skips silently.

**Where the work goes:** `agent/`, `tests/`, `scripts/check.py`, `.env` (gitignored). Add prompt design notes to `report/notes.md` and the prompts that worked or failed to `PROMPTS.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** An agent that answers questions and triages alerts using only evidence from its tools, cites its sources, and never makes a drone safety decision on its own.

---

## S5: Skeleton dashboard + first deploy

**Read first:** plan §5.12 (pages 3, 4, 6), §6.7, §9.
**Model:** Sonnet 5.5 · medium. Use Opus only if deployment breaks twice.
**Your part:** create a free Hugging Face account and a **public** Space. Use the Streamlit SDK if offered, otherwise the Docker template. Run `! hf auth login` in the prompt. Add the API keys as Space secrets.

**What and why**
- Build a Streamlit app with Home/About, Scenario runner (pick a core scenario → run → logs and alerts tables) and Ask the agent (basic chat).
- Generate a slim `requirements.txt` with `uv export` (no torch or ultralytics).
- Push to the Space without the PDF, `.env` or raw clips.
- **Why:** the live link is one of only three things graded. Deploying on Day 1 surfaces hosting problems while there's still time to fix them.

**What excellent looks like**
- The app cold-starts in under about 60 s.
- The scenario runner works for all 8 scenarios.
- Chat shows its tool calls in an expander.
- A degraded-mode badge appears when the keys are missing.
- Nothing confidential is in the Space repo: verify with `git ls-files` on the Space remote.

**Tools:** streamlit, `streamlit.testing.v1.AppTest`, huggingface_hub / `hf` CLI, git. **Permission:** if HF Spaces blocks you, switch to Streamlit Community Cloud and say why.

**The check:** `uv run pytest -q && uv run python scripts/check.py s5` → `S5 PASS`. S5 asserts:
- AppTest runs every page with no exception
- `requirements.txt` contains no torch or ultralytics
- `curl -sfI <space-url>` returns 200
- the Space file list has no PDF and no `.env`

**Human check:** open the link in an incognito window, run one scenario and ask one question. Report the result to the agent, which writes it down.

**Where the work goes:** `app/`, `requirements.txt`, `README.md` (the Space card), `scripts/check.py`. Put the Space URL in `workdone.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** A public, working link exists by the end of Day 1, so everything after this is improvement, not risk.

---

## S6: Offline perception + vehicle re-ID

**Read first:** plan §5.0, §5.1, §5.3–§5.7, §6.1, §6.3.
**Model:** Sonnet 5.5 · high. Opus medium is optional for the τ (re-ID threshold) sweep analysis. Switch to Opus if re-ID gives wrong matches.

**What and why**
- Build `perception/run_offline.py`, which reads the manifest and runs, for each segment:
  - YOLO11n + ByteTrack at 5 fps (tracker reset per segment), class majority vote, debounce
  - zones with hysteresis, and best-crop selection
  - Gemini captions and attributes, **batched and cached on disk** so reruns never spend quota again
  - CLIP embeddings for vehicle crops
- Re-ID follows §5.7. Run a τ sweep and save it to `eval/results/reid_sweep.json`.
- The script writes `data/property.db`, thumbnails and annotated **H.264** clips (encoded with `imageio-ffmpeg`, since there's no system ffmpeg).
- Heavy libraries go in a uv group `perception`, so deploys stay slim.
- **Why:** real video is what makes the demo convincing, and re-ID is what makes "entered twice today" true.

**What excellent looks like**
- Reruns produce the same result (idempotent).
- The replayed vehicle merges into **one** entity with visits ≥ 2, and the similar-colour vehicle stays a **separate** entity.
- τ is chosen with a written reason.
- The replay disclosure is stored in the segment metadata.
- Processing time and Gemini request counts are logged for the report.
- Captions read like a security analyst wrote them, not like generic alt-text.

**Tools:** ultralytics, torch (CPU is fine), open-clip-torch, opencv-python-headless, imageio-ffmpeg, google-genai. **Permission:** you may switch to Florence-2 or Moondream locally if the Gemini quota runs out. Note it.

**The check:** `uv run pytest -q && uv run python scripts/check.py s6` → `S6 PASS`. S6 asserts:
- DB frames > 0, and ≥ 90% of indexed frames have captions or heartbeat-linked captions
- every timestamp falls inside its manifest window
- the replayed vehicle entity has visits ≥ 2
- the similar-colour vehicle has a distinct entity
- every indexed frame has a thumbnail
- the annotated clips are H.264
- `reid_sweep.json` exists

**Where the work goes:** `perception/`, `data/property.db`, `data/thumbs/`, `data/clips_annotated/`, `eval/results/reid_sweep.json`. Add perception notes and numbers to `report/notes.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** Real drone footage becomes an indexed, captioned property day in which the same vehicle is recognised across visits and different vehicles are not confused.

---

## S7: Full dashboard + caches + redeploy

**Read first:** plan §5.12, §4.1, §6.5 (caching rows), §6.7.
**Model:** Opus 5.5 · high for a short pass on the layout and the demo story ⇄ **switch** to Sonnet 5.5 · medium to build. Load the `dataviz` skill before building any chart.

**What and why**
- Build all the pages in §5.12:
  - the simulated-day replay with a property clock
  - the alert feed with action chips and the safety badge
  - the telemetry strip
  - timeline and index with keyword search (FTS5 + aliases; plain-English questions go through the agent), and an entity tab
  - chat with suggested questions
  - a scenario runner that also accepts a pasted scenario (validated)
  - About and evaluation
- Precompute and cache the video summary, the answers to the suggested questions, and the day's triage. Redeploy.
- **Why:** evaluators judge mainly through this UI. "Easy to read and navigate" is a named bonus.

**What excellent looks like**
- A first-time visitor understands the app within 30 s: a clear home page and a "start here" path.
- Alerts read like the brief's examples.
- Clicking a thumbnail shows its caption, detections and telemetry.
- Cached answers make the suggested questions instant.
- The app still works with the keys removed.
- Every page is screenshotted for the report.

**Tools:** streamlit, plotly or pydeck for the map (tier 3, cut first), AppTest. **Permission:** you may add a Streamlit component if it clearly improves readability.

**The check:** `uv run pytest -q && uv run python scripts/check.py s7` → `S7 PASS`. S7 asserts:
- AppTest runs every page with and without the API key env vars, with no exception
- the cache covers every suggested question
- the deployed URL returns 200
- `requirements.txt` has no torch

**Human check:** an incognito walkthrough of every page. Tell the agent what felt confusing.

**Where the work goes:** `app/`, `data/cache/`, `report/screenshots/`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** A deployed dashboard where an evaluator can watch the day unfold, search it, question the agent and test it with their own input.

---

## S8: Rule compiler, scenario generator, eval harness

**Read first:** plan §2.4, §5.10, §7.3, §10.1 (cut order).
**Model:** Opus 5.5 · high to design the generator's incident spec, the LLM description prompt, and the rule-compiler prompt plus schema ⇄ **switch** to Sonnet 5.5 · medium for the harness, the Rules page and tests.

**What and why**
- Build:
  - `rules/compiler.py`: plain English → `Rule` → pydantic validation → shown back in plain words → back-test → enable for this session only
  - the Rules page
  - `sim/generator.py`: a programmatic incident spec, with the LLM writing only the descriptions, and a validator that rejects files whose facts drifted
  - 15 generated scenarios (go to 40 only if the session is ahead of its time box)
  - `eval/harness.py` → `eval/results/metrics.json` plus a markdown table
- **Why:** this is the innovation (30%) plus "how you reasoned about whether it works". It also covers the brief's "use AI to generate a component".

**What excellent looks like**
- Ground truth never comes from the LLM.
- Hand-read 10 generated files and write down what you found.
- The metrics cover: alert precision and recall (rules only, and with triage), Q&A grounding, the "no evidence" rate on absent objects, action appropriateness, rule-compiler accuracy, latency and request counts.
- Failures are analysed, not hidden: each miss is classified (parser, rule, re-ID, LLM).

**Tools:** google-genai, pydantic, pytest. **Permission:** you may add a small stats or plotting library for the report charts.

**The check:** `uv run pytest -q && uv run python scripts/check.py s8` → `S8 PASS`. S8 asserts:
- every generated scenario passes the validator
- the harness exits 0 and writes `metrics.json` with all fields
- rule-only alert precision ≥ 0.90 and recall ≥ 0.90
- "no evidence" rate on absent-object questions ≥ 0.80
- rule-compiler accuracy ≥ 0.80

If a target is missed, the check FAILS. Fix real bugs; **never edit labels or thresholds to pass**.

**Where the work goes:** `rules/compiler.py`, `sim/generator.py`, `sim/generated/`, `eval/`, `app/` (Rules page), redeploy. Add the metrics table and failure analysis to `report/notes.md`, and the generator prompts to `PROMPTS.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** Measured evidence, on inputs we didn't hand-write, that the agent raises the right alerts, answers truthfully, and turns an owner's plain-English rule into a correct one.

---

## S9: Report PDF

**Read first:** plan §11, §0.1, `report/notes.md`, `eval/results/metrics.json`, `PROMPTS.md`, `workdone.md` (the whole log), `report/screenshots/`.
**Model:** Opus 5.5 · high (writing quality is 20% of the grade and carries the 30% innovation story).

**What and why**
- Write `report/report.md` following §11, with:
  - an architecture diagram
  - data assumptions stated honestly
  - tool choices with the reasons
  - the results tables from `metrics.json`
  - example alerts, captions and agent transcripts
  - specific AI-usage stories (prompt → output → what you changed)
  - what was new to you
  - next steps
- Export it to `report/report.pdf`.
- **Why:** "The report carries as much weight as the build."

**What excellent looks like**
- About 6 pages, written like an engineering document.
- Every claim is backed by a number, a screenshot or a transcript.
- Decisions are shown as trade-offs ("we chose X over Y because…").
- At least 3 concrete stories of AI being wrong and corrected.
- The deployed link sits on page 1.

**Tools:** no pandoc on the machine, so choose and justify one of:
- the `anthropic-skills:pdf` skill
- markdown → HTML → PDF with a Python library
- Google Docs via the Drive connector, exported to PDF

Mermaid diagrams are rendered to PNG. **Permission:** pick whichever route works fastest on WSL, and say why.

**The check:** `uv run python scripts/check.py s9` → `S9 PASS`. S9 asserts:
- the PDF exists with 5–8 pages
- all §11 section headings appear in the extracted text
- every metric quoted in the Results section equals `metrics.json`
- every referenced image exists
- the Space URL is present

**Where the work goes:** `report/report.md`, `report/report.pdf`, `report/figures/`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** A short, evidence-backed PDF that lets an evaluator understand what was built, why, how well it works, and how you worked with AI.

---

## S10: Video prep, final QA, submission

**Read first:** plan §12, `report/report.md` (summary sections), the Current status in `workdone.md`.
**Model:** Opus 5.5 · high: use the live app like a sceptical evaluator.
**Your part:** record the 5-minute voiced walkthrough **in the assignment portal**, then submit all three links.

**What and why**
- Write `report/video_script.md`, timed to §12: 80% demo, 20% process, including your first prompt from `PROMPTS.md`.
- Write a click-by-click demo checklist.
- Do final QA on the deployed app: cold start, every page, degraded mode.
- Write `SUBMISSION.md` with the 3 links.
- Set a reminder to open the Space daily during the review window.
- **Why:** a video without voiceover is rejected outright, and a broken link at review time wastes everything else.

**What excellent looks like**
- The script fits 5 minutes at a natural pace (600–750 words).
- Every demo step has been rehearsed against the live app.
- The process part shows real prompts and one AI mistake that was caught.
- All three links open in incognito.

**Tools:** the browser (you), curl. **Permission:** none beyond these.

**The check:** `uv run python scripts/check.py s10` → `S10 PASS`. S10 asserts:
- the script word count is 600–750
- the deployed URL returns 200
- `report/report.pdf` exists
- `SUBMISSION.md` has 3 `https://` links

The check correctly FAILS until the video link is added.

**Where the work goes:** `report/video_script.md`, `report/demo_checklist.md`, `SUBMISSION.md`.

**End:** show the check result → commit commands → `/update-workdone` → end the session.

**Goal:** All three deliverables are submitted, public, and verified working.
