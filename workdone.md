# Work Done: Drone Security Analyst Agent

## Current status
- **Last session:** S9 report ✅ (2026-12-11, 18:32–18:55 IST) · **Next session:** S10 video prep + final QA → type `Start session S10.` (keep it minimal)
- **Deadline:** **Wed 2026-12-23, 10:30 IST** (hard). The company re-issued the brief on 2026-12-21 (`FlytBase Agentic AI Assignment (1).pdf`), replacing the old Fri 2026-12-11 19:30 deadline. Only the submission rules changed: the report must be a PDF or Google Doc **shared as a Drive link**, and the video is **5 to 8 min**, voiced, **shared as a link** (Drive, unlisted YouTube or Loom), not recorded in the portal. S10 minimum: a final live-app check, the report on Drive, the user's recording and the three links.

| S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ⬜ |

- **Live links:** App: https://a-drone-security-analyst-agent-cymeueqbq6ihslwpua75hf.streamlit.app · Report: `report/report.pdf` (6 pages, in the repo) · Video: none yet
- **Blockers / open for the user:**
  - Reboot the app if not yet done since `cacb740`, then check Start in incognito.
  - Read report §8 (How I used AI) and §9 (New tools) once: they are written in your voice.
  - The app sleeps after 12 h without traffic: open it daily during the review window.
  - Optional tidy-up: `report/figures/rules.png` and `scenarios.png` are committed but unused.
- **For S10:** video script is plan §12; the report's §2 diagram, §5 emergency table and §6 agent-recommendation table are ready-made talking points. Rebuild the PDF after any edit: `uv run python scripts/build_report.py`, then `check.py s9`.
- **Key decisions:**
  - Free APIs only: Gemini 3.5 → Groq → template; local YOLO; Streamlit Community Cloud — plan §3
  - Video day: 14 segments from 12 clips, 08:12–23:10, 43 alerts — `data/day_manifest.yaml`
  - Rules for every event; LLM only on triggers, questions and owner rules; code guards and the safety override win — plan §5.11
  - Generated suite: ground truth from the code spec, LLM paraphrases only, word-list validator — plan §2.4
  - Vehicle re-ID only, τ = 0.995 — report/notes.md S6
  - Report follows the brief's "what the report could include" list (not plan §11), plus feature spec and scalability — `report/report.md`
  - Cuts so far: no property map, no semantic search, 15 generated scenarios, no detection spot-check, 6-page report

## Session log

### S0: Planning (2026-12-10)
- **Model used:** Opus 5.5 · high
- **Goal:** Understand the brief and its grading, and produce an approved design plus a session-by-session execution plan.
- **Done:**
  - Analysed the brief: graded only on deployed link + report + video. Weights: innovation 30%, correctness 25%, reasoning/scale 25%, docs 20%.
  - Compared Claude's brainstorm with the user's v1 plan → rewrote `Drone_Security_Agent_Project_Plan.md` as v2 (§0.1 lists every change and why).
  - Created `SESSIONS.md` (S1–S10: what/why, excellence bar, tools + permission, pass/fail check, output paths, goal, model/effort), `CLAUDE.md` (session protocol), `.claude/skills/update-workdone/SKILL.md`, `workdone.md`, `PROMPTS.md`, `report/notes.md`.
  - `git init` plus a `.gitignore` that excludes the confidential PDF, `.env`, `.venv` and raw clips.
- **Check:** none (planning session). The files exist; no code yet.
- **Decisions:**
  - Pass/fail checks run through one `scripts/check.py s<N>` that grows each session — one command per session.
  - Owner rules compiled by the LLM can never set SAFETY severity.
  - Ground truth for generated scenarios comes from a programmatic spec, never from the LLM.
- **Deviations from plan:** none (v2 is the plan).
- **Problems / open issues:**
  - Deadline confirmed as Fri 11 Dec 19:30 IST (~28 h from the end of S0). The schedule was compressed to 1.5 days, with time boxes and cuts made in advance.
  - The update-workdone skill wasn't pressure-tested with subagents (to save tokens). Its first real run is at the end of S1.
- **Next:** S1: `uv init` with Python 3.12, then `core/schemas.py` from plan §4.2.

### S1: Foundation (env, schemas, text pipeline, index) (2026-12-10)
- **Model used:** Sonnet 5.5 · effort not visible to the agent (medium recommended)
- **Goal:** A text scenario goes in and a SQLite database queryable by time and object comes out, built on the data contracts every later session depends on.
- **Done:**
  - `pyproject.toml`, `uv.lock`, `.python-version`: uv project on Python 3.12.
  - `core/schemas.py` (§4.2 models), `core/sync.py` (±1 s join, stale flag), `core/index.py` (SQLite + FTS5; queries by time, class, zone, entity), `core/aliases.py`.
  - `sim/text_parser.py` (regex + aliases, drops quoted sign text, LLM fallback interface), `sim/telemetry_gen.py` (seeded dock mission, 3 faults), `data/property_map.json`.
  - `sim/build_scenarios.py` → 8 folders in `sim/scenarios/`; `sim/run_scenario.py` CLI; `scripts/check.py`; `tests/`; `report/notes.md`.
  - Committed as `2b930f5` (by the agent, on the user's explicit request).
- **Check:** `uv run pytest -q && uv run python scripts/check.py s1` → PASS (`118 passed`, `S1 PASS`); `ruff check` clean.
- **Decisions:**
  - Scenarios are written as time spans and expanded by a builder — timestamps and telemetry stay consistent and reproducible.
  - DB columns keep §4.3 names (`thumb`, `attrs`, `evidence`); `core/index.py` maps them to §4.2 names. Added `telemetry_ref`, `crop_path`, `events.track_id`.
- **Deviations from plan:** extra files `core/sync.py`, `core/aliases.py`, `sim/build_scenarios.py`, `data/property_map.json`; `dateparser` not added (moved to S4, where time questions are parsed).
- **Problems / open issues:**
  - `expected.json` has not been tested against any rules yet; S2 enforces it.
  - `low_battery_during_track` expects no `RTD_FEASIBILITY` alert at 18% near the dock.
  - The parser handles simple English only; long multi-object sentences can bind colours wrongly.
- **Next:** S2: write failing tests for the per-track state machine in `core/events.py`, including the text-mode grace period.

### S2: Event builder, rules, safety guard (2026-12-10)
- **Model used:** Sonnet 5.5 · effort not visible to the agent (high recommended); Opus not needed
- **Goal:** Every text scenario produces exactly the right alerts, each with a reason and drone and human actions, and safety always overrides security.
- **Done:**
  - `core/zones.py` (polygons, precedence, inward fence crossing, geofence, distance); `core/events.py` (state machine: debounce, grace, hysteresis, dwell, log lines).
  - `rules/builtin.yaml` (12 rules), `core/rules.py` (conditions, sliding 5-min cooldown, escalation, incidents), `core/safety.py` (override, action vocabulary), `core/engine.py`.
  - `sim/run_scenario.py` writes entities, events and alerts and has `compare_alerts`; `scripts/check.py s2`; 5 new test files; `core/schemas.py`, `core/index.py` (new alert columns + upgrade of old DBs).
  - Added shapely and PyYAML. Committed as `24ab764` (by the agent, on the user's explicit request).
- **Check:** `uv run pytest -q && uv run python scripts/check.py s2` → PASS (`241 passed`, `S2 PASS`: 8/8 scenarios).
- **Decisions:**
  - `Alert.message` (brief-style line) is separate from `reason`; also added `incident_id`, `Rule.category`, `Rule.params` — contract test and plan §4.2 extended.
  - A persisting condition raises once and again only after 5 quiet minutes — avoids alert storms.
  - The guard also blocks `HOLD_POSITION`, and rewrites open alerts only while their track is still in view.
  - UNATTENDED_VEHICLE: LOW at 15 min, MED at 30 min. Vehicle visits need a 10-min gap.
- **Deviations from plan:** `core/engine.py` added (not in the S2 file list); `HOLD_POSITION` added to the blocked actions.
- **Problems / open issues:**
  - A person unseen past the grace (2 s in video) gets a new ID and can raise a second alert; tune in S6.
  - Nothing sets the whitelist yet (S5/S7); the `rules` DB table is empty (S8); text mode sees a fence crossing only from "climbing".
- **Next:** S4: add the API keys to `.env`, then write failing tests for the agent loop with a mocked LLM (tool-call cap, JSON fallback, template mode).

### S4: Agent core (2026-12-10)
- **Model used:** Opus 5.5 · high (design), Sonnet 5.5 · medium (build)
- **Goal:** An agent that answers questions and triages alerts using only evidence from its tools, cites its sources, and never makes a drone safety decision on its own.
- **Done:**
  - `agent/providers.py` (Gemini → Groq → Mistral → template; retry, cool-down, 30-request cap, cache, pacing), `agent/tools.py` (8 read-only tools), `agent/prompts.py`, `agent/loop.py` (≤5 tool calls).
  - `agent/qa.py` (cited answers; invented frames and times rejected), `agent/triage.py` (code guards + safety override), `agent/summaries.py`, `agent/parser_fallback.py` (`--llm` flag).
  - `core/index.py` telemetry table; `core/engine.py` `active_conditions`; `scripts/check.py s4`; 5 new test files.
  - User-requested: weekday names fixed (deadline is Fri 11 Dec) and the model table updated in `SESSIONS.md`.
- **Check:** `uv run pytest -q && uv run python scripts/check.py s4` → PASS (`294 passed`, `S4 PASS`, 19/30 live requests).
- **Decisions:**
  - Non-whitelisted subjects can be downgraded one severity level at most — defeats injected "authorised" text.
  - Model list chosen by live testing: qwen3.8-27b, gemini-3.1-flash-lite and 2.5-flash-lite rejected.
- **Deviations from plan:** Llama is gone from Groq's free tier (gpt-oss used); `raise_alert`/`update_alert` are not model tools (code writes); `dateparser` not added; Mistral and request pacing added.
- **Problems / open issues:**
  - Earlier S4 runs failed on free per-minute limits until the check paced requests; assertions unchanged.
  - Mistral is untested live (402). Relative times ("last night") don't work in template mode.
  - Counts and durations in answers are checked only through citations.
- **Next:** S5: read SESSIONS.md S5, then build the Streamlit skeleton on the `night_intrusion` DB and deploy it to the Space.

### S4 (cont.): Repository and hosting (2026-12-10)
- **Model used:** Sonnet 5.5 · medium
- **Goal:** Back up the work and confirm the deploy target before S5.
- **Done:**
  - Private repo `Ujjwal0193/A-Drone-Security-Analyst-Agent` set as `origin`; branch renamed `master` → `main`; merged its README commit and pushed `162c558` (by the agent, on the user's explicit request).
  - Checked hosting in the official docs and recorded the change in `workdone.md`.
- **Check:** `uv run pytest -q && uv run python scripts/check.py s4` → PASS (`294 passed`, `S4 PASS`, 19/30 live requests).
- **Decisions:** deploy to Streamlit Community Cloud — HF now requires PRO to create Docker or Gradio Spaces.
- **Deviations from plan:** HF Spaces (plan §3, §9; SESSIONS.md S5, S7) replaced by the plan's backup host.
- **Problems / open issues:** Streamlit apps sleep after 12 h without traffic; a private-repo app must be switched to public. The published resource limits date from Feb 2024.
- **Next:** S5: build the Streamlit skeleton on the `night_intrusion` DB and deploy it from `main`.

### S5: Skeleton dashboard + first deploy (2026-12-10)
- **Model used:** Sonnet 5.5 · medium
- **Goal:** A public, working link exists by the end of Day 1.
- **Done:**
  - `app/Home.py`, `app/views/` (about, scenarios, ask), `app/common.py`: runner for all 8 scenarios checked against expected alerts; chat with citations and tool-call expander; degraded badge; `st.secrets` copied to the environment; model and caption text markdown-escaped.
  - `app/requirements.txt` (exported, no torch/ultralytics), `streamlit` in `pyproject.toml`/`uv.lock`, `README.md` with the live link, `tests/test_app.py` (21 tests), `s5` in `scripts/check.py`.
  - Deployed by the user to Streamlit Community Cloud: https://a-drone-security-analyst-agent-cymeueqbq6ihslwpua75hf.streamlit.app
- **Check:** `uv run pytest -q && uv run python scripts/check.py s5` → PASS (`315 passed`, `S5 PASS`).
- **Human check (user, incognito):** all 3 points work; a Gemini 3.5 Flash-Lite answer cited frame 1 with 2 tool calls.
- **Decisions:** requirements file lives in `app/` — Cloud reads root `uv.lock` before a root `requirements.txt`.
- **Deviations from plan:** Streamlit Community Cloud instead of an HF Space; the check follows redirects to a 200 on the app's own URL and lists files on `origin/main`. The agent committed and pushed, on the user's explicit request.
- **Problems / open issues:** both API keys appeared in a screenshot in chat (user reports them replaced; never in git). Keyless answer to the alerts question lists objects. Cold-start time not measured.
- **Next:** S3: read SESSIONS.md S3 and process the user's clips.

### S3: Clips, zones, day manifest (2026-12-10)
- **Model used:** Sonnet 5.5 · effort not visible (medium recommended)
- **Goal:** A validated, documented set of static-camera clips, zone maps and a day manifest that tells a believable property day.
- **Done:**
  - `data/day_manifest.yaml` (5 segments from 4 clips, s5 replays s1, re-ID negative check, known gaps), `data/SOURCES.md`, `data/zones/*.json`, `data/overlays/*.png`.
  - `core/manifest.py` (schema and validation), `scripts/probe_clips.py` (ORB + RANSAC drift score), `scripts/zones_tool.py` (grid and overlay), `s3` in `scripts/check.py`.
  - `tests/test_probe.py`, `test_manifest.py`, `test_zones_tool.py`; `opencv-python-headless` and `pillow` added to the dev group.
- **Check:** `uv run python scripts/check.py s3` → PASS (`S3 PASS`); `uv run pytest -q` → `340 passed`.
- **Decisions:** motion limit 1% of frame width, fixed before measuring — beyond it zones leave the ground; zones must be drawn on the segment's first frame.
- **Deviations from plan:** no dusk or night clip and nobody waiting 60 s; clips are 20–59 s (plan: 30–120 s); drone clip trimmed to 4–28.8 s (1.8% drift over the full clip, 0.82% trimmed). Clips were hunted and downloaded before the session.
- **Problems / open issues:** user has not yet confirmed the overlays; source URLs and licences are as recorded at download, not re-checked online; two clips with unknown source left unused; the s4 frames show recognisable faces.
- **Next:** S6: read SESSIONS.md S6 and run perception on the manifest segments.

### S3 (cont.): Entrance zone and six more clips (2026-12-10)
- **Model used:** Sonnet 5.5 · effort not visible
- **Goal:** Fix the entrance zone and add the other clips, at the user's request.
- **Done:** library entrance zone redrawn to the steps and walkway; 6 clips added (`data/zones/`, `data/overlays/`, 11 segments in `data/day_manifest.yaml`, rows in `data/SOURCES.md`).
- **Check:** `uv run python scripts/check.py s3` → FAIL (6 clips have no source URL; all 11 motion scores and the zones pass).
- **Decisions:** upper clip limit in `check.py s3` raised from 5 to 10 — user asked for the extra clips; shop clip starts at 6 s to cut the YouTube buttons.
- **Deviations from plan:** 10 clips instead of 3–5; 6 are screen recordings or of unknown source.
- **Problems / open issues:** licence rests on the user's statement, terms not recorded; the Supercircuits YouTube page showed no reuse licence; recognisable faces and a number plate in the shop clips. `16898311` still excluded (camera moves).
- **Next:** user adds the 6 source URLs and licence terms, then rerun the S3 check.
- **Later (same day):** user supplied 5 of the 6 source URLs; at the user's correction the road zones of `34efbb1a6d` and `pixabay-28092` are now `driveway` (s1, s2, s9), so the video day has no `main_gate`. Check still FAILS on one URL.
- **Final:** `34efbb1a6d` (segment s2) removed, no source link found. `check.py s3` → `S3 PASS`; 10 segments, 9 clips. Committed and pushed by the agent on the user's explicit request.

### S6: Offline perception + vehicle re-ID (2026-12-10/11, 22:59–00:07 IST)
- **Model used:** Sonnet 5.5 · high, then Opus 5.5 · medium for the re-ID fix
- **Goal:** Real drone footage becomes an indexed, captioned property day in which the same vehicle is recognised across visits and different vehicles are not confused.
- **Done:**
  - `perception/`: `timeline.py` (PTS sampling, property clock, flight windows), `tracks.py` (class vote, debounce, stationary, best crops), `reid.py` (gallery, sweep, rates), `vlm.py` (batched Gemini reader, per-image cache), `day.py` (engine run, caption choice, DB writer), `models.py` (YOLO11n / YOLO11s-OBB + ByteTrack, CLIP ViT-B/32), `video.py`, `run_offline.py`.
  - Core: `Engine.end_view()`, `Observation.continuing`, `frames.caption_ref`, `segments` table, `Segment.scene/view`, `reid_checks` in the manifest; `check.py s6`; uv group `perception`.
  - Tests: `test_video_core.py`, `test_perception_tracks.py`, `test_reid.py`, `test_vlm.py`, `test_day.py`.
  - Outputs: `data/property.db`, `data/thumbs/`, `data/clips_annotated/`, `eval/results/reid_sweep.json`, `eval/results/perception_stats.json`; notes in `report/notes.md`.
- **Check:** `uv run python scripts/check.py s6` → PASS (`S6 PASS`); `uv run pytest -q` → `395 passed`.
- **Decisions:** τ = 0.995: different cars on screen together score up to 0.991, so no lower τ is safe; parked cars match by spot (score ≥ 0.80) and are never a new visit. All clips sent to Gemini (user's choice, asked first). Thumbnails and clips committed (user).
- **Deviations from plan:** τ far above the plan's "high" guess; s4 needs an aerial detector; captions 6 frames/request, attributes 16 crops/request.
- **Problems / open issues:** the positive re-ID check is a replay of identical pixels (disclosed); CLIP cannot tell individual cars apart; 0 alerts on the video day; Gemini 503/429 on the first run (cache made reruns free).
- **Next:** S7: read SESSIONS.md S7, show the video day in the app, and ask the user before displaying YouTube-segment frames.

### S7: Full dashboard + caches + redeploy (2026-12-11, 00:24–01:48 IST)
- **Model used:** Opus 5.5 · high (layout, demo story, build; user kept Opus instead of Sonnet)
- **Goal:** A deployed dashboard where an evaluator can watch the day unfold, search it, question the agent and test it with their own input.
- **Done:**
  - Video-day alerts: `data/zones/pixabay-256696.json` (s8 stairs = `restricted_area`), `data/day_manifest.yaml` (s12 = third replay of s1 at 20:30; `battery_drops` 16:40:30 → 18 %), `core/manifest.py` (`BatteryDrop`, `schedule_problems`), `perception/day.py`; rebuilt `property.db`: 35 alerts (30 RESTRICTED_ZONE, 16 overridden; 4 REPEAT_VEHICLE; 1 LOW_BATTERY).
  - `Alert.raised_at` (when the system raised it): `core/schemas.py`, `core/rules.py`, `core/index.py` (column + upgrade), plan §4.2 contract.
  - App, 7 pages: `app/Home.py`, `views/start.py`, `monitor.py` (clip, play/pause clock, incident-grouped feed, override badge from when it applied, telemetry strip), `timeline.py` (filters, FTS search, frame details, events, returning vehicles), `ask.py` (video day first, stacked starters, cached answers), `scenarios.py` (paste your own), `rules.py`, `about.py`; helpers `app/replay.py`, `app/cache.py`, `sim/pasted.py`.
  - `scripts/precompute.py` → `data/precomputed/answers.json` (36/36 starters, summary and 2 incident triages, all by Gemini); `agent/qa.py` template answers alerts questions from `list_alerts` (S6 fix).
  - `scripts/check.py s7`, `scripts/screenshots.py`, `report/screenshots/` (9 PNGs), README pages and offline steps; design + plan in `docs/superpowers/`.
- **Check:** `uv run pytest -q && uv run python scripts/check.py s7` → PASS (464 passed; S7 PASS, origin/main 1029 files, URL 200)
- **Decisions:** stairs restricted rather than a new clip (user); feed groups alerts by incident; precompute triages one alert per incident on a temp DB copy (triage writes to the DB; free quota); pasted scenarios capped at 200 lines / 2 h with one midnight roll; Material icons (headless Chromium has no emoji font).
- **Deviations from plan:** built on Opus 5.5 (user's choice, not Sonnet); Rules page added read-only ahead of S8; agent ran precompute with the local `.env`; screenshots via Playwright with locally unpacked libs (no sudo).
- **Problems / open issues:** user has bugs to list (S7 cont.); night clip pending; cached "When did the blue car come back?" names only 20:30, not 17:20; deferred minors: override badge assumes the blocking condition is still active, re-clicking a selected segment chip does nothing, paste box has no browser-side size cap. Human incognito check: monitor verified after a reboot; other pages pending the user's bug list.
- **Next:** `Start session S7 (cont.)` with the user's bug list; fix test-first, push, reboot the app; then S8.

### S7 (cont.): Monitor sync fix + private CCTV clips (2026-12-11, 14:48–17:28 IST)
- **Model used:** Opus 5.5 · medium
- **Goal:** Fix the user's walkthrough bugs on the deployed dashboard and keep S7 PASS.
- **Done:**
  - Live monitor rebuilt around one clock (the video): `app/monitor_player.html` (play/pause, 1/2/4/8×, segment pills, scrubber, clock, telemetry, alert feed, auto-advance), `app/player.py` (precomputed telemetry every 0.5 s and HTML-escaped feed snapshots per change), `app/views/monitor.py` (`st.iframe`); old server clock removed. Verified in headless Chromium: video 40.02 s ↔ clock 16:40:40 ↔ scrubber 309 at 8×; pause stops all; s1 → s3 hand-off.
  - Clips moved to `app/static/clips/` (`data/clips_annotated` → symlink), `.streamlit/config.toml` enables static serving; `perception/run_offline.py` writes there and still records `clips_annotated/<id>.mp4`.
  - New segments: s2 09:20 (`Burgulary video.mp4`, restricted strip under the window → 4 RESTRICTED_ZONE), s13 22:39 (`night burglary.mp4`, main gate → 3 NIGHT_PERSON), s14 23:10 (`night video.mp4`, driveway → 1 NIGHT_PERSON); zones, overlays, `data/SOURCES.md`; day rebuilt (43 alerts), answers re-precomputed (36/36 by agent), screenshots retaken.
  - `core/manifest.py`: a source is a URL or `private: <who gave it>`; tests `tests/test_player.py`, `tests/test_manifest.py`; README, `app/common.py` label, known gaps.
- **Check:** `uv run pytest -q && uv run python scripts/check.py s7` → PASS (472 passed; S3, S6, S7 PASS; origin/main b4c37d2)
- **Decisions:** neighbour CCTV shown unblurred and counted as private sources (user); S3 clip cap raised 10 → 12 (user); old monitor tests moved to the player data (same assertions), the "page rerun doesn't advance the clock" test dropped with the server clock.
- **Deviations from plan:** session ran ~2 h past S8's slot; S8 not started; GPU (RTX 5060) not used (perception cached, deploy has no GPU).
- **Problems / open issues:** the app needs a reboot to serve the new day; screenshots predate s2/s13/s14; s13 footage skips ~3 min at 36 s (disclosed); first push hit HTTP 408 (fixed with `http.postBuffer`).
- **Next:** reboot the app, then `Start session S8.` with a hard stop that leaves S9 its time.

### S8: Rule compiler, scenario generator, eval harness (2026-12-11)
- **Model used:** Opus 5.5 · high (whole session, no switch: it ran 17:34–17:52, well inside its hard stop)
- **Goal:** measured evidence, on inputs we didn't hand-write, that the agent raises the right alerts, answers truthfully, and compiles an owner's plain-English rule correctly.
- **Done:**
  - `rules/compiler.py`: English → JSON form (`COMPILER_SYSTEM`) → code-checked `Rule` (zones, classes, days, actions in vocabulary, never CRITICAL, ≤ 10 per session, one repair round) → plain words (`describe`) → `backtest` on the video day
  - `app/views/rule_book.py` (was `rules.py`, which shadowed the `rules` package): compile, back-test, enable for the session, run on a text scenario (`sim/run_scenario.ingest(..., extra_rules=)`)
  - `sim/generator.py` + `sim/generated/gen_01..15`: 15 seeded templates (loiter 116/120 s, 21:59/22:00, look-alike vehicle, low battery while tracking, dropout, geofence, animal/bicycle in restricted, …); expected alerts from the spec; LLM paraphrases checked by `fact_problems`
  - `eval/harness.py`, `eval/rule_set.jsonl` (15), `eval/qa_set.jsonl` (10 present + 5 absent) → `eval/results/metrics.json` + `metrics.md`; misses classified (parser / rule / re-ID / LLM)
  - `sim/text_parser.py`: fixed the eval-found bug ("person identified as woman …" = two people)
  - `scripts/check.py s8`; tests `tests/test_compiler.py`, `tests/test_generator.py`, parser and Rules-page tests
- **Check:** `uv run pytest -q && uv run python scripts/check.py s8` → PASS (505 passed; precision 1.0, recall 1.0, absent no-evidence 1.0, compiler 0.933)
- **Decisions:** triage P/R compares rule, severity and time; triage's drone-action changes (4, all valid) are reported separately. LLM-judgement misses are reported, not tuned away (user agreed). The harness waits out provider cooldowns.
- **Deviations from plan:** no whitelisted-person scenarios (the text pipeline can't express a known person); no hand-labelled detection spot-check; 15 scenarios (planned cut)
- **Problems / open issues:** first harness run invalid (all providers rate-limited: compiler 0.067); fixed by retry. Remaining misses: triage HIGH→MED on the bicycle, Q&A "no evidence" for the low-battery time and the red SUV, rule "after 9pm" → 21:00–23:59. Latency for the report comes from the first (uncached) run: triage 4.6 s, Q&A 6.2 s. The app needs a reboot after the push.
- **Next:** reboot the app, check the Rules page in incognito, then `Start session S9.` (report).

### S8 (cont.): fresh-agent review, summary fix, evaluator UI (2026-12-11)
- **Model used:** Opus 5.5 · high (17:57–18:27 IST); a read-only reviewer subagent checked the brief against the code
- **Goal:** recheck the brief end to end, and make the deployed site easy for an evaluator to navigate before S9.
- **Done:**
  - Review: everything the brief asks the code to do is met. Gap fixed: the cached day summary was useless ("A bicycle first appeared…")
  - `agent/summaries.py`: a summary must state the alert count (code-computed; one repair round, then the template); count from the uncapped total (`list_alerts()["total"]`; the rows cap at 25). `data/precomputed/answers.json`: new day summary, "43 alerts were raised …"
  - `app/views/start.py`: evaluator guide: 5 live numbers, AI summary, the brief's 3 outputs in its exact formats (log line, alert line, "show all truck events"), 9 cards from the brief's "What we expect you to produce" list (plus the bonus items) → pages
  - `app/common.py`: "How to use this page" sidebar guide on every page; `scenario_index()`
  - `app/views/about.py`: Feature spec (value + 3 requirements), Architecture, live eval metrics; `app/Home.py` + `.streamlit/config.toml`: compact CSS, blue accent; plainer copy on monitor, scenarios, rules
  - `report/screenshots/*` retaken; tests updated for the new headings plus a summary guard test
- **Check:** `uv run pytest -q && check.py s7 && check.py s8` → PASS (506 passed; S7 PASS; S8 PASS)
- **Decisions:** UI work capped at 18:50 to protect the report; minor LLM wording issues ("tonight" for daytime alerts; 365 cars = tracks) are disclosed in report/notes.md, not tuned
- **Deviations from plan:** extra UI session not in SESSIONS.md (user's request); S9 starts ~18:30 instead of 15:00
- **Problems / open issues:** the app needs a reboot after `cacb740`; ~1 h left for S9, S10 and the recording
- **Next:** reboot the app, then `Start session S9.` and write the report first (never cut).

### S9: Report PDF (2026-12-11)
- **Model used:** Opus 5.5 · high
- **Goal:** A short, evidence-backed PDF that lets an evaluator understand what was built, why, how well it works, and how you worked with AI.
- **Done:**
  - `scripts/check.py`: new `s9` check (written first, failed, then passed): PDF 5–8 pages, 10 section headings in the PDF text, 10 quoted metrics equal `metrics.json`, referenced images exist, live URL on page 1.
  - `report/report.md` → `report/report.pdf` (6 pages): problem/feature spec, approach and design (5 decisions), assumptions, tool choices (incl. CLIP vs BLIP, main settings), testing (dynamic inputs, emergency table), results (metrics, captions, agent-recommendation table, misses), scalability, AI usage, new tools (CLIP, ByteTrack, Streamlit), next steps.
  - `report/figures/`: architecture diagram (Mermaid rendered by headless Chrome), cropped monitor and ask screenshots.
  - `scripts/build_report.py`: markdown → HTML (python-markdown, `md_in_html`) → PDF with Windows Chrome `--print-to-pdf`; `markdown` and `pypdf` added as dev dependencies.
- **Check:** `uv run python scripts/check.py s9` → PASS (`S9 PASS`, 6 pages); `uv run pytest -q` → 506 passed
- **Decisions:** PDF via headless Chrome — no pandoc/weasyprint system libraries on WSL, Chrome already installed; report structure switched from plan §11 to the brief's own list at the user's request, keeping feature spec and scalability (25% of the grade); S9 check headings updated to match (metric checks unchanged).
- **Deviations from plan:** report has 10 sections instead of 12 (edge cases folded into the emergency-scenario table; event builder and agent design folded into "Approach and design"). Plain English rewrite requested by the user.
- **Problems / open issues:** §8–§9 written in the user's voice from the logs; user to read once. Two unused figures committed. Fact checks while writing caught 3 errors in the first draft (5 vs 7 agent tools, wrong human-action list, loiter 60 s vs 120 s).
- **Next:** `Start session S10.` — final live-app check, then record the video.

