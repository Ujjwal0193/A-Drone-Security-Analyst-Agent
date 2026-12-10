# S7 Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A deployed 7-page Streamlit dashboard where an evaluator can watch the video day unfold with alerts, search it, question the agent (cached answers, works without keys) and run their own scenario.

**Architecture:** Pure helper modules (`app/replay.py`, `app/cache.py`, `sim/pasted.py`) hold all logic and are unit-tested; the pages in `app/views/` are thin and tested with AppTest. The video day is read from `data/property.db` (read-only); answers for starter questions come from a committed JSON cache built offline by `scripts/precompute.py`.

**Tech Stack:** Python 3.12 via uv, Streamlit 1.68 (`st.navigation`, `st.fragment(run_every=…)`, `st.video(start_time=…)`), SQLite/FTS5 through `core.index.Index`, pytest + `streamlit.testing.v1.AppTest`.

**Spec:** `docs/superpowers/specs/2026-12-11-s7-dashboard-design.md` (and SESSIONS.md S7, plan §5.12).

## Global Constraints
- Free APIs and tools only. No torch or ultralytics in `app/requirements.txt`; regenerate it with `uv export --no-dev --no-hashes --no-emit-project --no-annotate -o app/requirements.txt` only if a dependency is added.
- No test may reach a real LLM (the `no_keys` fixture in `tests/test_app.py` sets the keys empty).
- Untrusted text (captions, model replies, pasted scenarios) is shown through `common.plain()`.
- Every page calls `common.header(title)` so the degraded-mode badge appears without keys.
- `data/cache/` is gitignored: committed caches live in `data/precomputed/`.
- Never weaken a test or a check. The agent never commits; "Commit" steps below are a hand-off to the user.
- Page files: `app/views/start.py`, `monitor.py`, `timeline.py`, `ask.py`, `scenarios.py`, `rules.py`, `about.py`, in that navigation order; `start.py` is the default.

## Review Focus
1. Replay clock at the exact end of the day or at a gap between segments → shows the last/next segment, never an exception (Task 1 test `test_playhead_past_the_end_clamps_to_the_last_second`).
2. A safety override must not show before it applied (P-044 raised 16:40:08, overridden at 16:40:30) (Task 1 test `test_override_badge_appears_only_from_the_drop`).
3. A pasted scenario that is empty, too long, has a bad time or no description → a friendly error listing the line numbers, no traceback (Task 6 tests).
4. A starter question asked for a recording with no cache entry, or a stale cache file → falls through to the live/template path, never crashes (Task 5 test `test_a_missing_cache_entry_falls_back_to_ask`).
5. Keyword search with FTS syntax characters (`"`, `*`, `-`, `AND`) → no SQLite error (Task 4 test `test_search_with_fts_syntax_does_not_raise`).

---

### Task 1: Replay helpers (`app/replay.py`)

**Files:**
- Create: `app/replay.py`
- Test: `tests/test_replay.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Span: segment_id: str; start: datetime; end: datetime; label: str; clip: str`
  - `spans(segments: list[dict]) -> list[Span]` (rows of `Index.segments()`, sorted by start)
  - `total_seconds(spans) -> int` (sum of span lengths; gaps skipped)
  - `at_playhead(spans, t: float) -> tuple[Span, datetime]` (t in compressed seconds; clamps to [0, total])
  - `playhead_of(spans, ts: datetime) -> float` (inverse; a ts inside a gap maps to the next span's start)
  - `BLOCKING = ("LOW_BATTERY", "RTD_FEASIBILITY", "GEOFENCE")`
  - `override_at(alert: Alert, alerts: list[Alert]) -> datetime | None`: None if not `overridden_by_safety`; else let `r = alert.raised_at or alert.ts`, `b` = raised times of BLOCKING alerts; if some `b <= r` → `r`; elif some `b > r` → the first such `b`; else `r`.
  - `as_of(alert, alerts, now) -> Alert`: if overridden and `now < override_at` → a copy with `overridden_by_safety=False`, `drone_action` = the rule's default from `core.rules.load_rules()` filled with `{entity}`/`{zone}`; else the alert.
  - `@dataclass class Incident: incident_id: str; rule_id: str; severity: str; zone: str | None; first: datetime; last: datetime; alerts: list[Alert]` and `incidents(visible: list[Alert]) -> list[Incident]` (grouped by `incident_id`, severity = highest, newest incident first).
  - `dock_distance_m(packet: TelemetryPacket) -> float` (uses `core.zones.distance_m` and `load_property_map()["dock"]`).

- [ ] **Step 1: Write the failing tests** — using hand-made segment rows (s1 08:12:00–08:12:20, s8 16:40:00–16:40:59) and Alerts:
  - `test_total_seconds_skips_gaps`: `total_seconds == 20 + 59`.
  - `test_playhead_maps_into_the_second_segment`: `at_playhead(sp, 25)` → (`s8`, 16:40:05).
  - `test_playhead_past_the_end_clamps_to_the_last_second`: `at_playhead(sp, 10_000)[1] == 16:40:59`; `at_playhead(sp, -5)[1] == 08:12:00`.
  - `test_playhead_of_is_the_inverse_and_gaps_go_forward`: `playhead_of(sp, 16:40:05) == 25`; `playhead_of(sp, 12:00) == 20`.
  - `test_override_badge_appears_only_from_the_drop`: alert ts/raised 16:40:08 overridden, LOW_BATTERY raised 16:40:30 → `override_at == 16:40:30`; `as_of(..., now=16:40:20)` has `overridden_by_safety False` and `drone_action == "TRACK(P-044)"`; at 16:40:31 it is the stored alert.
  - `test_an_alert_raised_during_low_battery_is_overridden_at_once`: raised 16:40:31 → `override_at == 16:40:31`.
  - `test_incidents_group_by_id_newest_first_with_the_highest_severity`.
  - `test_dock_distance_is_zero_at_the_dock`.
- [ ] **Step 2: Run** `uv run pytest tests/test_replay.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `uv run pytest tests/test_replay.py -q` → PASS.
- [ ] **Step 5: Commit** (user): `git add app/replay.py tests/test_replay.py`.

### Task 2: Navigation, shared day access, Start here page

**Files:**
- Modify: `app/Home.py` (7 pages, order in Global Constraints), `app/common.py`
- Create: `app/views/start.py`, `app/views/rules.py`
- Modify: `app/views/about.py` (becomes About and evaluation)
- Test: `tests/test_app.py`

**Interfaces:**
- Produces in `app/common.py`: `DAY_DB = ROOT / "data" / "property.db"`; `DATA = ROOT / "data"`; `day_index() -> Index` (a new `Index(DAY_DB)` per call: SQLite objects stay on one thread); `RECORDINGS: dict[str, str]` label → key, `"Video day (simulated patrol)": "video_day"` first, then every scenario name; `recording_db(key: str) -> Path` (`DAY_DB` for `video_day`, else `scenario_db(key)`).
- Start page copy (exact headings): "Drone Security Analyst Agent", "What is real and what is simulated", "30-second tour". Tour = `st.page_link` to Live monitor, Timeline and search, Ask the agent, Scenario runner.
- Rules page: `st.dataframe` of `core.rules.load_rules()` (rule_id, name, classes, zones, severity, drone action, human action, category) plus a caption "Write your own rules in plain English: coming in the next build." Restricted area note: "On the video day the library stairs (s8) are the restricted area."
- About: keep the graphviz diagram; add "Data in this build" (video day: 11 segments from 9 clips, composite property, simulated clock, s9/s12 disclosed replays of s1, synthetic telemetry with a scripted battery drop at 16:40:30; 8 text scenarios), known gaps from `day_manifest.yaml` `known_gaps`, sources link to `data/SOURCES.md` content, test count line "Tests: <n> passing" read from `eval/results/pytest.txt` if present.

- [ ] **Step 1: Write the failing tests**: change the two page parametrize lists to all 7 view paths; add `test_the_start_page_explains_real_vs_simulated` (texts contain "simulated" and "30-second tour"); `test_rules_page_lists_the_twelve_builtin_rules` (`len(at.dataframe[0].value) == 12`).
- [ ] **Step 2: Run** `uv run pytest tests/test_app.py -q` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_app.py -q` → PASS.
- [ ] **Step 5: Commit** (user).

### Task 3: Live monitor page (`app/views/monitor.py`)

**Files:**
- Create: `app/views/monitor.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 1 helpers; `common.day_index()`; `Index.segments()`, `Index.query_alerts()`, `Index.telemetry_at(ts)`.
- Session state: `monitor_t: float` (compressed seconds), `monitor_playing: bool`.
- Layout: top row = property clock (`HH:MM:SS`, segment id + label + note), ▶/⏸ button, `st.slider("Replay", 0, total, key="monitor_t")`, segment chips as `st.pills` (selecting one jumps to its start). Body = 2 columns `[3, 2]`: left `st.video(DATA / span.clip, start_time=int(seconds into span))`, right alert feed; below, the telemetry strip as 4 `st.metric`s: Altitude (m), Battery (%), Status, Distance to dock (m).
- Feed: `visible = [as_of(a, alerts, now) for a in alerts if (a.raised_at or a.ts) <= now]`; render `incidents(visible)`; each incident is an `st.expander` titled `"{icon} {severity} · {n} × {rule name} · {zone} · {first:%H:%M:%S}–{last:%H:%M:%S}"` (icons: CRITICAL/HIGH 🔴, MED 🟠, LOW 🟡); inside, one line per alert: message (via `plain`), `Drone: …` and `Human: …` as `:blue-badge[…]`/`:violet-badge[…]`, and `:red-badge[🛡 Safety override]` when overridden (as_of). Empty → `st.info("No alerts yet at this time.")`. If `app.cache.triage("video_day")` (Task 5) has a result for an alert id, show its guards and provider under the alert as "Agent triage: …"; absent → nothing.
- Ticking: wrap clock+feed+telemetry in `@st.fragment(run_every=1 if playing else None)`; each tick adds 1 to `monitor_t` (clamped). The video is outside the fragment and only re-renders when the segment changes (store `monitor_segment`).
- If `DAY_DB` is missing → `st.error("The video day database is missing: run perception.")` and stop.

- [ ] **Step 1: Write the failing tests**: `test_monitor_at_16_40_45_shows_the_stairs_incident_and_the_override` (set `monitor_t = playhead_of(spans, 16:40:45)`; texts contain "restricted area" and "Safety override"); `test_monitor_at_the_start_has_no_alerts` (contains "No alerts yet"); `test_monitor_telemetry_strip_shows_battery` (`any(m.label == "Battery (%)" for m in at.metric)`).
- [ ] **Step 2: Run** → FAIL.  **Step 3: Implement.**  **Step 4: Run** → PASS.  **Step 5: Commit** (user).

### Task 4: Timeline and search page (`app/views/timeline.py`)

**Files:**
- Create: `app/views/timeline.py`; Modify: `core/index.py` only if Step 1's FTS test fails there (sanitise the query: keep word characters, join with spaces).
- Test: `tests/test_app.py`, `tests/test_index.py`

**Interfaces:**
- Consumes: `common.day_index()`, `common.RECORDINGS`/`recording_db` (recording picker, default video day), `Index.query_frames(start,end,cls,zone,entity_id)`, `Index.search(text, start, end)`, `Index.query_events(...)`, `Index.get_entity(id)`, `Index.telemetry_at(ts)`.
- Tabs: "Frames" | "Events" | "Entities".
- Frames: filters (time range slider over the recording's span, class select, zone select, entity text), keyword box. A keyword ending in "?" or starting with what/when/was/how/did/is/are/who → `st.info` pointing to Ask the agent, plus the keyword results. Grid of 4 columns × 6 rows per page (`st.number_input` page), thumbnail `st.image(DATA / f["thumb"])` (text scenarios have no thumbs: show caption cards), a `st.button("Details", key=f"frame_{id}")` sets `timeline_frame`. Detail panel: thumbnail, caption (`plain`), detections table (cls, entity, zone, confidence), telemetry (`telemetry_at`).
- Events: `st.dataframe` (time, type, zone, entity, log).
- Entities: one card per vehicle entity with ≥1 visit, sorted by visits desc: first frame thumbnail, colour/make/class, visits, first/last seen.

- [ ] **Step 1: Write the failing tests**: `test_search_with_fts_syntax_does_not_raise` in `tests/test_index.py` (`index.search('blue "car* AND -')` returns a list); `test_timeline_search_for_truck_lists_truck_frames` (AppTest, set the text input to "truck", texts contain "truck"); `test_clicking_a_frame_shows_caption_detections_and_telemetry`; `test_entities_tab_shows_the_returning_blue_car` (texts contain "V-001" and "3 visits").
- [ ] **Step 2: Run** → FAIL.  **Step 3: Implement.**  **Step 4: Run** → PASS.  **Step 5: Commit** (user).

### Task 5: Cache, precompute script, Ask page

**Files:**
- Create: `app/cache.py`, `scripts/precompute.py`, `data/precomputed/answers.json` (generated)
- Modify: `app/views/ask.py`, `app/common.py` (`STARTERS`), `agent/qa.py` (template alerts answer)
- Test: `tests/test_cache.py`, `tests/test_qa.py`, `tests/test_app.py`

**Interfaces:**
- `STARTERS` becomes a dict `recording key -> tuple[str, ...]`: `video_day`: "Summarise the day.", "What alerts were raised today?", "When did the blue car come back?", "Who went on the library stairs?"; every text scenario: the current 4 questions.
- `app/cache.py`: `CACHE = ROOT / "data" / "precomputed" / "answers.json"`; JSON shape `{"version": 1, "answers": {"<recording>::<question>": Answer JSON}, "summary": {"video_day": SummaryResult JSON}, "triage": {"video_day": [TriageResult JSON]}}`; `load() -> dict` (missing or bad file → empty structure); `cached_answer(recording, question) -> Answer | None` (exact question match after `.strip()`); `summary(recording) -> SummaryResult | None`; `triage(recording) -> list[TriageResult]`.
- `scripts/precompute.py`: `main(argv) -> int`; for every recording and starter, `ask()` with `from_env()`; video-day `video_summary()` and `triage_database()`; writes `answers.json`; prints how many answers came from an agent vs a template. Run locally with keys: `uv run python scripts/precompute.py`.
- Ask page: recording picker from `RECORDINGS`; starters as full-width stacked buttons (`width="stretch"`); on a starter, use `cached_answer` first and caption "Instant answer from the cache (written by {provider or 'template'})"; otherwise `ask()` as today. Video day: show the cached summary at the top in an expander "Summary of the day".
- `agent/qa.py` `template_answer`: a question containing "alert" answers from `toolbox.list_alerts()`: `"{n} alerts: {k} {rule} ({severity}) …; first at HH:MM (frame f)."`, citing the first alert's first evidence frame; no alerts → "No alerts were raised in this recording." with `no_evidence=False`.

- [ ] **Step 1: Write the failing tests**: `test_template_alert_question_lists_alerts_not_objects` (tests/test_qa.py, using an index with 1 RESTRICTED_ZONE alert: answer contains "RESTRICTED_ZONE" and not "Objects seen"); `test_cache_round_trip` and `test_a_bad_cache_file_loads_empty` (tests/test_cache.py, tmp path monkeypatched over `CACHE`); `test_a_missing_cache_entry_falls_back_to_ask` (AppTest with an empty cache: clicking a starter gives a template answer, no exception); `test_every_starter_has_a_cached_answer` (reads the committed `answers.json`; every `(recording, starter)` key exists) — this one passes only after Step 5.
- [ ] **Step 2: Run** → FAIL.  **Step 3: Implement.**  **Step 4: Run** → all but `test_every_starter_has_a_cached_answer` PASS.
- [ ] **Step 5: Generate the cache** (user's keys, local): `uv run python scripts/precompute.py` → prints counts; then `uv run pytest -q tests/test_cache.py` → PASS.
- [ ] **Step 6: Commit** (user), including `data/precomputed/answers.json`.

### Task 6: Pasted scenario (`sim/pasted.py`) and runner page

**Files:**
- Create: `sim/pasted.py`; Modify: `app/views/scenarios.py`
- Test: `tests/test_pasted.py`, `tests/test_app.py`

**Interfaces:**
- Format (shown as the text area placeholder): one line per frame, `HH:MM[:SS] <description>`, e.g. `23:58 blue Ford F150 at main gate`. Times after midnight roll into the next day. Optional first line `zone: <camera zone>` (default `main_gate`).
- `MAX_LINES = 200`, `MAX_CHARS = 20_000`, `MAX_DESC = 200`.
- `parse(text: str, day: date = date(2026, 12, 10)) -> tuple[list[TextFrame], str]` (frames, camera zone); raises `PasteError(problems: list[str])` with messages like `"line 3: no time (expected HH:MM)"`, `"line 5: description longer than 200 characters"`, `"too many lines (max 200)"`, `"nothing to run"`, `"line 2: unknown zone 'roof'"`.
- `write_folder(frames, zone, folder: Path) -> None`: writes `frames.jsonl`, `telemetry.jsonl` (`generate_telemetry([Window(first - 60 s, last + 10 s, zone)])`), `expected.json` `{"alerts": []}` — so `sim.run_scenario.ingest(folder, db)` runs unchanged.
- Runner page: a radio "Built-in scenario" | "Paste your own"; paste → `parse` → on error `st.error` with the bullet list; on success ingest into the visitor's temp dir and show the same metrics/alerts/events view as built-ins (skip the expected-alert comparison).

- [ ] **Step 1: Write the failing tests**: `test_a_pasted_night_visit_raises_night_person` (lines `zone: main_gate`, `23:58 person at main gate`, `23:58:04 person at main gate` … through 00:00:04 → after `write_folder` + `ingest`, alerts include `NIGHT_PERSON`); `test_times_after_midnight_roll_to_the_next_day`; `test_bad_lines_are_reported_with_line_numbers`; `test_empty_and_oversized_pastes_are_refused`; `test_unknown_zone_is_refused`; AppTest `test_pasting_a_scenario_shows_its_alerts`.
- [ ] **Step 2: Run** → FAIL.  **Step 3: Implement.**  **Step 4: Run** → PASS.  **Step 5: Commit** (user).

### Task 7: S7 check, screenshots, redeploy

**Files:**
- Modify: `scripts/check.py` (add `s7`), `README.md` (page list)
- Create: `scripts/screenshots.py`, `report/screenshots/*.png`

**Interfaces:**
- `s7()` asserts: (a) for each of the 7 pages, AppTest runs with keys empty and with fake keys set (`GEMINI_API_KEY=x`), `not at.exception`; (b) every `(recording, starter)` in `STARTERS` has an entry in `data/precomputed/answers.json`; (c) the README live URL returns HTTP 200 (reuse the S5 curl helper); (d) `app/requirements.txt` has no `torch|ultralytics`. Prints `S7 PASS`.
- `scripts/screenshots.py`: starts `streamlit run app/Home.py --server.headless true --server.port 8599`, uses Playwright (dev dependency group `shots`; `uv run --group shots playwright install chromium` once) to save one full-page PNG per page into `report/screenshots/<page>.png`, with the monitor at 16:40:45 via the query param `?t=<playhead>` (monitor reads `st.query_params.get("t")` on first load).

- [ ] **Step 1: Write `s7()`** and run `uv run python scripts/check.py s7` → FAIL only on (c) until deployed.
- [ ] **Step 2: Screenshots**: `uv run --group shots python scripts/screenshots.py` → 7 PNGs; view each.
- [ ] **Step 3: Redeploy**: the user commits and pushes `main`; wait for Community Cloud; open the URL.
- [ ] **Step 4: Final check**: `uv run pytest -q && uv run python scripts/check.py s7` → `S7 PASS`.
- [ ] **Step 5: Human check**: the user walks every page in an incognito window and reports confusion.
