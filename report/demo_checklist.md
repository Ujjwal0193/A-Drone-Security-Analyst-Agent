# Demo checklist (click by click)

**Before recording**
1. Open the live app in an incognito window ~5 min early so it wakes from sleep (a cold start takes up to a minute). Click through every page once, so nothing loads for the first time on camera.
2. Open in other tabs or windows: your v1 plan, `PROMPTS.md` (entry 1), and a terminal in the project with Claude Code open plus `uv run pytest -q` ready (it runs in about 10 s and writes no files). Do not run `scripts/check.py s8` on camera: it rewrites `eval/results/metrics.json`.
3. Never show the assignment brief PDF. Close notifications; zoom the browser to 110%.

**Recording (matches `video_script.md`)**
1. 0:00: **How it works**: the "What happens to one frame" table.
2. 0:25: **Live monitor**: click **s1 · 08:12**, speed 2×, press play. Point at the boxes, **Now seeing** and the **Event log** under the video.
3. Click **s2 · 09:20**, let the alert appear and open it: point at the drone and human actions, then **Agent triage … Tools used: get_entity_history, query_events, get_drone_state**. (If the open incident has no triage note, expand the next alert in it.)
4. Click **s8 · 16:40**, let it play past **16:40:30**: battery 17 (red), **Safety override**, RETURN_TO_DOCK + DISPATCH_GUARD; point at the 24-alert incident.
5. 2:15: **Timeline and search**: type `truck`, Enter, click **Details** on a frame (caption, telemetry, detections).
6. **Vehicles** tab: the blue car card, **3 visits** (say that visits 2 and 3 are replays).
7. 3:15: **Scenario runner** → **Paste your own**. Replace the text with:
   ```
   00:01 person at main gate
   00:01:04 person at main gate
   00:01:08 person at main gate
   ```
   Run it: 1 alert, **NIGHT_PERSON**.
8. **Rules**: type `alert me if a person is on the driveway after 9 pm`, **Compile**: 21:00–05:00, back-test **1 hit at 23:10**.
9. **Ask the agent**: click **When did the blue car come back?** (instant, cached), then type `What time did it first arrive?` (live; it answers 08:12 and cites frame 1). Open **Tool calls**.
10. 4:30: **How it works** → **How it scales**, then **Evaluation**.
11. 5:15: v1 plan → `PROMPTS.md` entry 1 → Claude Code terminal (a session start such as "Start session S8" and a `/model` switch) → run `uv run pytest -q` (all pass).

**If something fails live**
- An AI call is slow or rate-limited: say "the free tier is busy; it falls back to the next model, then cached answers", and carry on.
- The rule compiler or the follow-up gives a different but reasonable answer: read it out honestly; the back-test and the cited frames are what matter.
- The app is asleep: wait for it to wake; don't cut the take.
