# Work Done: Drone Security Analyst Agent

## Current status
- **Last session:** S1 Foundation ✅ (2026-12-10) · **Next session:** S2 Event builder, rules, safety guard → type `Start session S2.` (`/effort high`)
- **Deadline:** **Thu 2026-12-11, 19:30 IST** (hard). Time boxes per session are in the SESSIONS.md schedule. S1 ended 15:40, about 2 h ahead of its box.

| S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| ✅ | ✅ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |

- **Live links:** Space: none yet · Report: none yet · Video: none yet
- **Blockers / open for the user:**
  - Clip hunt (S3 human part): can be done now, while S2 runs.
  - Create Gemini and Groq free API keys before S4.
  - Create an HF account and Space before S5.
  - Cuts already made for the deadline: no property map, no semantic search, 15 generated scenarios, ~6-page report.
- **For S2 (from S1):**
  - Text frames are 4 s apart: the "unseen ≥2 s → EXITED" grace must be longer in text mode.
  - `expected.json`: ts = when the condition first holds (dwell from first sighting); `drone_action` = leading verb after the safety guard.
  - Entities and events tables are still empty; S2 fills them.
- **Key decisions:**
  - Free APIs and tools only (Gemini, Groq, local YOLO, HF Spaces) — plan §3
  - No own footage → a simulated patrol day from stock clips, with the replayed segment disclosed — plan §2.2
  - Rules for every event; the LLM only on triggers and questions; a code safety guard overrides security actions — plan §3, §5.11
  - Vehicle re-ID only; people get track-level dwell only — plan §5.7
  - Innovation: drone-action recommendations, plain-English rule compiler with back-test, generated scenario suite with known answers — plan §0.1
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
