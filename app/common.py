"""Shared app helpers: secrets, the per-visitor LLM chain and scenario databases."""

import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitPageNotFoundError

from agent.providers import Chain, from_env
from core.index import Index
from sim.run_scenario import SCENARIO_DIR, ingest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DAY_DB = DATA / "property.db"
VIDEO_DAY = "video_day"

SECRET_NAMES = (
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "GEMINI_MODEL",
    "GROQ_MODEL",
    "MISTRAL_MODEL",
)
TEXT_STARTERS = (
    "What objects were in the video?",
    "When did the blue truck come?",
    "Was there a person at the main gate after midnight?",
    "What alerts were raised tonight?",
)
DAY_STARTERS = (
    "Summarise the day.",
    "What alerts were raised today?",
    "When did the blue car come back?",
    "Who went on the library stairs?",
)
_MARKDOWN = re.compile(r"([\\`*_\[\]()<>#!|~$])")


def plain(text: str) -> str:
    """Escape markdown: captions and model replies are untrusted text."""
    return _MARKDOWN.sub(r"\\\1", text)


def copy_secrets(secrets: Mapping) -> None:
    """Community Cloud gives keys through st.secrets; the providers read the environment."""
    for name in SECRET_NAMES:
        if name in secrets:
            os.environ[name] = str(secrets[name])


def chain() -> Chain:
    """One chain per visitor, so the request cap is per visitor."""
    if "chain" not in st.session_state:
        try:
            copy_secrets(st.secrets)
        except FileNotFoundError:  # no secrets file: local runs use .env
            pass
        st.session_state["chain"] = from_env()
    return st.session_state["chain"]


GUIDES = {
    "Start here": [
        "Read the one-line AI summary of the day.",
        "The three boxes show the brief's outputs (logs, alerts, indexed frames), live.",
        "Each card below matches a line of the brief; click it to see it working.",
        "Short on time? Open **Live monitor** and play s8 at 16:40.",
    ],
    "Live monitor": [
        "Press **play** on the video, or pick a segment.",
        "Under the video: what the camera sees and the event log.",
        "Alerts appear on the right when the system raised them.",
        "Try **s8 at 16:40**: low battery makes the drone return to dock.",
    ],
    "Timeline and search": [
        "Pick a recording at the top.",
        "**Frames:** type an object (e.g. `truck`) or a time range.",
        "Click a frame to see its detections and telemetry.",
        "**Events** is the log; **Vehicles** shows return visits.",
    ],
    "Ask the agent": [
        "Pick a recording.",
        "Click a suggested question, or type your own.",
        "Follow-ups work: try *what colour was it?* after a question about a vehicle.",
        "Each answer cites frames; open **Tool calls** to see what it looked up.",
    ],
    "Scenario runner": [
        "Pick a built-in scenario (e.g. **night_intrusion**) and run it.",
        "Compare the alerts raised with the expected ones.",
        "Or choose **Paste your own** and write frames like `00:01 person at main gate`.",
    ],
    "Rules": [
        "The table lists the 12 built-in rules.",
        "Type a rule in plain English and press **Compile**.",
        "Check the back-test, then **Enable** it and try it on a scenario.",
    ],
    "How it works": [
        "The table walks one frame through the system, step by step.",
        "Feature spec, architecture and scaling follow.",
        "Measured results are under **Evaluation**; video sources and known gaps are in the "
        "expanders.",
    ],
}


def header(title: str) -> None:
    st.title(title)
    if steps := GUIDES.get(title if title in GUIDES else "Start here" if "Agent" in title else ""):
        with st.sidebar:
            st.markdown("#### How to use this page")
            st.markdown("\n".join(f"{i}. {step}" for i, step in enumerate(steps, 1)))
    if chain().status == "degraded":
        st.warning(
            "Degraded mode: no language model is available, so answers come from templates. "
            "Detection of events and alerts is rule-based and works as normal."
        )


def scenario_names() -> list[str]:
    return sorted(p.name for p in SCENARIO_DIR.iterdir() if p.is_dir())


def day_index() -> Index:
    """A new connection per call: SQLite objects stay on the thread that made them."""
    return Index(DAY_DB)


def _recordings() -> dict[str, str]:
    names = {VIDEO_DAY: "Video day (simulated patrol, 08:12-23:10)"}
    for name in scenario_names():
        names[name] = f"Text scenario: {name.replace('_', ' ')}"
    return names


def recording_db(key: str) -> Path:
    return DAY_DB if key == VIDEO_DAY else scenario_db(key)


def scenario_db(name: str) -> Path:
    """This visitor's database for a scenario, built on first use."""
    if "db_dir" not in st.session_state:
        st.session_state["db_dir"] = tempfile.TemporaryDirectory(prefix="drone-")
    path = Path(st.session_state["db_dir"].name) / f"{name}.db"
    if not path.exists():
        ingest(SCENARIO_DIR / name, path)
    return path


def scenario_index(name: str) -> Index:
    return Index(scenario_db(name))


RECORDINGS = _recordings()  # key -> label; the video day first
# recording -> its starter questions
STARTERS = {key: DAY_STARTERS if key == VIDEO_DAY else TEXT_STARTERS for key in RECORDINGS}


def link(page: str, label: str, icon: str | None = None, where=st) -> None:
    """A page link; plain text when the page runs on its own (no navigation, e.g. in tests)."""
    try:
        where.page_link(page, label=label, icon=icon)
    except StreamlitPageNotFoundError:
        where.markdown(f"**{label}**")
