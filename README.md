# Drone Security Analyst Agent

Live app: https://a-drone-security-analyst-agent-cymeueqbq6ihslwpua75hf.streamlit.app

A docked drone patrols a property. The agent watches what its camera sees, logs every object
with a time and a place, raises alerts with a recommended drone action and human action, and
answers questions about the day with the frames that back each answer.

The app has seven pages: **Start here**, **Live monitor** (the simulated patrol day replayed with
its clips, alerts and telemetry), **Timeline and search**, **Ask the agent**, **Scenario runner**
(built-in text scenarios, or paste your own), **Rules** and **About and evaluation**.

The video day is a composite: 14 segments from 12 clips (stock footage, screen recordings, a
neighbour's home CCTV and the owner's own night camera) on one simulated clock, with synthetic telemetry. Segments s9 and s12 replay
s1 to show return visits (disclosed). s2 and s13 are real
intrusions on a neighbour's CCTV (a window break-in by day, a person through the gate at night),
and s14 is the owner's night camera: they raise restricted-area and night-person alerts on video.

## Run it

```bash
uv sync
uv run streamlit run app/Home.py
uv run pytest -q
```

API keys are optional: put `GEMINI_API_KEY` and `GROQ_API_KEY` in `.env` (local) or in the
app's Secrets box (Streamlit Community Cloud). Without them the app runs in degraded mode
with template answers.

`app/requirements.txt` is what the host installs. Regenerate it after changing dependencies:

```bash
uv export --no-dev --no-hashes --no-emit-project --no-annotate -o app/requirements.txt
```

## Offline steps (laptop)

```bash
uv run --group perception python -m perception.run_offline   # video day -> data/property.db
uv run python scripts/precompute.py                         # cached answers -> data/precomputed/
uv run --with playwright python scripts/screenshots.py      # report/screenshots/
```
