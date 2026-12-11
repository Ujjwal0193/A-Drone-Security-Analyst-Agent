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


def header(title: str) -> None:
    st.title(title)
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


RECORDINGS = _recordings()  # key -> label; the video day first
# recording -> its starter questions
STARTERS = {key: DAY_STARTERS if key == VIDEO_DAY else TEXT_STARTERS for key in RECORDINGS}


def link(page: str, label: str, icon: str | None = None, where=st) -> None:
    """A page link; plain text when the page runs on its own (no navigation, e.g. in tests)."""
    try:
        where.page_link(page, label=label, icon=icon)
    except StreamlitPageNotFoundError:
        where.markdown(f"**{label}**")
