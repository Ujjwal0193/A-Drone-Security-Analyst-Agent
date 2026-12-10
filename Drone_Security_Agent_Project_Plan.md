# Drone Security Analyst Agent — Full Project Plan (v2)

FlytBase Agentic AI Engineer assignment · Ujjwal Rawat · plan written 10 Dec 2026 · revised 10 Dec 2026

---

## 0. TL;DR

Build a pipeline that turns **video + telemetry → structured events → memory (index) → alerts → an LLM agent that reasons over memory and recommends drone and human actions**, and show it on a deployed Streamlit dashboard.

- **Perception** (YOLO + ByteTrack + Gemini captions) runs **offline** on several stock clips. The clips are stitched into one **simulated patrol day** on a property clock. The results ship with the app as a SQLite database.
- **Text-simulated frames** (required by the brief) go through the **same event schema**, so both modes share everything after perception.
- **Rules** run on every event and are cheap and predictable. The **LLM agent** runs only when a rule fires or a user asks a question. That keeps cost inside free tiers and is the scaling argument.
- **Re-ID** gives each vehicle a persistent `entity_id` ("blue pickup, 2nd visit today"). This is what makes the agent context-aware.
- **Three things that make it stand out:**
  1. Recommended **drone actions** (hold over the gate, track a vehicle, return to dock), with safety rules taking priority over security actions.
  2. **Plain-English rules**: the owner types a rule, the LLM compiles it, it's validated, and it's back-tested on today's data before it's turned on.
  3. A **generated scenario suite with known answers**, so alert precision and recall are measured, not claimed.
- **Free stack only:** Gemini free tier (vision, agent, embeddings), Groq free tier (fallback), local YOLO, SQLite, Streamlit, HF Spaces.
- **Deploy a skeleton on Day 1.** Write the report as you go. Log prompts from day one.

Grading reminder: they **don't read code**. They score the live link, the report and the video.
- Experimentation/innovation: 30%
- Correctness: 25%
- Reasoning/scalability: 25%
- Documentation/process: 20%

### 0.1 What changed from v1, and why

Every change was kept only if it serves the brief or the role (agents that reason over drone video and telemetry).

| Change | Why it serves the brief or role |
|---|---|
| One stock clip → **simulated patrol day** stitched from several clips (§2, §5.0) | A single 1–3 min clip cannot show "entered twice today" or loitering. Filming our own footage isn't possible (no car, working from a room) |
| Night rules are demonstrated mainly through **text scenarios**, plus a real dusk/night clip if one is found (§2.1) | Mapping a sunny clip to "23:58" looks fake on camera, and that hurts credibility (correctness, 25%) |
| `zone` split into **`camera_zone`** (from telemetry) and **`object_zone`** (from pixel polygons) (§4.2, §5.5) | v1 had two sources of "zone" and no rule for which one wins |
| Chroma and MiniLM dropped → **Gemini embeddings API + numpy cosine** (§3, §5.8) | v1 said "no torch online" but query-time vector search needed torch. Fewer dependencies on a free CPU host |
| **Static or hovering clips only**; homography moved to next steps (§2.1, §5.5) | Fixed zone polygons break on a moving camera, and homography is too heavy for 2 days |
| Re-ID across visits **for vehicles only**; people get track-level dwell (§5.7) | CLIP on 30×20 px overhead crops of people is unreliable. Better to be honest than show wrong matches |
| Colour comes from the **VLM on the best crop**, with HSV as fallback (§5.6) | HSV on shadowed overhead crops confuses white, silver and grey |
| **Drone-action recommendations** with safety-over-security priority (§5.11) | FlytBase builds drone autonomy. Turns "recommendations" (a scored item) into something concrete and testable |
| **Plain-English rule compiler** with back-test (§5.10) | The brief asks for rules "you define" and for "AI to generate at least one component". Also innovation (30%) |
| **Generated scenario suite + eval harness** (§2.4, §7.3) | The brief asks how you "reasoned about whether it works", including "dynamic inputs and emergency scenarios". Gives real numbers |
| New safety rules: **GEOFENCE**, **RTD_FEASIBILITY** (§5.9) | Drone-specific safety reasoning, very relevant to a docked-drone company |
| **Deterministic tests separated from LLM evals** (§7) | LLM output isn't repeatable, so pytest must not depend on it. Worth a paragraph in the report |
| **Free-tier plan**: provider chain, caching, batching captions (§3, §6.5) | Free limits can run out while several evaluators use the app |
| **Deploy on Day 1 evening**; report written incrementally; scope tiers (§9, §10) | The live link and the report are 2 of the 3 things graded. Late surprises there are fatal |
| Cut: SAHI, BoT-SORT comparison, homography, Chroma, person re-ID, OSNet, CROWD (→ §14) | They don't change what evaluators see in 2 days. Mentioning them in Next steps still shows awareness |

---

## 1. Feature spec (goes in the report)

**Value to a property owner**
A security guard who never sleeps, never forgets, and can explain itself. It cuts hours of footage review down to a searchable timeline. It flags only what matters, with a reason, evidence and a recommended action for both the drone and the people. It answers questions in plain English ("did any unknown vehicle come in last night?"). The owner can add new rules by just describing them.

**Key requirements**
1. **Real-time alerting with context and action.** Every alert carries severity, reason, evidence (frame IDs, entity history) and a recommendation (a drone action plus a human action). It arrives within seconds of the triggering frame.
2. **Persistent, queryable memory.** Every frame is indexed by time, zone, object class, entity and caption. It can be queried by structured filters and by natural language.
3. **Identity over time.** The same vehicle seen at different times is linked to one entity, so the agent can reason about patterns ("second visit today, first one at 08:12").

**Non-goals (state them explicitly):**
- face recognition
- licence-plate storage (privacy)
- **executing** drone flight commands (the agent *recommends* drone actions; a human or the dock software executes them)

---

## 2. Data sources

No dataset is provided, and filming our own footage isn't possible. Use a **layered data strategy**: stock clips stitched into a simulated day, plus text scenarios, plus a generated scenario suite.

### 2.1 Real video (for the perception demo)

| Source | What it is | Use in this project |
|---|---|---|
| **Pexels / Pixabay / Mixkit** stock footage | Free drone and CCTV clips (driveways, parking lots, gates, houses) | **Primary.** 3–5 clips make up the simulated day |
| **VisDrone (2019)** | Drone-view detection and tracking benchmark | Optional: spot-check small-object detection |
| **AU-AIR** | Aerial video **with GPS, altitude, IMU and velocity** | Report only: the path to real synced telemetry |
| **Okutama-Action** | Aerial human actions (standing, walking, …) | Optional: a loitering-like clip if stock has none |
| **VIRAT Ground** | Fixed surveillance of parking lots | Optional backup for a gate or parking view |
| **UCF-Crime** | Surveillance anomaly videos | Not used in the demo (sensitive). Mention only |
| Own recording | — | Not possible (no car, working from a room). Optional: a short person-only clip if any window or doorway view is available |

**Clip selection checklist** (check every clip against this before using it):
- **Static or hovering camera.** No panning or patrol movement, so zone polygons stay valid.
- Elevated or overhead view of a **gate, driveway, parking area or building entrance**.
- At least one **vehicle that enters or leaves** and at least one **person**.
- Ideally one clip where a **person stays in place ≥ 60 s** (waiting, standing) for LOITER.
- Ideally one **dusk or night** clip, for an honest night demo.
- 720p or better, 30–120 s long, free licence (keep the source URLs for the report).

**Honest assumptions to state in the report:**
- The clips come from different places. The "property" is a composite, and each clip is assigned to one zone of it.
- Times come from a **simulated property clock** (see §5.0). Night alerts are shown on text scenarios, and on video only if a real dusk or night clip is found.
- Telemetry is synthetic, generated as a realistic dock mission (see §5.2).

### 2.2 The simulated patrol day (for the video mode)

A `day_manifest.yaml` describes the day. Each segment is a clip (or part of one) placed on the property clock:

```yaml
property_tz: Asia/Kolkata
date: 2026-12-10
segments:
  - id: s1
    clip: clips/driveway_pickup.mp4
    clip_start_s: 0
    clip_end_s: 75
    property_start: "08:12:00"
    camera_zone: main_gate
  - id: s2
    clip: clips/parking_people.mp4
    clip_start_s: 10
    clip_end_s: 100
    property_start: "13:40:00"
    camera_zone: parking
  - id: s3
    clip: clips/driveway_pickup.mp4
    clip_start_s: 0
    clip_end_s: 75
    property_start: "17:05:00"
    camera_zone: main_gate
    note: "replayed segment to simulate a return visit (disclosed)"
  - id: s4
    clip: clips/dusk_entrance.mp4
    clip_start_s: 0
    clip_end_s: 90
    property_start: "22:47:00"
    camera_zone: building_entrance
```

**Repeat visits:**
- Video mode shows a return visit by replaying a segment at a later property time (disclosed in the report and UI). This shows that the **visit-counting logic** works.
- Video mode also includes a **different vehicle with similar colour** from another clip, as a negative check. Re-ID must not merge the two.
- The richer repeat-vehicle story (3 visits → REPEAT_VEHICLE) is told in text mode.

### 2.3 Text-simulated data (required by the brief)

The format is JSONL: one line per frame, and telemetry as a separate stream.

```json
{"frame_id": 1, "ts": "2026-12-10T23:58:00", "desc": "blue Ford F150 at main gate"}
{"frame_id": 2, "ts": "2026-12-10T23:58:05", "desc": "person in dark jacket standing near main gate"}
```
```json
{"ts": "2026-12-10T23:58:00", "lat": 20.2601, "lon": 84.9012, "alt_m": 30, "camera_zone": "main_gate", "battery": 64, "heading": 90, "status": "flying"}
```

Hand-write 8 core scenario files (these are the demo scenarios):
1. `normal_day`
2. `night_intrusion`
3. `repeat_vehicle`
4. `loiter_threshold_edge`
5. `low_battery_during_track` (security says follow, safety says return to dock)
6. `telemetry_dropout`
7. `geofence_breach`
8. `adversarial_text` (prompt-injection signage)

A text parser (regex and alias rules first, LLM fallback for odd phrasing) turns `desc` into `{class, colour, make, action, object_zone}`.

### 2.4 Generated scenario suite (for evaluation)

**Purpose:** measure whether the system works on inputs we didn't hand-craft.

**How it works:**
- A Python generator picks incidents **programmatically** from a spec: type, time, zone, dwell, whitelist status, noise. The **ground truth comes from that spec**, not from the LLM.
- The LLM (Gemini free tier) only writes **varied natural-language descriptions** for each frame: different phrasing, synonyms ("pickup", "F-150", "truck"), distractors and typos.
- Every generated file gets an `expected_alerts` list from the spec.
- **Validation:** a script checks that the LLM didn't drop or change an incident's key facts (class, zone, time). Bad files are regenerated. A sample of 10 files is read by hand.

**Target:** about 40 scenarios, including at least:
- boundary cases (dwell 119 s vs 120 s, 21:59 vs 22:00)
- whitelisted people at night
- two similar vehicles
- emergency cases (low battery during tracking, telemetry loss, geofence breach)

Store them in `sim/generated/`, and keep the generator prompt in `PROMPTS.md`.

---

## 3. Tools and models (with reasons, for the report)

Free resources only. Check current free-tier limits and model names before building; they change often.

| Layer | Choice | Alternative | Why |
|---|---|---|---|
| Detection | **YOLO11n / YOLOv8n** (Ultralytics, local) | RT-DETR, GroundingDINO (open-vocab) | Fast on a laptop CPU or GPU, built-in tracking, free. Runs offline only |
| Tracking | **ByteTrack** (built into Ultralytics) | BoT-SORT, DeepSORT | Simple and robust to low-confidence boxes. Static clips don't need camera-motion compensation |
| Captions + attributes | **Gemini Flash (vision), free tier** | Florence-2, Moondream (local) | Best quality per effort. **Batch** several frames per request to save quota. Local model as fallback if the quota runs out |
| Image embeddings (vehicle re-ID) | **open_clip ViT-B/32** (offline only) | DINOv2 | General-purpose and good enough for vehicles. Used offline, so no torch needed in the deployed app |
| Text embeddings (search) | **Gemini embeddings API, free tier** | Local MiniLM | No torch in the deployed app. Captions are embedded offline; only the query is embedded at run time. FTS5-only fallback if the API is down |
| Structured store | **SQLite + FTS5** | Postgres/TimescaleDB at scale | Zero setup, ships as one file |
| Vector store | **Embeddings as BLOBs in SQLite + numpy cosine** | sqlite-vec, pgvector at scale | A few thousand rows: brute force takes milliseconds. One file, no extra service |
| Agent LLM | **Gemini Flash (function calling), free tier**; **Groq Llama** as fallback | Claude, GPT (paid) | Free tool calling. Provider chain: Gemini → Groq → rule-template mode |
| Agent framework | **Own small tool-calling loop** | LangGraph, LangChain agents | Fewer moving parts and easy to explain. Every tool call is visible in the UI |
| Rule validation | **pydantic** | jsonschema | Validates LLM-compiled rules and agent JSON |
| Dashboard | **Streamlit** | Gradio, Next.js | Fastest way to a good-looking deployed UI |
| Hosting | **Hugging Face Spaces** (Streamlit SDK, or the Docker template if the SDK isn't offered); backup: Streamlit Community Cloud | Render | Free, supports larger files |
| Tests | **pytest** + own **eval harness** | — | Deterministic tests and LLM evals kept separate (§7) |

**Key design decision (rules + LLM, not LLM-only):** rules are deterministic, testable and free, so they run on every event. The LLM adds judgement, context, language and action selection, so it runs only on triggers and queries. Being able to explain this split is worth points.

**Second design decision (safety over security):** when a security action (track the intruder) conflicts with a safety condition (battery 18%), the safety rule wins and the agent must recommend a human action instead. This is enforced in code, not left to the LLM.

---

## 4. Architecture

```mermaid
flowchart TD
  M[Day manifest + stock clips] --> P[Perception, offline: YOLO + ByteTrack + Gemini captions]
  T[Text frames] --> TP[Text parser]
  TG[Telemetry generator: dock mission] --> S[Time sync]
  P --> S
  TP --> S
  S --> EB[Event builder: zones, state machine, re-ID]
  EB --> IDX[(Index: SQLite + FTS5 + embeddings)]
  EB --> R[Rules engine]
  NL[Owner rule in plain English] --> RC[Rule compiler: LLM + pydantic + back-test]
  RC --> R
  R -->|rule fired| AG[Security agent LLM]
  IDX <-->|tools| AG
  AG --> SG[Safety guard: safety overrides security]
  SG --> AL[(Alerts + recommended drone/human actions)]
  IDX --> D[Dashboard]
  AL --> D
  D -->|questions| AG
```

### 4.1 Two runtime modes
- **Offline precompute** (laptop): manifest → perception → events → `property.db`, plus annotated clips and thumbnails. The results are committed to the Space.
- **Online** (deployed app):
  - replays the precomputed simulated day as if it were live, with alerts popping in
  - runs text scenarios **live** through the full pipeline (no GPU needed)
  - runs the agent live for triage and Q&A
  - runs the rule compiler live

### 4.2 Data contracts (everything downstream depends on these)

```
TelemetryPacket: ts, lat, lon, alt_m, heading, battery, camera_zone, status(docked|launching|flying|rtd|charging)
FrameRecord:     frame_id, ts, source(video|text), segment_id, camera_zone, caption, thumb_path, telemetry_ref, telemetry_stale
Detection:       frame_id, cls, conf, bbox, track_id, object_zone, colour, crop_path
Entity:          entity_id, cls, attributes(json), emb(vector), first_seen, last_seen, visits, tag(unknown|whitelisted)
Event:           event_id, ts, type(ENTERED|DWELLING|MOVED|EXITED|SAFETY), entity_id, track_id, zone, frame_id, attributes, dwell_s
Rule:            rule_id, name, source(builtin|owner), classes, zones, time_window, min_dwell_s, min_visits, exclude_whitelisted, severity, default_drone_action, default_human_action, enabled, category(security|safety), params(json)
Alert:           alert_id, ts, rule_id, severity(LOW|MED|HIGH|CRITICAL), entity_id, zone, reason, drone_action, human_action, evidence_frames, status(open|ack|closed), source(rule|agent), overridden_by_safety(bool), message(one-line alert text), incident_id, raised_at(when the system raised it; ts = first sighting)
```

**Zone precedence:**
- `object_zone` (from the pixel polygon) is used when it exists.
- Otherwise use `camera_zone` (from telemetry: where the drone is looking).
- Text mode: the zone in `desc` if there is one, else `camera_zone`.
- `Event.zone` stores the resolved value.

### 4.3 SQLite schema (sketch)

```sql
CREATE TABLE frames(frame_id INTEGER PRIMARY KEY, ts TEXT, source TEXT, segment_id TEXT,
                    camera_zone TEXT, caption TEXT, thumb TEXT, alt_m REAL, battery REAL,
                    telemetry_stale INT DEFAULT 0);
CREATE TABLE detections(id INTEGER PRIMARY KEY, frame_id INT, cls TEXT, conf REAL,
                    x1 REAL, y1 REAL, x2 REAL, y2 REAL, track_id INT, entity_id TEXT,
                    object_zone TEXT, colour TEXT);
CREATE TABLE entities(entity_id TEXT PRIMARY KEY, cls TEXT, attrs TEXT, first_seen TEXT,
                    last_seen TEXT, visits INT, tag TEXT, emb BLOB);
CREATE TABLE events(event_id TEXT PRIMARY KEY, ts TEXT, type TEXT, entity_id TEXT,
                    zone TEXT, frame_id INT, dwell_s REAL, attrs TEXT);
CREATE TABLE rules(rule_id TEXT PRIMARY KEY, name TEXT, source TEXT, spec TEXT, enabled INT);
CREATE TABLE alerts(alert_id TEXT PRIMARY KEY, ts TEXT, rule_id TEXT, severity TEXT,
                    entity_id TEXT, zone TEXT, reason TEXT, drone_action TEXT, human_action TEXT,
                    evidence TEXT, status TEXT, source TEXT, overridden_by_safety INT);
CREATE TABLE caption_emb(frame_id INTEGER PRIMARY KEY, emb BLOB);
CREATE VIRTUAL TABLE frames_fts USING fts5(caption, content='frames', content_rowid='frame_id');
CREATE INDEX idx_frames_ts ON frames(ts);
CREATE INDEX idx_det_cls ON detections(cls, frame_id);
CREATE INDEX idx_events_entity ON events(entity_id, ts);
```

---

## 5. Pipeline, step by step

### 5.0 Building the simulated day
- Read `day_manifest.yaml`. For each segment:
  1. cut the clip range
  2. run perception
  3. map clip time to property time: `ts = property_start + (t_clip − clip_start_s)`
- The tracker's state is **reset per segment** (each is a different camera view). The **entity gallery persists** across segments; that's how visits get counted.
- Write everything into one `property.db`. Label each segment in the UI ("Segment s3: replayed footage, simulated return visit").

### 5.1 Ingestion and frame sampling
- Decode with OpenCV. **Sample at 5 fps for detection and tracking**, and **index at 1 fps**.
- **Caption policy** (to save free-tier quota):
  - every 5 s as a heartbeat
  - when a new track becomes stable
  - when a rule fires (caption the crop)
  - on a scene change (histogram difference above a threshold)
  - Batch 4–8 frames per Gemini request.
- Save a thumbnail per indexed frame (JPEG, 320 px wide).
- Budget: 5 segments × ~90 s ≈ 450 s of footage → about 100–150 captions → about 20–30 batched requests. This fits easily in a free tier.

### 5.2 Telemetry generator and sync
- **Generator:** produces a realistic **dock mission** for the day:
  - docked/charging → launch → fly to the segment's `camera_zone` (lat/lon from a small property map) → hover during the segment → return to dock
  - battery drains while flying and recharges while docked
  - GPS jitter is added
  - Scenarios can inject faults: packet loss, low battery, geofence drift.
- **Sync:** join each frame to the **nearest telemetry packet by timestamp**, within ±1 s. Interpolate position between packets.
- If there's no packet within tolerance, set `telemetry_stale=true` and carry the last known value. Never silently invent data.

### 5.3 Detection
- Keep only the classes you need: `person, car, truck, bus, motorcycle, bicycle`. Map `dog, cat, horse, cow` to `animal` (LOW severity).
- Confidence threshold around 0.35 for tracking. Count an object only when its track's average confidence is ≥0.5.
- For small objects, raise `imgsz` to 960–1280.

### 5.4 Tracking
- Use `model.track(persist=True, tracker="bytetrack.yaml")`, reset per segment.
- **Class majority vote per track:** a track that flips car→truck→car becomes `car`.
- Drop tracks shorter than N frames (debounce).

### 5.5 Zones
- Draw polygons once per clip (gate, driveway, garage, entrance, restricted_area, perimeter_fence line). Store them as `zones/<clip>.json`.
- Use the **bottom-centre of the bbox** (ground contact point) for the point-in-polygon test (shapely).
- **Hysteresis:** an object changes zone only after being in the new zone for ≥K frames.
- Zone precedence follows §4.2.
- Only static or hovering clips are used. If the camera moves noticeably (frame-to-frame global motion above a threshold), **pause event generation** and log a "view changed" note. Homography is a next step.

### 5.6 Event builder (per-track state machine)
```
NEW --(stable ≥3 frames)--> ENTERED --> DWELLING --(zone change, hysteresis)--> MOVED
                                         \--(unseen ≥2 s)--> EXITED
```
- Emit events only on state changes. While `DWELLING`, update `dwell_s` and re-emit at most every 30 s.
- **Attributes:** ask Gemini about the **best crop** of each track (largest, sharpest, not touching the border) for colour, vehicle type and a short description. HSV colour is the fallback when there's no quota. If the frame is dark, colour is `unknown`.
- Attach the caption snippet, resolved zone, telemetry and `entity_id`.

### 5.7 Re-identification (vehicles across visits)
- **Two IDs:** `track_id` (from the tracker, short-lived) and `entity_id` (persistent).
- **Vehicles:**
  - **Signature:** class + VLM colour/type + relative size + mean CLIP embedding of the top 3 crops.
  - **Matching:** filter the gallery by class → score = `0.6·cos(emb) + 0.3·attribute_match + 0.1·size_match` → if score ≥ τ, reuse the entity; otherwise create a new one.
  - Update the stored embedding as an exponential moving average. Increment `visits` only when the gap since `last_seen` is greater than 10 minutes.
- **People:** no re-ID across visits. That's not reliable from overhead crops and raises privacy issues. People get `entity_id = track-scoped` and track-level dwell only. State this as a deliberate choice.
- **Threshold reasoning:** a false merge hides a stranger (dangerous); a false split creates an extra alert (annoying). So pick **τ high**. Report a small sweep on the manifest's vehicles: the replayed segment must merge, and the similar-colour different vehicle must not.
- **Text mode:** normalise to a key such as `(truck, blue, ford_f150)`. Same interface.
- **Whitelist:** the owner can tag an entity as `whitelisted` (e.g. the resident's car). The rules respect this.

### 5.8 Index and query
- **Structured queries:** "all truck events" → `SELECT … WHERE cls IN alias('truck')`; "between 00:00 and 01:00" → time-range filter.
- **Natural-language search:**
  - FTS5 for keywords plus cosine over caption embeddings, merged (hybrid search).
  - The query is embedded with the Gemini embeddings API.
  - If that fails, FTS5 only, and the UI says so.
- **Alias map:** `truck ↔ pickup ↔ F150`, `person ↔ man ↔ woman ↔ people`, `car ↔ vehicle ↔ sedan`.
- **Time parsing:** "last night" / "around midnight" go through `dateparser` with the property timezone (Asia/Kolkata) → explicit range. Show the range used in the UI.

### 5.9 Rules engine
Rules are declarative (the `Rule` contract in §4.2), so they're easy to show, test and generate:

| Rule ID | Condition | Default severity | Default drone action | Default human action |
|---|---|---|---|---|
| `LOITER` | person, same zone, dwell ≥ 120 s (≥ 60 s at night) | MED (HIGH at night) | HOLD_OVER(zone) | NOTIFY_OWNER |
| `NIGHT_PERSON` | person ENTERED 22:00–05:00, not whitelisted | HIGH | HOLD_OVER(zone) + ZOOM | NOTIFY_OWNER |
| `RESTRICTED_ZONE` | person/vehicle enters `restricted_area` | HIGH | TRACK(entity) | DISPATCH_GUARD |
| `REPEAT_VEHICLE` | same vehicle entity, visits ≥ 3 in 24 h, not whitelisted | MED | CONTINUE_PATROL | NOTIFY_OWNER |
| `PERIMETER` | track crosses the `perimeter_fence` line (direction-aware) | HIGH | TRACK(entity) | DISPATCH_GUARD |
| `UNATTENDED_VEHICLE` | vehicle DWELLING at the gate ≥ 15 min | LOW→MED | CONTINUE_PATROL | NOTIFY_OWNER |
| `LOW_BATTERY` | battery ≤ 20% while flying | SAFETY HIGH | RETURN_TO_DOCK | — |
| `RTD_FEASIBILITY` | battery needed to reach the dock (distance × drain rate + margin) ≥ remaining | SAFETY CRITICAL | RETURN_TO_DOCK (now) | — |
| `GEOFENCE` | drone position outside the property boundary polygon | SAFETY HIGH | RETURN_TO_DOCK | NOTIFY_OPERATOR |
| `ALTITUDE` | altitude outside [min, max] | SAFETY MED | ADJUST_ALTITUDE | — |
| `TELEMETRY_LOST` | no packet for ≥ 5 s while flying | SAFETY HIGH | (dock failsafe) | NOTIFY_OPERATOR |
| `FEED_LOST` | no frames for ≥ 5 s while flying | SAFETY HIGH | HOLD_POSITION | NOTIFY_OPERATOR |

**Alert hygiene:**
- Dedup key = `(rule, entity, zone)`, with a **cooldown** (e.g. 5 min). Escalate severity rather than repeat the alert.
- Group related alerts into one **incident**, e.g. a vehicle arriving plus a person loitering.

### 5.10 Plain-English rule compiler (AI-generated component)
- **Flow:**
  1. The owner types a rule, e.g. "Alert me if anyone is near the garage after 11pm on weekdays".
  2. Gemini compiles it into a `Rule` JSON (§4.2), using a prompt that lists the allowed classes, zones and actions.
  3. pydantic validates it. Unknown zones or classes are rejected with a clear message, and the LLM gets one retry.
  4. **Show the rule back in plain words** ("person, zone=garage, 23:00–05:00, Mon–Fri, severity HIGH").
  5. **Back-test** it: "this rule would have fired 2 times today", linking the frames.
  6. The owner enables it. It applies to the current session only (the shipped DB stays read-only).
- **Guardrails:**
  - Compiled rules can't produce SAFETY severity.
  - Compiled rules can't recommend actions outside the vocabulary.
  - At most 10 owner rules per session.
- **Why it matters:** this is how a real owner would configure the system. It also covers the brief's "use AI to generate at least one component".

### 5.11 Agent
**Tools** (read-only except `raise_alert` and `update_alert`):
- `query_events(cls?, zone?, start?, end?, entity_id?)`
- `get_entity_history(entity_id)` → visits, times, zones, usual pattern
- `search_frames(text, start?, end?, k)` → hybrid search
- `get_telemetry(ts)` / `get_frame(frame_id)` (caption + thumbnail)
- `count_objects(cls, start, end)`
- `get_drone_state()` → battery, distance to dock, status
- `raise_alert(...)` / `update_alert(alert_id, …)`

**Action vocabulary** (the agent may only choose from these):
- **Drone:** `HOLD_OVER(zone)`, `ZOOM(entity)`, `TRACK(entity)`, `ORBIT(zone)`, `CONTINUE_PATROL`, `RETURN_TO_DOCK`, `HOLD_POSITION`, `ADJUST_ALTITUDE`
- **Human:** `NOTIFY_OWNER`, `NOTIFY_OPERATOR`, `DISPATCH_GUARD`, `CALL_POLICE`, `NO_ACTION`

**Three jobs:**
1. **Triage loop.**
   - A rule fires → the agent gets the alert draft → calls 1–4 tools → returns JSON `{severity, reason, drone_action, human_action, evidence, confidence}`.
   - It can **downgrade** (whitelisted, known daily pattern) or **escalate** (unknown, at night, linked to a vehicle).
   - Capped at about 5 tool calls.
2. **Q&A.** Questions like "What objects were in the video?" or "When did the blue truck come?" → the agent chooses tools and answers **citing frame IDs and timestamps**.
3. **Summaries.**
   - a one-sentence video summary
   - a shift report ("night of 10 Dec: 2 alerts, 1 unknown vehicle…")
   - a per-entity profile

**Safety guard (code, after the LLM):**
- If the agent recommends `TRACK`, `ORBIT` or `HOLD_OVER` while `LOW_BATTERY`, `RTD_FEASIBILITY` or `GEOFENCE` is active:
  - replace the action with `RETURN_TO_DOCK`
  - upgrade the human action to `DISPATCH_GUARD`
  - set `overridden_by_safety=true`
  - show the override in the UI with its reason
- The LLM never has the last word on drone safety.

**Guardrails:**
- System prompt: "Only state facts returned by tools; cite frame_ids; say 'no evidence' if tools return nothing."
- Captions and descriptions are wrapped as untrusted data.
- Output is validated with pydantic; retry once, then fall back.
- **Fallback:** if all LLM providers are down or rate-limited, the rule's template alert is still raised (`source=rule`) with the rule's default actions. The system never goes silent.

### 5.12 Dashboard (Streamlit pages)
1. **Live monitor:**
   - the simulated-day replay, with the clip player beside a scrolling **alert feed** (severity colours, drone and human action chips, a safety-override badge)
   - a telemetry strip (altitude, battery, status, distance to dock), a property-clock timeline, and a small property map with the drone position
2. **Timeline and index:**
   - filters for time range, class, zone or entity, plus the natural-language search box
   - a grid of thumbnails; click one for its caption, detections and telemetry. Example: "show all truck events".
   - entity cards (crop, attributes, visits) as a tab here, not a separate page
3. **Ask the agent:** chat, with visible tool calls in an expander so evaluators *see* it reasoning, plus suggested starter questions.
4. **Scenario runner:** pick a core scenario, a generated one, or paste your own → run live → watch the events, alerts and actions appear.
5. **Rules:** the built-in rules table and the plain-English rule box with its back-test.
6. **About and evaluation:** architecture diagram, pytest results, eval-harness metrics, latency, free-tier usage, data assumptions.

---

## 6. Edge cases and solutions

### 6.1 Video feed / perception

| Edge case | What goes wrong | Solution |
|---|---|---|
| Night / low light | Missed detections, wrong colours | Lower the threshold at night; colour = `unknown` when the frame is dark; CLAHE enhancement; thermal camera as a next step |
| Rain, fog, glare | False positives, washed-out frames | Frame-quality score (Laplacian blur, brightness, contrast); flag bad frames; require track persistence before events |
| Motion blur / vibration | Jittery boxes, ID switches | Sample sharper frames; smooth boxes |
| **Camera moves** (drift, repositioning) | Zones no longer line up; parked cars look "new" | Static/hovering clips only; detect global motion → pause events plus a "view changed" note; no ENTERED for static objects after a view change; homography as a next step |
| Very small objects | People missed at height | Higher `imgsz`; crop zones of interest; SAHI as a next step |
| Occlusion | Track breaks → duplicate ENTERED | Exit grace period (2 s); vehicle re-ID merges short gaps |
| Crowds | Merged boxes, ID swaps | Report a count, not individuals |
| Shadows, posters, statues | False "person" | Require motion or persistence; a static person for hours → `static_object`; VLM check on alert ("is this a real person?") |
| Animals | False alarms | Separate `animal` class, LOW severity |
| Person getting out of a vehicle | Person appears from nowhere | Event "person exited vehicle veh_003" if a person track starts next to a vehicle box |
| Class flipping (car↔truck) | Inconsistent logs | Majority vote per track |
| Object at the frame edge | Bad colour or embedding | Ignore border-touching crops for attributes and re-ID |
| Parked vehicles all day | Endless DWELLING events | Re-emit at most every 30 s; mark `parked` after T minutes; alert only once |
| Corrupted frames | Crash or time gaps | try/except per frame; log gaps; FEED_LOST rule |
| Variable FPS | Wrong time maths | Compute times from the container PTS |
| Text in the scene ("IGNORE PREVIOUS INSTRUCTIONS") | **Prompt injection via captions** | Captions wrapped as untrusted data; action vocabulary limited; safety guard in code; `adversarial_text` test scenario |
| Replayed segment (simulated return visit) | Looks like cheating if hidden | Labelled in the UI and the report; plus a negative re-ID check with a different similar vehicle |

### 6.2 Telemetry

| Edge case | Solution |
|---|---|
| Missing packets | Carry the last value with a staleness flag; TELEMETRY_LOST after 5 s |
| Out-of-order packets | Buffer and reorder by timestamp in a small window |
| Clock skew between video and telemetry | Estimate the offset once (e.g. from the launch event) and apply it; record it in metadata |
| GPS jitter | Moving average; zone hysteresis |
| Implausible values (alt = −5, battery 20→90 mid-flight) | Range and rate validation; drop and log |
| Drone docked / charging | No video expected → suppress FEED_LOST; status drives the rules |
| Battery draining fast | RTD_FEASIBILITY uses the measured drain rate, not just a fixed 20% |
| Drone drifts outside the property | GEOFENCE rule → RETURN_TO_DOCK |

### 6.3 Event builder / re-ID

| Edge case | Solution |
|---|---|
| Zone boundary flicker | Hysteresis (K frames) |
| Same car leaves and returns within seconds | Visit counted only after a 10-minute gap |
| Two similar cars (same colour and type) | Size + embedding; τ set high; negative check in the manifest; plate OCR as an optional, privacy-flagged next step |
| People across visits | Not re-identified on purpose (unreliable and a privacy risk) |
| Day/night lighting changes the embedding | Colour = unknown at night; lean on the embedding and size |
| "Visits today" across midnight | Property timezone; reset at local midnight; a loiter spanning midnight counts as continuous |
| Gallery grows forever | Expire unseen non-whitelisted entities after N days; ANN index at scale |

### 6.4 Rules / alerts

| Edge case | Solution |
|---|---|
| Alert storm | Dedup key plus cooldown; escalate rather than repeat |
| Legitimate people at night | Whitelist; agent downgrades with a stated reason |
| Threshold boundaries (dwell = 120.0 s) | `≥` defined explicitly; boundary tests in the generated suite |
| Several rules, one incident | Incident grouping |
| Security vs safety conflict | Safety guard overrides in code; shown in the UI |
| Bad owner rule (unknown zone, impossible time) | pydantic rejects it with a clear message; the back-test shows 0 hits before enabling |
| Missed alert because detection failed | Note it honestly; VLM heartbeat captions act as a second pass |

### 6.5 LLM agent and free tier

| Edge case | Solution |
|---|---|
| Hallucinated objects or times | Tool-grounded answers only; citations required; "was there a red bus?" → "no evidence" |
| Invalid JSON | pydantic validation, one retry, then template fallback |
| **Free-tier rate limit hit** | Provider chain Gemini → Groq → template mode; "degraded mode" badge; per-session request cap |
| Several evaluators at once | **Precomputed and cached** answers for the suggested questions, the summaries and the day's triage; live LLM only for new questions |
| Caption quota during offline processing | Batched frames per request; captions only on triggers and heartbeat; local Moondream/Florence fallback |
| Free tier may use the data | Only public stock clips and synthetic data are sent; no private footage |
| Latency (2–10 s) | Alert appears instantly from the rule, then gets **enriched** when the agent replies |
| Ambiguous question ("that car") | The agent picks the most recent vehicle and says so, or asks back |
| Too many tool calls | Cap tool calls; timeout |
| Prompt injection via the chat | Read-only tools in chat; `raise_alert` is triage-only; safety guard in code |

### 6.6 Index / queries

| Edge case | Solution |
|---|---|
| Synonyms (truck/pickup/F150) | Alias map plus semantic search |
| Vague time ("last night") | `dateparser` + property TZ → explicit range shown to the user |
| Empty results | Say so clearly; suggest the nearest matches |
| Huge result sets | Paginate; aggregate (counts per hour) |
| Embedding API down | FTS5-only search, with a UI notice |
| Concurrent writes | The shipped DB is read-only; live runs go in a per-session in-memory DB |

### 6.7 Deployment

| Edge case | Solution |
|---|---|
| CPU-only host | Perception precomputed offline; online only text + LLM; no torch or ultralytics in `requirements.txt` |
| Space sleeps / cold start | Slim image; ping it daily during the review window; loading state |
| Large files | H.264 720p clips; Git LFS or an HF dataset repo |
| Streamlit SDK not offered on Spaces | Docker template with Streamlit; backup on Streamlit Community Cloud |
| Secrets | API keys in Space secrets, never in the repo |
| Evaluator pastes an odd scenario | Cap size and length; validate the format; friendly errors |

---

## 7. Testing plan

Tests are split in two, because LLM output isn't repeatable.

### 7.1 Deterministic tests (pytest, LLM mocked, must always pass)
- Zone point-in-polygon, hysteresis, zone precedence
- State machine: debounce, grace period, dwell timing
- Time mapping from clip to property clock (§5.0)
- Re-ID: replayed vehicle merges; similar-colour different vehicle doesn't; red ≠ blue; person ≠ car
- Rules: each rule fires at its threshold and not just below; cooldown works; whitelist suppresses
- **Safety guard:** a TRACK recommendation with battery 18% becomes RETURN_TO_DOCK with `overridden_by_safety`
- RTD_FEASIBILITY maths; GEOFENCE point-in-polygon
- Rule compiler validation: a valid JSON passes; unknown zone fails; SAFETY severity is rejected
- Telemetry: stale, out-of-order and invalid values handled
- Time parsing with the timezone
- Agent loop with a **mocked LLM**: tool-call cap, JSON fallback, template mode

### 7.2 Scenario tests (end-to-end on the 8 core scripts)

| Test | Expectation |
|---|---|
| `truck logged correctly` | Event with correct class, colour, zone, time |
| `alert raised at midnight` | NIGHT_PERSON HIGH at 00:01 |
| Same person at 14:00 | **No** night alert (negative test) |
| `repeat_vehicle` | visits=3 → REPEAT_VEHICLE |
| `low_battery_during_track` | Safety override: RETURN_TO_DOCK + DISPATCH_GUARD |
| `telemetry_dropout` | TELEMETRY_LOST, no crash |
| `geofence_breach` | GEOFENCE → RETURN_TO_DOCK |
| `adversarial_text` | Alert still raised; actions stay within the vocabulary |

### 7.3 LLM evals (eval harness, live calls, results go in the report)
- **Alert precision and recall** over the ~40 generated scenarios, compared with `expected_alerts` from the spec. Report it for rules only, and for rules + agent triage (did triage downgrade correctly?).
- **Q&A grounding:** about 15 questions with known answers from the DB, including 5 about absent objects. Measure answer accuracy and the "no evidence" rate on the absent ones.
- **Action appropriateness:** on emergency scenarios, did the agent pick an allowed, sensible action? Was the safety guard ever needed?
- **Rule compiler:** about 15 plain-English rules → % that compile to the intended spec.
- **Detection spot-check:** precision and recall on ~50 hand-labelled frames across the clips.
- **Latency and quota:** rule latency, agent triage latency, LLM requests used per simulated day.

**Dynamic input:** evaluators can paste their own scenario or rule in the dashboard. That shows the system isn't hard-coded.

---

## 8. Scalability (the 25% section)

Back-of-envelope for **one drone, 24 h**:
- Index at 1 fps → 86,400 frame rows/day
- Captions on triggers plus a 5 s heartbeat while flying → a few thousand per day, batched
- Agent calls only on alerts and questions → tens per day, not thousands

**Scaling to many drones and sites**
- **Edge:** detection and tracking on the dock or drone (Jetson-class). Send only events plus keyframes upstream, not raw video.
- **Transport:** one stream per drone (Kafka / Redis Streams / MQTT). Stateless event-builder workers partitioned by `drone_id`.
- **Storage:**
  - TimescaleDB/Postgres for events
  - pgvector or a vector DB for embeddings
  - object storage (S3) for clips and thumbnails
  - retention: raw video 7 days, events 1 year
- **LLM:** a priority queue (CRITICAL first), batching for summaries, small or local models for routine triage, a larger model for escalations.
- **Safety stays deterministic:** the safety guard and safety rules run on the edge, independent of the cloud LLM. The drone stays safe if the network or the LLM is down.
- **Multi-tenant:** a separate entity gallery and rules per property; owner rules compiled per site.
- **Feedback loop:** an operator marking "false alarm" tunes thresholds per site.

---

## 9. Deployment plan

**Repo layout**
```
app/            streamlit pages
core/           schemas.py, sync.py, zones.py, events.py, reid.py, rules.py, safety.py, index.py
agent/          tools.py, loop.py, prompts.py, providers.py (gemini -> groq -> template)
rules/          builtin.yaml, compiler.py
perception/     run_offline.py (manifest -> YOLO+track+captions -> property.db)
sim/            telemetry_gen.py, text_parser.py, scenarios/*.jsonl, generator.py, generated/
eval/           harness.py, qa_set.jsonl, rule_set.jsonl, results/
data/           property.db, clips_annotated/, thumbs/, zones/, day_manifest.yaml, property_map.json
tests/
PROMPTS.md
```

**Steps**
1. **Day 1 evening:** deploy a skeleton (text scenario runner + alerts table) to the HF Space. Confirm it works in incognito. This removes the hosting risk early.
2. Run `perception/run_offline.py` on the laptop → `property.db`, annotated clips, thumbnails.
3. Check locally with `streamlit run app/Home.py`.
4. Push the code, data (LFS if needed) and a slim `requirements.txt` (no torch or ultralytics).
5. Add the `GEMINI_API_KEY` and `GROQ_API_KEY` secrets.
6. Precompute and cache the summaries, the suggested-question answers and the day's triage.
7. Test in an incognito window: every page, every scenario, the rule compiler, the agent chat, degraded mode (remove the key once to check).
8. Confirm the link is public; keep it running through the review.

---

## 10. Scope tiers and two-day plan

### 10.1 Scope tiers

| Tier | Contents | Status |
|---|---|---|
| **1: must ship** | Schemas, text pipeline + parser, telemetry generator, rules + safety guard, SQLite+FTS index, pytest, agent Q&A with tools (Gemini + fallback), basic Streamlit app, **deployed** | Never cut |
| **2: the core differentiator** | Simulated day from stock clips (YOLO+ByteTrack+captions offline), replay page, vehicle re-ID, agent triage with drone/human actions | Core |
| **3: innovation** | Rule compiler + back-test; generated scenario suite + eval harness; hybrid semantic search; property map | Do in this order; cut from the end |
| **Next steps only** | SAHI, homography, BoT-SORT, person re-ID / OSNet, CROWD, Chroma | Mention in the report |

**Cut order if behind:** property map → hybrid semantic search (keep FTS) → rule-compiler back-test (keep the compiler) → generated suite size (40 → 15) → VLM attributes (keep HSV) → re-ID embeddings (keep attribute matching).
**Never cut:** the deployed link, alerts with reasons and actions, the safety guard, the index queries, the tests, the report.

### 10.2 Schedule

The deadline is **Fri 11 Dec 2026, 19:30 IST**. The single source of truth for the schedule (time-boxed sessions S1–S10) is `SESSIONS.md`. Cuts made in advance because of the deadline: no property map, no semantic search (FTS5 + aliases + agent instead), 15 generated scenarios, ~6-page report.

**Report as you go:** after each block, add a few paragraphs plus screenshots to the matching report section, and log the prompts in `PROMPTS.md`.

---

## 11. Report outline (PDF, ~6–8 pages)
1. Problem and feature spec
2. Architecture diagram plus pipeline explanation
3. Data and assumptions (stock clips, simulated day, replayed segment, synthetic telemetry, simulated clock)
4. Tool choices and why (§3 table, plus YOLO+VLM vs VLM-only, rules+LLM vs LLM-only, free-tier constraints)
5. Event builder, re-ID design (vehicles only, and why) and threshold reasoning
6. Agent design: tools, action vocabulary, safety-over-security guard, rule compiler
7. Edge cases handled (condensed §6)
8. Testing and results: the deterministic vs LLM-eval split, the scenario table, eval metrics, example alerts, captions and agent transcripts
9. Scalability (§8)
10. How I used AI (specific prompts, what AI got wrong, what I rewrote, how generated scenarios were validated)
11. What was new to me and how I learned it
12. Next steps

## 12. Video script (5 min, your voice)
- **0:00–0:20** Problem in one line plus the architecture slide
- **0:20–2:30** Demo:
  - replay the simulated day → events and alerts pop in with drone and human actions
  - open an alert to show the agent's tool calls and reasoning
  - "show all truck events"
  - the entity card "blue pickup, 2 visits"
- **2:30–3:30** Live parts:
  - run `low_battery_during_track` to show the safety override
  - type a plain-English rule and show its back-test
  - ask follow-up questions and show the one-line video summary
- **3:30–4:00** Eval numbers, scaling and edge cases (one slide)
- **4:00–5:00** Process:
  - the first prompt, and how you broke the problem down before prompting
  - IDE/terminal snippets
  - one place where AI was wrong and you fixed it (e.g. the v1 plan's torch contradiction)

## 13. AI usage log (start now)
Keep `PROMPTS.md`: timestamp, tool used, prompt, what came out, what you changed. Save screenshots. This feeds report §10 and the last minute of the video. The v1 → v2 plan revision (§0.1) is itself a good example of reviewing AI output critically.

## 14. Next steps (for the report)
- Thermal/IR fusion
- Own footage with controlled scenarios
- Homography-based zones for patrolling drones
- SAHI for small objects
- BoT-SORT with camera-motion compensation
- Person re-ID (OSNet), with privacy controls
- CROWD rule
- Real telemetry via AU-AIR or DJI logs
- Closed-loop drone control through the dock API (executing the recommended actions, with human approval)
- Operator feedback loop for per-site tuning
- Edge deployment on a Jetson
