# Work Done: Drone Security Analyst Agent

## Current status
- **Last session:** S2 Event builder, rules, safety guard ✅ (2026-12-10) · **Next session:** S4 Agent core (before S3, per schedule) → type `Start session S4.` (`/model opus`, `/effort high`)
- **Deadline:** **Thu 2026-12-11, 19:30 IST** (hard). Time boxes are in the SESSIONS.md schedule. S2 ended about 15:55 on Wed, before its 17:45 box began.

| S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| ✅ | ✅ | ✅ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |

- **Live links:** Space: none yet · Report: none yet · Video: none yet
- **Blockers / open for the user:**
  - **Before S4:** create free Gemini and Groq API keys and put them in `.env` (never in chat).
  - Create an HF account and Space before S5.
  - Clip hunt (S3 human part): can be done any time now.
  - Cuts already made: no property map, no semantic search, 15 generated scenarios, ~6-page report.
- **For S4 (from S2):**
  - `core/engine.py` runs telemetry + frames → events and alerts; `uv run python -m sim.run_scenario <name>` writes `data/dev/<name>.db`.
  - Agent output must pass `safety.apply` and `safety.is_valid_drone_action`; agent alerts use `source="agent"`.
  - Active safety conditions are private (`Engine._active`); `get_drone_state()` needs a public accessor.
  - `dateparser` for time questions is not added yet.
- **Key decisions:**
  - Free APIs and tools only (Gemini, Groq, local YOLO, HF Spaces) — plan §3
  - No own footage → a simulated patrol day from stock clips, with the replayed segment disclosed — plan §2.2
  - Rules for every event; the LLM only on triggers and questions; a code safety guard overrides security actions — plan §3, §5.11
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
  - Deadline confirmed as Thu 11 Dec 19:30 IST (~28 h from the end of S0). The schedule was compressed to 1.5 days, with time boxes and cuts made in advance.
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
