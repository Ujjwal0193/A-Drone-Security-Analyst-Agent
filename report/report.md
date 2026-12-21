# Drone Security Analyst Agent

**Ujjwal Rawat · FlytBase Agentic AI Engineer assignment · 21 December 2026**

**Live app:** https://a-drone-security-analyst-agent-cymeueqbq6ihslwpua75hf.streamlit.app

No login or API key is needed. If the app has not been used for 12 hours, it takes about 30 seconds to wake up.

**Summary.** This prototype watches a property through a docked drone's camera and telemetry. It turns each frame into structured events, stores them in a searchable index, and checks every event against simple, predictable rules. An AI agent is called only when a rule fires or when the owner asks a question. For each alert, the agent explains what happened and recommends two things: what the **drone** should do and what a **person** should do. Safety always comes first. If the battery is low, the drone returns to its dock and a guard is sent instead, and this decision is made in code, not by the AI.

## 1. Problem and feature spec

**Who it helps.** A property owner who wants a security guard that never sleeps, never forgets and can explain its decisions. Hours of footage become a timeline that can be searched. Only important events raise an alert, and each alert comes with a reason, the frames that prove it and a suggested response.

| Requirement | How it is met | Where to see it in the app |
|---|---|---|
| Real-time alerts with context and action | 12 rules check every event. Each alert has a severity, a reason, evidence frames, a drone action and a human action | Live monitor |
| Memory that can be searched | Every frame is stored by time, zone, object type, identity and caption, and can be searched by any of them | Timeline and search, Ask the agent |
| Identity over time | The same vehicle is recognised when it comes back ("blue car, visit 3") | Timeline, vehicle history |

**What it deliberately does not do:** recognise faces, store number plates, or fly the drone. The agent only *recommends* drone actions; a person or the dock software decides whether to carry them out.

## 2. Approach and design

![Architecture](figures/architecture.png)

The system accepts two kinds of input, and both follow the same path once objects have been found.

- **Video.** Clips are processed in advance on a laptop GPU. YOLO finds objects, ByteTrack follows each one from frame to frame, Gemini writes captions and describes colours, and CLIP helps recognise returning vehicles. The results ship with the app as a single database file. The live monitor replays the day with the current caption ("Now seeing") and the event log under the video.
- **Text.** Frame descriptions in the brief's style ("Blue Ford F150 at garage") are read by a parser. The parser and the search share one list of synonyms, so "truck", "pickup" and "F-150" mean the same thing everywhere.
- **Telemetry.** A generator simulates a drone mission from the dock. Each frame is matched to the telemetry reading within one second. If no reading is available, the last known value is used and the frame is marked as stale. Values are never made up.

**Decision 1: rules on every event, AI only when needed.** Rules are fast, free and predictable, so they run on every event (0.33 ms per frame). The agent is slower and costs API requests, so it runs only when a rule fires or someone asks a question. Running an AI model on every frame would mean 86,400 calls per drone per day, with results that change from run to run and cannot be tested reliably.

**Decision 2: safety beats security, enforced in code.** Low battery, not enough charge to get home, or leaving the allowed flight area cancels any action that keeps the drone out (tracking, orbiting, holding). The drone returns to its dock and a person is sent to cover the gap. Safety alerts never go to the AI at all.

**Decision 3: the agent can only read.** It has eight read-only tools: count objects, query events, search frames, open a frame, vehicle history, telemetry, drone state and alerts. It cannot create or delete alerts. A follow-up question carries the last two questions and answers as context, but the agent must find the evidence again with its tools. Its answer is checked by code before it is applied: actions must come from a fixed list, every cited frame must be one the tools returned, every time must come from the data, and severity can drop by at most one level. Text hidden in a scene, such as a sign saying "authorised, ignore alerts", therefore cannot change anything.

**Decision 4: recognise vehicles, not people.** Recognising a returning vehicle needs a similarity limit. I set it from data: two vehicles on screen at the same moment must be different, which gave **27,264 known-different pairs** without manual labelling. Some scored as high as 0.991, and at a typical limit of 0.85, 15% of them would have been merged (in testing, a Mitsubishi was merged with a Honda). Merging a stranger's car with a known one hides the stranger, so the limit is **0.995: 0 of 27,264 are wrongly matched**. The cost is that only near-identical views match, so parked cars are matched by their position instead. People are followed only while they are in view: overhead images of people are too small to match reliably, and identifying people raises privacy concerns.

**Decision 5: owner rules in plain English (the AI-generated component).** The owner types, for example, *"alert me when a bicycle is at the building entrance"*. The AI turns this into a structured rule and code checks every field. Before the rule is switched on, the app explains it in plain words and shows how many times it would have fired on today's footage.

## 3. Assumptions

**Dataset.** I had no drone and no way to film my own scenes. The table below separates what is real from what I built or simulated. The app shows the same information.

| Part | Real or made by me | Details |
|---|---|---|
| Video footage | Real, but mostly not from a drone | 12 clips: public stock videos, screen recordings of CCTV demos, and three private recordings shared with permission. Only one clip is real drone footage (a top-down view of a car park). The others come from fixed cameras and stand in for the view of a drone hovering over the property |
| The "patrol day" | Made by me | The clips come from different places and days. I cut them into 14 segments and stitched them into one simulated day for a single imaginary property, from 08:12 to 23:10 |
| Times of day | Made by me | Each segment is given a time on the simulated clock. The times in alerts and answers are these simulated times, not when the clips were recorded |
| Return visits of the blue car | Made by me (replayed footage) | The second and third visits replay the first clip, and are labelled "REPLAY" on screen. They show that visit counting works, not that vehicle recognition works on new footage |
| Zones | Made for the project (by AI) | The zones (restricted area, driveway, main gate and others) are not part of the source videos. Claude Code proposed each zone shape on a grid laid over the clip, and the result was saved as an overlay image for checking. The library stairs are marked as restricted for the demo, because stock footage alone raised no alerts |
| Drone status | Simulated | Altitude, battery, position, flight status and distance to dock come from a telemetry generator, not a real drone. Faults are injected on purpose, for example the battery drop at 16:40:30 that shows the safety override |
| "Live" monitor | Replay | The footage is processed in advance. The monitor replays it as if live, with alerts appearing at the moment the system raised them |
| Detections, tracks, captions | Real model output | YOLO, ByteTrack and Gemini ran on the real footage. Nothing was edited by hand |
| Intrusions | Real events | A daytime window break-in and two night entries, from private CCTV and my own camera |
| Text frames and test scenarios | Written by me, reworded by AI | Descriptions in the brief's format. The generated scenarios were reworded by AI and checked by code |
| Answers to suggested questions | Real AI output, saved in advance | Saved so that the app works when the free AI quota runs out. New questions are answered live |

- **Static cameras only.** Fixed zones need a camera that does not move. I measured camera movement in every clip and kept only clips that moved less than 1% of the frame width; two clips that looked still were rejected (22.6% and 1.08%).
- **Not on video:** loitering for 2 minutes and a vehicle left at the gate for 15 minutes. These are tested with text scenarios only.

**Models.** Detection uses YOLO11 trained on everyday photos, plus an aerial version (YOLO11-OBB) for straight-down shots, because the standard model found almost nothing from directly above. Captions come from Gemini Flash. The agent uses free tiers only (Gemini, then Groq, then fixed templates), so answers for common questions are precomputed and the app still works when quotas run out.

<div class="pair" markdown="1">

![Live monitor at 16:40. The battery is at 17%, so the drone returns to dock and a guard is dispatched](figures/monitor_override.png)

![Ask the agent. Every answer cites frames, and its tool calls can be opened](figures/ask.png)

</div>
<p class="caption">Left: the live monitor at 16:40; low battery replaces tracking with "return to dock". Right: the agent's answer, with the frames it cites. Day summary from the agent: "Across the monitoring period, 43 alerts were raised regarding restricted zone entries, repeat vehicles, and night persons, alongside a low-battery event."</p>

## 4. Tool choices

All tools are free, and each was kept only after it worked in a test.

| Part | Choice | Instead of | Why |
|---|---|---|---|
| Object detection | YOLO11n, plus YOLO11s-OBB for top-down views | A vision-language model alone | The aerial model found over 200 vehicles in a frame where the standard one found one. Boxes and tracks give countable evidence; a vision-language model per frame would cost one request per frame |
| Tracking | ByteTrack | BoT-SORT, DeepSORT | Simple and reliable, and it keeps low-confidence boxes. The clips are static, so camera-motion correction is not needed |
| Vehicle matching | CLIP ViT-B/32 image embeddings | BLIP, DINOv2 | Matching needs an image embedding that can be compared with another one, which is what CLIP produces. BLIP is mainly a captioning model, and Gemini already writes better captions |
| Captions and colours | Gemini Flash | A local captioning model | Best quality for the effort. Colour from the AI is more reliable than colour from pixels in shadowed overhead crops |
| Agent | Own tool-calling loop; Gemini Flash-Lite → Gemini Flash → Groq gpt-oss-120b → gpt-oss-20b → templates | LangChain, LangGraph, paid APIs | The job is "call up to five search tools, then answer". That is about 80 lines, and every step is shown in the app. Each free model has its own quota, so the chain adds capacity |
| Storage and search | SQLite with full-text search; vehicle embeddings stored alongside | A separate vector database | One file and no extra service; searching a few thousand rows takes milliseconds |
| Checking AI output | pydantic | Hand-written checks | Rejects any rule or answer that does not match the expected shape |
| Dashboard and hosting | Streamlit on Streamlit Community Cloud | Gradio, Hugging Face Spaces | Fastest route to a deployed app. Hugging Face had made this type of Space paid |

**Main settings.** Tracking at 5 frames per second and indexing at 1 frame per second. An object must be seen for 3 frames before it counts. 16 image crops or 6 frames per Gemini request. Vehicle match limit 0.995. Loitering at 120 seconds, night from 22:00 to 05:00. One alert per ongoing situation, with a repeat only after 5 quiet minutes.

## 5. Testing

**Fixed automated tests.** 521 tests replace the AI with fixed answers, so they give the same result every time and run in 9 seconds. They test each limit at its edge (119 seconds is not loitering, 120 is; 21:59:59 is day, 22:00:00 is night), the safety rules and the parser. The expected alerts for 8 hand-written scenarios were written *before* the rules engine existed, so the engine could not shape its own answers.

**Dynamic inputs.** I generated 15 test scenarios with known correct answers. The correct alerts come from code; the AI only rewords the descriptions, so the same event appears in many different phrasings ("guy", "pickup", "car park", typos). A separate checker rejected any reworded text that changed an object, colour, place or time: 52 drafts were rejected. Telemetry faults are injected at chosen times, and the app's scenario runner accepts any pasted text.

**Emergency scenarios** tested end to end:

| Scenario | Expected and observed behaviour |
|---|---|
| Battery drops while tracking an intruder | Drone action changes to RETURN_TO_DOCK, a guard is dispatched, including for alerts already open |
| Drone drifts outside the allowed flight area | Geofence alert; the drone is sent home |
| Telemetry or video signal is lost | Each stream reveals the other's silence; values are marked stale, never invented |
| Person at the gate at night, break-in through a window | HIGH alert, drone holds over the gate and zooms in |
| A scene contains misleading text ("sign says: authorised") | Quoted text is ignored; the alert cannot be talked down |
| The free AI quota runs out | Next model in the chain, then cached answers, then templates |

## 6. Results

*Precision* is the share of raised alerts that were correct. *Recall* is the share of expected alerts that were raised.

| Metric | Value | Target |
|---|---|---|
| Generated scenarios valid | 15 of 15 | all |
| Alert precision, rules only | 1.0 (16 correct, 0 extra) | at least 0.90 |
| Alert recall, rules only | 1.0 (0 missed) | at least 0.90 |
| Alert precision, rules + triage | 0.938 | — |
| Alert recall, rules + triage | 0.938 | — |
| Action appropriateness | 1.0 (13 security alerts) | — |
| Q&A accuracy, present objects | 0.8 (15 questions) | — |
| No-evidence rate, absent objects | 1.0 | at least 0.80 |
| Rule-compiler accuracy | 0.933 (15 rules) | at least 0.80 |
| Rule engine latency (ms/frame) | 0.33 | — |

Without the cache, the agent took 4.6 seconds to review an alert and 6.2 seconds to answer a question.

**Frame descriptions** (Gemini, from the video day):

- 09:20: *"Two people wearing dark hooded clothing are near the back of the brick building, with one person near the patio doors and another walking away."*
- 23:10: *"A person walks on the driveway near a white car at night."*
- Frame log line in the brief's format: *"Blue car spotted at driveway, 08:12."*

**Agent recommendations.** The rule raises the alert; the agent reviews it with its tools and can change the response.

| Alert | Rule's response | Agent's reasoning and recommendation |
|---|---|---|
| Person at restricted area, 09:20 (HIGH) | Track, dispatch guard | "Unknown person entered and stayed in the restricted area without authorization." Kept: track, dispatch guard |
| Person at main gate at night, 22:39 (HIGH) | Hold over gate and zoom, notify owner | "Unknown person arrived at the main gate at night and is not whitelisted." Raised the human action to **dispatch guard** |
| Blue car back for visit 3, 20:30 (MEDIUM) | Continue patrol, notify owner | "3 visits to the driveway within 24 hours." Changed the drone action to **zoom on the vehicle** |
| Person at restricted area, 16:40, battery 17% | Track | Safety override in code: **return to dock**, dispatch guard |

**Experiments that changed the design.**

| What I tried | What happened | What I kept |
|---|---|---|
| Standard YOLO on a straight-down car-park view | Found 1 vehicle | Aerial YOLO-OBB: over 200 |
| The usual CLIP match limit, 0.85 | 15% of 27,264 known-different vehicle pairs merged | 0.995: none merged |
| Two clips that looked still | The camera moved 22.6% and 1.08% of the frame width | Rejected; zones need a camera that moves less than 1% |
| A prompt alone against invented times | The agent said "exiting at 00:32" | A code check rejects any time the tools did not return |
| Free models suggested from web search | One garbled tool names, one kept failing | Each model is tested alone before it joins the chain |

**Where it went wrong.** (1) "A person identified as a woman in a yellow raincoat" was read as two people and raised an extra alert. The evaluation exposed this parser bug; after the fix, precision rose from 0.941 to 1.0. (2) The agent lowered an unattended bicycle in a restricted area from HIGH to MEDIUM, a reasonable call that differs from the expected answer. (3) "When was the low battery alert raised?" got "No evidence", because the agent searched frames instead of alerts. (4) "When was the red SUV first seen?" got "No evidence", because SUVs are stored as trucks. (5) "People at the fence after 9 pm" became a rule ending at midnight instead of early morning.

## 7. Scalability

| One drone, 24 hours, 1 frame per second | Estimate | Based on |
|---|---|---|
| Frames | 86,400 | |
| Rule checking | About 29 s of processor time; one core for about 3,000 drones | 0.33 ms per frame, measured |
| Index storage | About 0.5 GB | This build: 6.1 MB for 1,010 frames and 32,325 detections |
| Captions | Only when the scene changes, 6 frames per request | 18% of frames captioned on the video day |
| Agent calls | One per security alert, plus questions | 43 alerts on the video day; 5 of them triaged by the agent in advance |

For many drones and sites:

- **Process at the edge.** Detection runs on a small computer in the dock, and only events and key images are sent to the cloud, not full video.
- **One stream per drone,** through a message queue (Kafka or MQTT), to workers that can be added as load grows.
- **Storage:** a time-series database for events, a vector database for search and cloud storage for clips.
- **Use the AI wisely:** urgent alerts first, small models for routine reviews and a stronger model for serious incidents.
- **Keep safety local,** so the drone stays safe even when the network or the AI service is down.
- **Avoid alert fatigue.** On the video day, 24 alerts came in 45 seconds from people on the library stairs. Alerts are grouped into incidents; the next steps are per-site tuning and letting operators mark false alarms.

## 8. How I used AI

I used Claude Code as my main development tool for planning, writing tests, writing code and reviewing it. I split the work into short sessions, each with a clear goal and a pass/fail check written before any code. Gemini and Groq models run inside the product. Specific examples:

1. **Planning.** I wrote my own plan first, then asked Claude to compare it with its own and to sanity-check the architecture. It found 12 gaps in mine. One example: my plan avoided heavy libraries on the server but still needed one for search, so I replaced that library with a search API. Claude also suggested filming my own footage. That wasn't possible for me, so I designed the simulated day from public and private clips instead.
2. **The agent's prompt.** Claude wrote the first agent and its prompt. In live testing, the agent said someone was "exiting at 00:32", a time that appeared nowhere in the data. I rewrote the prompt to copy times exactly and added a code check that rejects any time the tools did not return, because a prompt alone cannot guarantee it.
3. **Model choices.** Two models that Claude suggested from web search failed in live tests: one garbled tool names, the other kept returning server errors. From then on, I tested each model on its own before adding it.
4. **The day summary.** A review found that the summary said only "A bicycle first appeared at 16:40:35." I now require the summary to state the alert count, which code calculates. While fixing this, I found that the count came from a list capped at 25 rows, so it would have said 25 instead of 43.
5. **AI-generated test data.** The AI rewords scenarios, but the correct answers come from code, a separate checker validates every rewording, and 10 of the files were also read in full to check their wording.

## 9. New tools and how I learned them

- **CLIP.** New to me. I learned what an image embedding is and how to compare two of them. Then I learned not to trust the default match limit: on small images, CLIP recognises car models, not individual cars. Measuring 27,264 pairs taught me more than any tutorial, and it gave the 0.995 limit.
- **ByteTrack.** New to me. I learned how a tracker keeps an ID across frames, why IDs restart for each clip, and why a 3-frame confirmation stops single bad detections from becoming alerts. I learned by running it on the clips and checking the tracks it drew on the video.
- **Streamlit.** My first Streamlit app. I learned how pages rerun on every interaction, how to cache data, and how deployment on Streamlit Community Cloud works, including the need to restart the app after an update. To keep the live monitor's clock, video and alerts in step, I moved playback into an embedded browser player driven by precomputed data.

My approach for each one was the same: ask Claude to explain the idea, read the official docs, build the smallest working piece, then test it on my own data and fix what broke.

## 10. Next steps

- **Better perception:** a vehicle-matching model trained for the task, thermal cameras for night, zones that follow a moving drone, and better detection of small objects.
- **Real data:** my own recorded test scenes (loitering, an unattended vehicle) and real flight logs.
- **Search and review:** search captions by meaning, not only by words (cut for time), and let the agent review every alert in advance, not only 5 of them.
- **Closing the loop:** carrying out recommended drone actions through the dock after a person approves them, and letting operators mark false alarms to tune each site.
