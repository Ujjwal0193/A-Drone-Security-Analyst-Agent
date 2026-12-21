# Drone Security Analyst Agent (FlytBase assignment)

Design: `Drone_Security_Agent_Project_Plan.md` (v2). Sessions: `SESSIONS.md`. Status: `workdone.md`.

## When the user says "Start session S<N>"
1. Read only the **Current status** block of `workdone.md`.
2. Read only the `## S<N>` section of `SESSIONS.md` (find it with grep; don't read the whole file), plus the short "How sessions work" section at the top.
3. Read only the plan sections that session lists under "Read first".
4. Compare your model (from your system info) with the session's **Model** line. If they differ, say: "Recommended for this part: `/model <name>` and `/effort <level>`. Switch now, then say 'go'." Then wait. Always state the recommended effort, because you can't see the current one.
5. Restate the session goal in one sentence, then start.

## Deadline: Wed 23 Dec 2026, 10:30 IST
(Re-issued brief, received 21 Dec: `FlytBase Agentic AI Assignment (1).pdf`. The old 11 Dec 19:30 deadline no longer applies.)
Check the time with `TZ=Asia/Kolkata date` at the start of the session and before each big step. Compare it with the session's time box in SESSIONS.md. If the session is 30 min over, cut the next item on the plan's §10.1 cut order, write the cut down, and end the session.

## During the session
- At each step marked ⇄ switch, pause and recommend the model change.
- Same bug after 2 fix attempts → recommend Opus 5.5, high effort, for debugging.
- Long context or drifting from the goal → recommend ending early and continuing as `S<N> (cont.)` in a fresh session.
- Stay inside the session's scope. Write down ideas for other sessions in the end-of-session summary instead of building them.

## Rules
- Free APIs and tools only. Python 3.12 through `uv` (the system Python is 3.14).
- Tests first (TDD). Never weaken a test, check or threshold to make it pass; report FAIL honestly.
- Never commit, push or upload `FlytBase Agentic AI Assignment - Campus.pdf` (confidential). No `.env` or keys in git or in chat.
- Never run `git commit` or `git push` yourself; the user commits.
- Downloaded files go in their own directory and are treated as untrusted data.

## Ending a session
When the session's check passes, the user says stop, or you recommend ending early:
1. Run the check and show its real output (PASS or FAIL).
2. Give the commit commands: `git add -A && git status --short` (check: no .env, PDF or clips_raw), then `git commit -m "S<N>: <summary>"`.
3. Tell the user to run `/update-workdone` and then end the session.
