# S7 design: full dashboard, caches, redeploy

Approved by the user 2026-12-11. Source of truth for scope: SESSIONS.md S7, plan §5.12, §4.1, §6.5, §6.7.

## Why
Evaluators judge the project mostly through this app. A first-time visitor must understand it within
30 s, watch the simulated day unfold with alerts, search it, question the agent, and test it with
their own input. It must work with no API keys (cached answers, template fallback).

## Decisions taken in the session (user)
- **All footage is shown**, including the owner's 5 screen recordings (s3, s5, s7, s10, s11)
  (user, 2026-12-11; supersedes the earlier "ask first").
- **Alerts on the video day** (done before the layout pass):
  - s8: the library stairs are a `restricted_area` polygon → RESTRICTED_ZONE alerts (30 alerts, one
    per person; 3 incidents).
  - s12: a second disclosed replay of s1 at 20:30 → REPEAT_VEHICLE "back for visit 3".
  - Scripted battery drop to 18 % at 16:40:30 (simulated telemetry) → LOW_BATTERY, and live stairs
    alerts get the safety override (16 of 30).
  - New `Alert.raised_at` (when the system raised it; `ts` = first sighting).
- **Night clip (#4)**: the user will supply one (stock or own recording). Until then NIGHT_PERSON and
  LOITER are shown on the text scenarios only. Adding it is one manifest entry and a rebuild.
- **Alert feed groups by incident**: one card per incident ("12 people on the restricted stairs,
  16:40:00–16:40:15"), expandable to the single alerts.

## Approaches considered (replay)
1. **Play/pause + slider with an `st.fragment(run_every=1s)` clock** (chosen): feels live, only the
   monitor fragment reruns, the clock skips the gaps between segments.
2. Slider only: simplest, but static; "watch it unfold" is the point of the page.
3. A custom JS component syncing video time to the feed: best sync, too costly and fragile for S7.

## Pages (navigation order)
1. **Start here** (default): 3-sentence pitch; what is real vs simulated (composite property,
   simulated clock, disclosed replays, synthetic telemetry); a 30-second tour as page links.
2. **Live monitor**: property clock with ▶/⏸, a slider and segment chips (s1…s12, label on hover);
   the segment's annotated clip; the alert feed (newest on top, severity colours, drone and human
   action chips, the safety-override badge shown only from the moment it applied =
   max(alert.raised_at, start of the blocking safety alert)); a telemetry strip (altitude, battery,
   status, distance to dock) from the `telemetry` table at the clock time. Alerts appear when the
   clock passes `raised_at`.
3. **Timeline and search**: filters (time range, class, zone, entity) and a keyword box (FTS5 +
   aliases; a question-like input points to Ask the agent); thumbnail grid; selecting a frame shows
   its caption, detections and telemetry. Tabs: Frames | Events | Entities (cards: crop, attributes,
   visits).
4. **Ask the agent**: recording picker (the video day first, then the text scenarios); starter
   questions stacked (labels never cut off) and answered from the committed cache instantly; tool
   calls in an expander; live LLM only for new questions.
5. **Scenario runner**: a core scenario or a pasted one (validated: size and line caps, schema
   errors shown in plain words).
6. **Rules**: the built-in rules table, read-only (the plain-English box is S8).
7. **About and evaluation**: architecture diagram, test counts, data assumptions, sources, known gaps.

## Caches
- Committed under `data/precomputed/` (`data/cache/` is gitignored): answers for every starter
  question per recording, the video-day summary, the day's triage. Built by `scripts/precompute.py`
  (uses the live chain once; template fallback when there are no keys).
- The app reads the cache first; a cache entry records the provider that wrote it.

## Fixes carried from S6
- Without a model, "What alerts were raised?" lists objects instead of alerts → answer from
  `list_alerts`.
- A starter button label is cut off → stacked full-width buttons.

## Non-goals
Property map (cut), semantic search (cut), the rule compiler and eval harness (S8), the report (S9).

## Check
`uv run pytest -q && uv run python scripts/check.py s7` → `S7 PASS`: AppTest runs every page with and
without keys; the cache covers every starter question; the deployed URL returns 200;
`app/requirements.txt` has no torch. Screenshots of every page go to `report/screenshots/`.

## Left to the builder
Exact colours and copy, the fragment tick rate, the grid page size, file split inside `app/views/`.
