# Report notes (raw material, appended each session)

## S0: Planning
- Grading insight: code isn't reviewed, so effort is spent only where evaluators look (live link, report, video).
- Key trade-off: rules on every event (deterministic, testable, free) vs LLM only on triggers and questions (judgement, language). Cost scales with incidents, not with frames.
- Safety over security: a code guard overrides LLM drone actions when battery, geofence or RTD feasibility is at risk. The LLM never has the last word on drone safety.
- Data constraint: no own footage → a simulated patrol day from stock clips. The replayed segment is disclosed, plus a negative re-ID check with a similar-colour different vehicle.
- AI caught its own plan contradiction: v1 said "no torch online" but needed MiniLM at query time → fixed with Gemini embeddings plus numpy cosine.

## S1: Foundation
- Text mode runs end to end with no network: description → parser → telemetry sync → SQLite. It is the cheapest path to a working demo and the base for every later stage.
- Parser: regex plus one alias map shared with search, so "truck", "pickup" and "F-150" mean the same thing at ingest and at query time. The LLM is only a fallback for unrecognised phrasing, and a failed call never stops ingestion.
- Prompt-injection defence starts at ingest: quoted text (signs, notes) is removed before parsing, and nothing in a description can set whitelist status.
- Sync never invents data: with no packet within ±1 s, the frame carries the last known value and is flagged `telemetry_stale`.
- Zone precedence (object zone, else camera zone) is applied in queries.
- Telemetry is a seeded dock mission with injectable faults (dropout, battery drop, geofence drift), so every scenario is reproducible byte for byte.
- Scenarios are hand-written as time spans and expanded by a builder; expected alerts are written before the rules engine exists, so S2 is tested against answers it did not shape.
- Limitation: the rule parser handles simple English. Colour and attribute binding in long multi-object sentences can be wrong.
- Schema note: DB columns follow plan §4.3 (`thumb`, `attrs`, `evidence`); the pydantic models keep §4.2 names. `core/index.py` maps between them. Added `telemetry_ref`, `crop_path`, `events.track_id`.
- Numbers: 118 tests, 8 scenarios, S1 check passes with no network and one runtime library (pydantic).
- AI process: one prompt ran the session because the plan, check and file list were written first (S0). Caveat: the same agent wrote tests and code, so the first outside test of the expected alerts is the S2 rules engine.

## S2: Event builder, rules, safety guard
- Pipeline: observations → per-track state machine → 12 declarative rules (`rules/builtin.yaml`) → alert book (dedup, escalation, incidents) → safety guard → SQLite. No LLM and no network.
- Rules are data. A security rule triggers on arrival, dwell, visit count or fence crossing; all thresholds are inclusive and tested at the boundary (119/120 s, 21:59:59/22:00:00, 299/300 s cooldown).
- Sliding cooldown: a condition that persists raises one alert; it raises again only after 5 quiet minutes. A rise in severity edits the alert (day loiter MED → HIGH at night) instead of adding one.
- Incidents group alerts of one kind, in one zone, within 5 minutes.
- Safety guard is code, not prompt: low battery, return-to-dock feasibility or geofence cancels TRACK/ORBIT/HOLD_OVER/HOLD_POSITION, including actions already recommended for something still in view. It never rewrites alerts about things that have gone.
- Two modes: video debounces 3 frames with a 2 s grace; text (4 s apart, deliberate sentences) has no debounce and a 10 s grace.
- Silence is detected from the other stream: frames reveal lost telemetry, telemetry reveals a lost feed.
- Re-ID in text mode: vehicles merge only on identical class, colour and make; people never. Limitations: a person lost for longer than the grace gets a new ID and can raise a second alert (same incident); whitelisting a person needs an ID supplied by the source; in text mode a fence crossing is recognised only from verbs like "climbing".
- Contract extension: `Alert.message` (the brief-style line) and `incident_id`; `Rule.category` and `params`.
- Libraries added: shapely (point-in-polygon, line crossing; brings numpy) and PyYAML (rule file).
- Result: 8/8 scenarios raise exactly the expected alerts, written in S1 before the engine existed; 241 tests.
- AI process: tests first per module. Review of its own code found a bug the tests missed (a later low battery rewrote an hours-old alert); reproduced with a test, then fixed in two steps.
- Time: S2 took about 10 minutes against a 2-hour box, from one prompt, because S0 fixed the contracts, check and expected answers in advance.
- Trade-off to state: the sliding cooldown favours quiet over reminders; an intruder who stays raises one alert, which only changes if its severity rises or safety overrides it.

## S4: Agent core (design)
- **Models checked live on 2026-12-10** (via `models.list` with our keys, no generation quota used). Gemini: `gemini-3.8-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-2.5-flash(-lite)`, … Groq: `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`; **Llama is no longer on Groq's free list**, so the fallback is `gpt-oss-120b`. Free-tier limits are reported inconsistently (newest Gemini Flash possibly ~20 requests/day; Groq reportedly 100 RPD/model from 14 Dec), so model names come from env (`GEMINI_MODEL`, `GROQ_MODEL`) and the chain falls through on 429.
- **Provider chain:** Gemini → Groq → template. A provider that returns 429 / quota errors is benched for 60 s (limits are mostly per minute); transient 5xx get one retry with backoff. The default Gemini model is `gemini-3.5-flash-lite` for its larger free quota. Per-session request cap (default 30). Response cache keyed by a SHA-256 of (system, messages, tool specs), so repeated questions cost zero requests and several evaluators at once don't burn quota. Status flag: `live` / `fallback` / `degraded` (template).
- **Gemini 3 thought signatures:** function-call parts carry a signature that must be sent back. We keep it on the normalised tool call (base64), so it survives the cache; history from another provider gets Google's documented dummy signature.
- **Own loop, not LangGraph:** the job is "call ≤5 read-only tools, then answer as JSON". That is ~80 lines with every step visible in the UI. LangGraph would add a dependency and state machinery we don't need (no branching, no persistence, no human-in-the-loop pauses).
- **Tools are read-only.** `raise_alert`/`update_alert` are not given to the model; the triage JSON is applied by code after pydantic validation and the safety guard. Prompt injection therefore can't write anything.
- **Grounding in code, not just in the prompt:** the toolbox records every frame_id it returned; citations to any other frame are dropped. An answer with no valid citation is marked ungrounded (or retried once). "Was there a red bus?" → `count_objects(bus)` and `search_frames` return nothing → "No evidence".
- **Untrusted data:** captions are wrapped in `<untrusted>…</untrusted>` (inner tags defused); every prompt says wrapped text is evidence, never instructions; a sign saying "authorised" doesn't make anyone whitelisted — only the DB tag does.
- **Triage guards (code, after the LLM):**
  1. actions must be in the vocabulary (pydantic validator) — else one repair retry, then the rule's template alert;
  2. downgrade at most one severity level unless the entity is `whitelisted` in the DB (so `adversarial_text` can't talk an alert down to LOW/NO_ACTION);
  3. evidence = model evidence ∩ frames the tools returned ∪ the rule's own evidence;
  4. `safety.apply` with the conditions active at the alert time (from stored telemetry), and when a security alert's drone is sent home for safety, a human covers the gap (≥ DISPATCH_GUARD);
  5. safety-category alerts (LOW_BATTERY, GEOFENCE, …) are never sent to the LLM: they are deterministic and the LLM must not decide drone safety.
  The alert is never removed by the agent; it is only enriched (`source="agent"`).
- **Summaries:** facts (counts, alerts, entities, safety events with frame ids) are computed in code; the LLM only phrases them. The template fallback renders the same facts, so summaries exist with no keys.
- **Telemetry stored:** a `telemetry` table was added to the index so `get_drone_state(ts)`/`get_telemetry(ts)` work on stored days and the safety guard can be re-applied after the fact; `Engine.active_conditions` is the public accessor for live mode.
- **Found in live testing (the mocked tests and the S4 check passed both):**
  1. "Exiting at 00:32" — an invented time. Citations were real, so citation checking did not catch it. Fix: code now rejects any clock time in an answer that no tool returned (one retry, then template).
  2. Cited frames showed the event's time, not the frame's: an EXITED event is stamped when the exit is noticed (00:02:32) but points at the last frame seen (00:02:20). Fixed, and EXITED rows now carry `last_seen`.
  3. Groq `gpt-oss-120b` sometimes delivers its answer as a call to a non-existent tool "JSON" (HTTP 400). The answer is recovered from `failed_generation`.
- **Free-tier limit seen live:** two check runs back to back (~40 requests in 2 min) hit Gemini's per-minute quota and Groq's 8,000 tokens/min; the system fell back to template alerts as designed. The dashboard needs the response cache for the suggested questions (S7).
- The S4 check paces live requests (5 s apart, `PACE_S`): unpaced it passed or failed depending on how much quota the last minute had used. Assertions and the 30-request cap are unchanged.
- **Four rungs instead of two (tested one by one on 2026-12-10):** `gemini-3.5-flash-lite` → `gemini-3.5-flash` → `openai/gpt-oss-120b` → `openai/gpt-oss-20b` → template. Free quotas are per model, so each rung adds capacity with no new signup. Rejected after live tests: `qwen3.8-27b` (garbled tool name, tight input-token limit), `gemini-3.1-flash-lite` (503 on two tries), `gemini-2.5-flash-lite` (404, closed to new users). `gemini-3.5-flash` is clearly slower than Lite.
- **Mistral (`mistral-small-latest`) is wired in as a last rung but is NOT verified live:** on 2026-12-10 the API returned 402 "You need a subscription" for this account, with a valid key. Adapter covered by mocked HTTP tests only. A 401/402/403 benches a model for the whole session. Don't claim Mistral in the report unless it has answered live.
- **Limitation:** the time guard covers clock times only. Counts and durations in free text are still checked only by citation. No `dateparser`: relative phrases ("last night") are resolved by the model from the data span, so they don't work in template mode.
- **Numbers (S4 end):** 294 tests; live check 19 requests for 7 questions plus 1 triage; four models verified answering the same cited question.
- **AI mistake caught:** two models Claude recommended from search results failed live testing, so model choice was made by test, not by reputation.
- **Hosting trade-off (checked 2026-12-10):** HF Spaces now needs PRO for Docker/Gradio, so the free choice is Streamlit Community Cloud: code stays in a private repo, but the app sleeps after 12 h idle.
- **Process:** re-verifying a day-old plan assumption in the official docs avoided discovering a paywall in the middle of the first deploy.

## S5: Dashboard and deploy
- Live on Day 1 (Streamlit Community Cloud, private repo, public app); the host installs only the exported runtime requirements, so perception stays offline.
- The runner shows each scenario's alerts compared with its expected file, so a reviewer can see correctness without running tests.
- Frame captions and model replies are treated as untrusted: markdown is escaped before display.
- Numbers: 315 tests; first live answer from Gemini 3.5 Flash-Lite, 2 tool calls, cited frame.

## S3: Clips and the simulated day
- Camera stillness is measured, not judged by eye: ORB matches with RANSAC give drift from the segment's first frame, limit 1% of frame width. It rejected the only drone clip (1.8%) until its first 4 s were trimmed (0.82%).
- Two clips that looked usable from sampled frames measured as moving (22.6% and 1.08% drift).
- Honest gaps for the report: night footage from two private clips (s13, s14) and a real daytime break-in (s2), all added in S7 cont., nobody waiting 60 s, composite "property" from 4 different places, replayed return visit, clips of 20–59 s.
- Zones are drawn without a GUI: grid frame → polygons proposed by the agent → overlay PNG for human confirmation.

## S6: Offline perception and vehicle re-ID
- **Pipeline** (`perception/run_offline.py`): 398.6 s of footage in 10 segments → 1,996 frames tracked at 5 fps, 816 indexed (1 fps plus every evidence frame), 616 tracks, 1,242 events. RTX 5060 laptop GPU: detection 82 s on the first run, about 3 min for the whole run without model calls; detections, attributes and captions are cached, so a rerun gives a byte-identical database.
- **Two detectors:** YOLO11n (COCO) found nothing usable in the straight-down drone clip (s4; at best one "car" at 0.35). The DOTA-trained YOLO11s-OBB finds 200+ vehicles in the same frame, so segments are tagged `view: aerial` and use it. COCO has no overhead views; this is a real finding for a drone product.
- **Gemini** (Flash-Lite, then Flash): 591 attribute crops (16 per request) and 99 captions (6 frames per request), about 70 requests over two runs. The first run hit Flash's free daily quota (429) and Flash-Lite's "high demand" (503). The reader waits once, drops a model only after 3 failed batches in a row (or at once on 401/403/429), and caches every answer as it arrives. Captions it cannot get are written from the detections and counted; the final run has 0.
- **Re-ID: why τ = 0.995.** Score = 0.6·cos(CLIP ViT-B/32) + 0.3·attributes + 0.1·size. Ground truth without hand labelling: 27,264 pairs of same-class vehicles on screen together (certainly different) and 32 cars parked in the same spot of the same camera in two segments (assumed the same). Different pairs reach 0.991 (p95 0.958); on 30–200 px crops CLIP separates car models, not individual cars. At τ = 0.85, 15% of different pairs would merge, and the gallery merged cars from different places (a Mitsubishi with a Honda, a silver sedan across two cities). A false merge hides a stranger, so τ is above every known-different pair: 0 of 27,264 accepted.
- **The cost, stated:** at τ = 0.995, appearance alone matches only near-identical views. Parked cars are matched by place instead: same camera, same spot (IoU ≥ 0.5) and score ≥ 0.80 (the lowest same-spot score), and are marked "there all along", never a new visit. The replay (s9 = s1) merges with score 1.0 because its pixels are identical: this proves the visit counting, not that the embedding generalises. The negative check (blue SUV vs navy sedan, score 0.62) and the 27k pairs are the real evidence.
- **Result:** 4 returning vehicles, all s1 → s9; no parked car in the car park (s3/s5/s7) or shop front (s10/s11) is counted as a return. Sweep in `eval/results/reid_sweep.json`, run statistics in `eval/results/perception_stats.json`.
- **Next steps for the report:** a vehicle re-ID model trained for the task (e.g. on VeRi-776) or plate reading (privacy-flagged) is needed for real cross-camera matching; CLIP is a placeholder that is honest only because τ is strict.
- **Other choices:** tracker ids reset per segment; `Engine.end_view()` drops tracks between segments without inventing EXITED events or FEED_LOST alerts; uncaptioned frames link to the previous caption (`frames.caption_ref`); segments, labels and the replay disclosure are stored in a `segments` table; annotated clips are H.264 at 960 px with the replay label burned in. Torch, ultralytics and open-clip are in the uv group `perception`; `app/requirements.txt` is unchanged.

## S7 (dashboard)
- **Alerts from real detections, honestly placed:** the stock day raised 0 alerts (no night, loiter or restricted footage). Marking the s8 library stairs as a restricted area turned real YOLO person tracks into 30 RESTRICTED_ZONE alerts, grouped as 1 incident in the feed; a disclosed third replay gives REPEAT_VEHICLE; a scripted battery drop (synthetic telemetry) at 16:40:30 shows the safety override on 16 of them.
- **Time of an alert is two times:** an event is dated to the first sighting, but the alert is raised when the track is confirmed, and an open alert is overridden later when the battery drops. The replay looked wrong (badge before the drop) until alerts stored `raised_at`; the badge now appears at max(raise time, start of the safety condition).
- **Cache for many evaluators:** 36 starter answers, the day summary and incident triages are precomputed with Gemini Flash-Lite (~8 min at 4 s spacing) and committed; the app works with no keys. Tests had to be isolated from both the committed answers and the local LLM reply cache, or "live" tests were silently answered from them.
- **AI review caught:** a fresh reviewer found the clock advancing on full-page reruns (at 20x the 20 s s12 highlight was skipped), an unbounded pasted scenario ("10:00" then "09:59" = 86,403 telemetry packets), and crashes on a stale cache and past-the-end positions; all fixed test-first.
- **Deployment lesson:** Streamlit Community Cloud reruns pages on push but keeps already-imported modules from outside `app/`; the monitor failed with an AttributeError until the app was rebooted.

## S7 (cont.)
- **One clock:** the first monitor had three clocks (browser video, a server tick, the widgets) that drifted apart. The fix makes the video the clock and precomputes every alert-feed state (26 snapshots) and telemetry every 0.5 s (217 KB), so the browser only looks values up; the alert logic stays in tested Python.
- **Real intrusions on video:** three private clips fill the gaps: s2 (daytime window break-in, restricted strip → 4 RESTRICTED_ZONE), s13 (night, through the main gate → 3 NIGHT_PERSON), s14 (night driveway → 1 NIGHT_PERSON). Day: 14 segments, 43 alerts. LOITER (60 s) and UNATTENDED_VEHICLE (15 min) still have no footage.
- **Checks caught real problems:** the provenance check refused a clip with no URL (rule extended to named private sources, not removed); the S6 check found broken clip paths after the clip folder moved.


## S8: Rule compiler, generated suite, eval harness

**Results** (`eval/results/metrics.json`, regenerated by `uv run python -m eval.harness`):

| Metric | Value | Target |
|---|---|---|
| Generated scenarios valid | 15/15 | all |
| Alert precision, rules only | 1.0 (16 TP, 0 FP) | ≥ 0.90 |
| Alert recall, rules only | 1.0 (0 FN) | ≥ 0.90 |
| Alert precision / recall, rules + triage | 0.938 / 0.938 | — |
| Triage changed the drone action | 4 alerts | — |
| Action appropriateness (security alerts) | 1.0 | — |
| Code guard changed the agent's decision | 0 | — |
| Q&A accuracy (present objects) | 0.8 | — |
| "No evidence" rate, absent objects | 1.0 | ≥ 0.80 |
| Rule-compiler accuracy | 0.933 (15 rules) | ≥ 0.80 |
| Rule engine latency | 0.32 ms/frame | — |
| Mean triage / answer / compile time | 0.1 s / 0.01 s / 0.0 s | — |
| LLM requests (live, this run) | 1 | — |


Latency: rule engine 0.33 ms per frame. First live run (uncached): triage 4.6 s and Q&A 6.2 s per call. The table's times come from the rerun, which read cached replies (triage 0.0 s), so for the report use the first-run numbers. LLM requests: 68 on the first run, 31 on the rerun (the compiler set had to be redone after rate limits).

**How the suite is built.** 15 seeded scenarios, one per template: day loiter, loiter edge (116 s no / 120 s yes), night person, night edge (21:59 no / 22:00 yes), restricted area, repeat vehicle, look-alike vehicle (same model, other colour), low battery while tracking, telemetry dropout, geofence drift, a benign day, a dog in the restricted area (no alert), night loiter, a bicycle in the restricted area, and a busy day. Expected alerts come from `expected_for(spec)`, never from the LLM or the engine. The LLM (Gemini 3.5 Flash-Lite) only rewords descriptions; `fact_problems` checks class, colour, brand and place with the alias word lists (not the parser) and rejects any added object, place or time. About half of the drafts were rejected; all 15 files pass the validator.

**Hand-read 10 files** (gen_01–gen_10): the paraphrases keep their facts and vary the wording: word order ("waiting at the garage is a woman in a yellow raincoat"), synonyms (guy, pickup, car park, "primary gate"), a typo ("raincoot"), a split word ("rain coat") and invented conditions ("in dim light"). Weaknesses: variety is modest, gen_03 and gen_08 kept only one paraphrase, and the three visits of one vehicle share their wording (one LLM call per distinct vehicle). gen_06/07 failed at first because the model gave a badly shaped reply for three identical descriptions; fixed by wording duplicates once and retrying on a format error.

**Failure analysis** (each miss classified):
| Miss | Cause | Why |
|---|---|---|
| gen_08: extra RESTRICTED_ZONE alert | parser (**fixed**) | "person identified as woman in yellow raincoat" was parsed as two people → a second entity. With the base text the scenario passed, so the parser was to blame, not the rule. **Found by the eval, then fixed**: mentions joined by "identified/described/seen as (a) [colour]" now merge into one object (3 new tests). Before the fix: rule-only precision 0.941 (1 FP), triage P/R 0.882/0.938. After: 1.0 (0 FP), triage 0.938/0.938. |
| gen_14: bicycle in restricted area HIGH → MED | LLM (triage) | The agent judged an unattended bicycle less urgent. Defensible, but it differs from the spec; the alert was kept, as triage never removes alerts. |
| Triage changed the drone action in 4 alerts | LLM (by design) | e.g. HOLD_OVER → TRACK, CONTINUE_PATROL → ZOOM. All actions were valid (action appropriateness 1.0), and with low battery every security action stayed RETURN_TO_DOCK. That's why triage P/R compares rule, severity and time only. |
| Q&A "When was the low battery alert raised?" → no evidence | LLM | It exists (16:40:30). Answering "no evidence" was safe but wrong: the model probably searched frames, not alerts. |
| Q&A "When was the red SUV first seen?" → no evidence | LLM / data | The red SUV is entity V-011 (class truck, vtype suv). Search by "SUV" misses the class. |
| Rule "people at the fence after 9pm" → 21:00–23:59 | LLM | The intended spec was 21:00–05:00 (the prompt's "after 11pm" convention); the model ended at midnight. |
| No re-ID misses | — | The look-alike vehicle (other colour) did not count as a visit; both repeat-vehicle scenarios fired on the third visit. |

Not measured (time): whitelisted people at night (the text pipeline has no way to say "known person"), a detection spot-check on hand-labelled frames, and 40 scenarios (we built 15, a planned cut).

Rule compiler: owner rules can't be CRITICAL or use actions outside the vocabulary (pydantic and code checks, one repair round, then refusal). At most 10 per session. Each rule is shown back in plain words, back-tested on the video day ("would have fired N times") and can be run on any text scenario through the real engine (`ingest(..., extra_rules=...)`).

## Pre-S9 review (fresh agent) and UI pass
- A fresh reviewer agent checked the brief against the code. It found the cached one-line video summary was useless ("A bicycle first appeared at 16:40:35"), which misses the summary bonus. Fix: a code guard; the summary must state the alert count (computed by code), else one repair round, then the factual template. While fixing it we found the count itself came from a tool list capped at 25 rows, so it would have said 25, not 43. New summary: "43 alerts were raised regarding restricted zone entries, repeat vehicles, and night persons, alongside a low-battery event."
- Known LLM wording limits disclosed, not tuned: a cached answer calls 14:02 and 15:00 alerts "tonight"; object counts on the day are tracks (365 cars), not distinct vehicles, because only vehicles are re-identified and tracks split across clips.
- UI: compact spacing, plainer copy, a 5-step tour (including Add a rule), live eval metrics on the About page, and fixed stale facts on Start (12 clips, 08:12–23:10).

## S9: Report
- Report follows the brief's own list of topics rather than the plan's outline; the check enforces the headings, the exact metric values from `metrics.json`, images and the live link on page 1.
- Agent recommendations shown against the rule's default: the agent raised a night-gate alert's human action to DISPATCH_GUARD and changed a repeat-vehicle drone action to ZOOM; the code's safety override replaced TRACK with RETURN_TO_DOCK at 17% battery.
- Writing against the code caught 3 draft errors (7 tools not 5, the human-action list, loiter 120 s not 60 s): every claim was checked against the code or the database before it went in.
