# Drone Security Analyst Agent

Live app: https://a-drone-security-analyst-agent-cymeueqbq6ihslwpua75hf.streamlit.app

A docked drone patrols a property. The agent reads frame descriptions and telemetry, logs
events, raises alerts with a recommended drone action, and answers questions about the
recording with the frames that back each answer. The recordings in this build are scripted
text scenarios, not real footage.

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
