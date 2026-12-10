# Work Done: Drone Security Analyst Agent

## Current status
- **Last session:** S3 (cont.) more clips ✅ (2026-12-10, 22:55 IST) · **Next session:** S6 Offline perception + vehicle re-ID → type `Start session S6.` (`/model sonnet`, `/effort high`)
- **Deadline:** **Fri 2026-12-11, 19:30 IST** (hard). Time boxes are in the SESSIONS.md schedule. S6 is slotted Fri 09:00–11:30, so about 10 h ahead.

| S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |

- **Live links:** App: https://a-drone-security-analyst-agent-cymeueqbq6ihslwpua75hf.streamlit.app · Report: none yet · Video: none yet
- **Blockers / open for the user:**
  - Licence terms for the 5 YouTube recordings are not recorded (user states they hold it): add them to `data/SOURCES.md` before the footage is shown publicly.
  - Keys were replaced after a screenshot exposed them; check that local `.env` has the new ones too.
  - The app sleeps after 12 h without traffic: open it daily during the review window.
  - Optional: Mistral returns 402 (no API plan). Enable a free plan only if it needs no card.
  - Cuts already made: no property map, no semantic search, 15 generated scenarios, ~6-page report.
- **For S6/S7:**
  - Day: `data/day_manifest.yaml` (load with `core.manifest.load_manifest`), clips in `data/clips_raw/` (local only). Zones are native pixels (drone clip 2560×1440): scale if frames are resized.
  - Re-ID: s9 replays s1 (visits = 2); blue SUV (s1) and navy sedan (s6) must not merge. s3/s5/s7 (one car park) and s10/s11 (one camera) must NOT count parked cars as return visits.
  - Pushing to `main` redeploys the app. Cloud installs `app/requirements.txt`: re-export it after any dependency change (command in README.md) and keep torch/ultralytics out of the main dependencies.
  - Free quotas are per minute and tight: S7 must precompute answers and triage. `data/cache/` is gitignored, so shipped caches need their own path.
  - Fix in S7: without a model, the alerts question lists objects instead of alerts; a starter button label is cut off.
- **Key decisions:**
  - Free APIs and tools only: Gemini 3.5 (Lite, Flash) → Groq gpt-oss (120b, 20b) → template; local YOLO; Streamlit Community Cloud (not HF Spaces) — plan §3, report/notes.md S4
  - No own footage → a simulated patrol day: 10 segments from 9 clips (4 stock, 5 YouTube recordings the user states they hold the licence for); no night or loiter footage — plan §2.2, `data/day_manifest.yaml`
  - Rules for every event; LLM only on triggers and questions; code guards and the safety override have the last word — plan §5.11
  - Own tool loop (no LangGraph); the model's tools are read-only — report/notes.md S4
  - Vehicle re-ID only; people get track-level dwell only — plan §5.7
  - Innovation: drone-action recommendations, plain-English rule compiler with back-test, generated scenario suite — plan §0.1
  - Python 3.12 through uv (the system Python is 3.14); no system ffmpeg or pandoc — SESSIONS.md S1, S6, S9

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
