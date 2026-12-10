# Work Done: Drone Security Analyst Agent

## Current status
- **Last session:** S0 Planning (2026-12-10) · **Next session:** S1 Foundation → type `Start session S1.`
- **Deadline:** **Thu 2026-12-11, 19:30 IST** (hard). Time boxes per session are in the SESSIONS.md schedule.

| S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| ✅ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |

- **Live links:** Space: none yet · Report: none yet · Video: none yet
- **Blockers / open for the user:**
  - Clip hunt (S3 human part) during the Wed 19:45–20:15 break, or while S1/S2 run.
  - Create Gemini and Groq free API keys before S4 (Wed 20:15).
  - Create an HF account and Space before S5 (Wed 22:30).
  - Cuts already made for the deadline: no property map, no semantic search, 15 generated scenarios, ~6-page report.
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
