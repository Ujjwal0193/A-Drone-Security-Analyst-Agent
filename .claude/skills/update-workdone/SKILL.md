---
name: update-workdone
description: Use when a work session on the drone security agent project is ending, when the user types /update-workdone, or asks to log progress, record what was done this session, or update workdone.md before committing.
---

# Update workdone.md

`workdone.md` is the hand-off between sessions. The next session reads only its **Current status** block, so that block must be accurate, short and current. The **Session log** is the history the report and video are written from, so its entries must be factual and specific.

## Steps

1. **Gather evidence. Don't rely on memory.**
   - `git status --short` and `git log --oneline -15`
   - Run the session's check from `SESSIONS.md` (`uv run python scripts/check.py s<N>`, plus `uv run pytest -q` if code exists) and keep the real last lines of output. Planning or report-only sessions with no check: write `Check: none (<reason>)`.
   - Review the conversation for decisions, deviations from the plan, problems, and the user's prompts.

2. **Append one entry at the bottom of `## Session log`**, using exactly this shape:

   ```markdown
   ### S<N>: <session title> (<YYYY-MM-DD>)
   - **Model used:** <model> · <effort if known>
   - **Goal:** <one sentence from SESSIONS.md>
   - **Done:** <bullets; each names the files created or changed>
   - **Check:** `<command>` → PASS | FAIL (<real summary line>)
   - **Decisions:** <decision — why> (only ones not already in the plan)
   - **Deviations from plan:** <what changed vs SESSIONS.md/plan, and why> | none
   - **Problems / open issues:** <bugs, failing checks, risks> | none
   - **Next:** <the first concrete action for the next session>
   ```
   Keep the entry at 25 lines or fewer. Only mark work done if it exists and was verified. Unverified work goes under "Problems / open issues".

3. **Rewrite the `## Current status` block** (replace it entirely; ≤ 30 lines):
   - Last session, next session, and the date
   - The session table: ✅ done (check passed) · 🟡 partial or check failed · ⬜ not started
   - Live links (Space URL, report, video) once they exist
   - Blockers and open questions for the user
   - Key decisions so far (one line each, pointing to plan sections)

4. **Feed the report.**
   - Append this session's notable prompts to `PROMPTS.md`: timestamp, tool and model, the prompt as written, what came out, what was changed.
   - Append 2–5 lines of report-worthy notes (trade-offs, numbers, AI mistakes caught) to `report/notes.md`. Create the file if it's missing.

5. **Hand off to the user.** Show the diff summary (`git diff --stat`), then say:
   > workdone.md updated. Commit with:
   > `git add -A && git status --short` (check: no .env, PDF or clips_raw), then
   > `git commit -m "S<N>: <summary>"`
   > Then end this session and start the next one fresh with: `Start session S<N+1>.`

## Common mistakes
| Mistake | Fix |
|---|---|
| Writing "tests pass" without running them | Run the check in this step and paste its real summary line |
| Rewriting old log entries | Append only. Earlier entries are history |
| Current status grows into a second log | Replace it each time and keep it ≤ 30 lines |
| Vague "Done" bullets ("worked on rules") | Name the files and the behaviour ("core/rules.py: LOITER with 120 s/60 s night thresholds") |
| Running `git commit` yourself | Give the user the commands; they commit |
