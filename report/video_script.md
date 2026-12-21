# Video script (5 to 8 min, your voice)

Spoken lines start with `>`; everything else is a stage direction. About 690 spoken words is roughly 5 minutes of talking at ~140 words a minute; with the clicks and short pauses to let things play, the take lands around 6 to 7 minutes. The brief allows 5 to 8 minutes, so stay under 8:00. Record it as one voiced screen recording and share it as a link (Drive, unlisted YouTube or Loom). Follow `report/demo_checklist.md` for the clicks. Never show the assignment brief PDF on screen.

Split: about 80% demo (0:00–5:15), about 20% process (5:15–6:45).

## 0:00–0:25 · Problem and how it works
*Show: the **How it works** page, the step table.*

> Hi, I'm Ujjwal. This is a drone security analyst agent. A docked drone patrols a property, and the agent turns what its camera sees into events, alerts and actions, for the drone and for the people guarding the site.
> Detection and rules run in code. The language model only reviews alerts, answers questions and turns plain-English rules into real ones.

## 0:25–2:15 · Live monitor: video processing, logs and alerts
*Show: **Live monitor**. Press play on s1, speed 2×.*

> This is a simulated patrol day: twelve real clips, mostly fixed cameras standing in for a hovering drone, placed on one clock from eight in the morning to eleven at night.
> The boxes come from YOLO, and ByteTrack follows each object between frames. Under the video, "Now seeing" is the caption Gemini wrote for this scene, and the event log writes lines in the brief's format: "Blue car spotted at driveway, 08:12".

*Click s2 (09:20). Let the alert appear; open it.*

> At nine twenty, two people at the back window, a restricted area. A rule raises it as high, with two actions: track for the drone, dispatch a guard for a human. Then the agent reviewed it. Here are the tools it used: the person's history, the events around it and the drone's state. It kept the response.

*Click s8 (16:40), wait for 16:40:30.*

> At four forty, the battery drops to seventeen percent while the drone is tracking. Safety wins, in code: every open alert switches to return to dock, and a guard is sent instead. The model cannot argue past this.
> Honestly, this burst also shows a weakness: twenty-four alerts in under a minute from people on library stairs I marked restricted. They are grouped into one incident; per-site tuning is the next step.

## 2:15–3:15 · Index and vehicle memory
*Show: **Timeline and search**. Type `truck`, press Enter, click **Details** on a frame.*

> Every frame is indexed with time, zone, objects and caption. Here is one frame: its caption, the drone's telemetry and every detection with its zone. For straight-down shots I switched to an aerial YOLO model: the standard one found one car, the aerial one over two hundred.

*Open the **Vehicles** tab, then the blue car card.*

> Vehicles are re-identified across visits. This blue car came back three times. To be fair, visits two and three replay the first clip, so this shows visit counting, not recognition on new footage. I set the match limit from data: zero of twenty-seven thousand known-different pairs get merged.

## 3:15–4:30 · Try it: scenarios, rules, questions
*Show: **Scenario runner** → Paste your own: `00:01 person at main gate` (three lines, 4 s apart). Run.*

> Anyone can paste frames in the brief's format. A person at the main gate at one minute past midnight raises a night alert straight away.

*Show: **Rules**. Type `alert me if a person is on the driveway after 9 pm`, compile.*

> Owners write rules in plain English. The model fills a structured form, code checks every field, and the app back-tests it on the day: one hit, at ten past eleven at night, before I switch it on.

*Show: **Ask the agent**. Click "When did the blue car come back?", then type `What time did it first arrive?`.*

> Answers cite the frames they come from. Follow-ups work, because the agent sees the last two questions, but it must find the evidence again with its tools. With no evidence, it says so instead of guessing.

## 4:30–5:15 · Evaluation and scale
*Show: **How it works** → How it scales, then Evaluation.*

> I tested it on fifteen generated scenarios whose answers come from code. Rule alerts scored precision and recall of one, the rule compiler ninety-three percent. Rules take a third of a millisecond per frame, so one core could check about three thousand drones. At scale, detection runs in the dock, only events travel over a queue, and safety stays local.

## 5:15–6:45 · How I built it with AI
*Show: your v1 plan, then `PROMPTS.md` entry 1, then a Claude Code terminal with "Start session S8" and a model switch, then `uv run pytest -q`.*

> Before prompting, I wrote my own plan. My first prompt asked Claude Code to read the brief, list the acceptance criteria and brainstorm; then to compare its plan with mine. It found twelve gaps, including a library I could not run on the free server.
> I split the work into ten sessions, each with a goal, a time box, a chosen model and effort, and a pass or fail check written first. Tests come first, and a check is never weakened to pass.
> Where AI went wrong: the agent once said someone was exiting at 00:32, a time that was nowhere in the data. A prompt alone could not guarantee it, so code now rejects any time the tools did not return. And the evaluation caught the parser reading a woman in a yellow raincoat as two people; fixing it took precision from point nine four to one.
> Everything runs on free tiers, falling back from Gemini to Groq to cached answers and templates, so the app always works. Thanks for watching.
