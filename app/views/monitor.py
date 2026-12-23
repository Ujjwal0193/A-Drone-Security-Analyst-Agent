"""Live monitor: the simulated day replayed with its clips, alerts and telemetry (plan §5.12.1).

One clock: the playing video. The player (app/monitor_player.html) runs in the browser, so the
play button, speed, segment buttons, scrubber, clock, telemetry and alert feed all follow the
video's own position. The telemetry and the alert feed are precomputed by app/player.py.
"""

import json
from pathlib import Path

import streamlit as st

from app import cache, common, player
from core.rules import load_rules

TEMPLATE = Path(__file__).resolve().parents[1] / "monitor_player.html"

common.header("Live monitor")
if not common.DAY_DB.is_file():
    st.error("The video day database is missing: run perception (see README).")
    st.stop()


@st.cache_data(show_spinner=False)
def load_player(triage_key: str) -> dict:
    triaged = {t.alert.alert_id: t for t in cache.triage(common.VIDEO_DAY) if t.mode == "agent"}
    rule_names = {r.rule_id: r.name for r in load_rules()}
    with common.day_index() as index:
        return player.build(index, triaged, rule_names)


def triage_key() -> str:
    """Rebuild the player data when the cached triage changes."""
    return str(cache.CACHE.stat().st_mtime) if cache.CACHE.is_file() else "none"


data = load_player(triage_key())
start = player.start_at(data, st.query_params.get("t"))

st.caption(
    "The patrol day, replayed as if live. Press play, drag the bar or jump to a segment: "
    "the clock, telemetry, what the camera sees, the event log and the alerts all follow the "
    "video. Gaps between segments are skipped."
)
page = (
    TEMPLATE.read_text()
    .replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    .replace("__START__", json.dumps(start))
    .replace("__LOG_LINES__", str(player.LOG_LINES))
)
# every text from the day or a model is HTML-escaped in app/player.py
st.iframe(page, height=940)

with st.expander("What the segment buttons mean (s1 to s14)"):
    st.markdown(
        "The day is 14 segments, each a real clip placed at a time on the property clock. "
        "Hover a button to see its label.\n\n"
        + "\n".join(
            f"- **{s['id']}** · {s['start'][:5]} · {s['label']}" for s in data["segments"]
        )
    )
