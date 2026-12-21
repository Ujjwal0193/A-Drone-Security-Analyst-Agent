import json

import streamlit as st

from app import common
from core.manifest import load_manifest

common.header("How it works")
st.markdown(
    "What the agent does behind the scenes, step by step, and where each step shows up in "
    "this app. The feature spec, how it would scale and the measured results follow."
)

st.subheader("What happens to one frame")
st.markdown(
    "| Step | What happens | Where you see it |\n"
    "|---|---|---|\n"
    "| **1. Detect and track** | YOLO finds people and vehicles in the frame (an aerial model "
    "for straight-down shots). ByteTrack follows each one from frame to frame, and its position "
    "gives its zone: main gate, driveway, restricted area and so on. | Live monitor (boxes on "
    "the video) |\n"
    "| **2. Describe** | Gemini writes a one-line caption when the scene changes; the frames in "
    "between keep the last caption. Each frame is matched to the drone's telemetry from the "
    "same second. | Live monitor, *Now seeing*; Timeline |\n"
    "| **3. Log events** | For each object: entered, moved, stayed or left, written as a log "
    "line such as *Blue car spotted at driveway, 08:12.* | Live monitor, *Event log*; "
    "Timeline, *Events* |\n"
    "| **4. Rules** | 12 readable rules check every event (night, restricted area, loitering, "
    "repeat vehicle, ...). A match raises an alert with a severity, a reason, evidence frames, "
    "a drone action and a human action. | Live monitor, *Alerts*; Rules |\n"
    "| **5. Safety guard** | Code, not AI: low battery or leaving the flight area sends the "
    "drone home and a guard instead, also for alerts already open. | Live monitor at 16:40 |\n"
    "| **6. Agent** | A language model reviews security alerts and answers questions with 8 "
    "read-only search tools. Code checks its answer: cited frames must exist, times must come "
    "from the data and actions from a fixed list. | Alert details; Ask the agent |\n"
    "| **7. Index** | Everything goes into one SQLite file with full-text search, so the day "
    "can be queried by time, object, zone or vehicle. | Timeline and search |"
)
st.caption(
    "Text recordings (\"Frame 1: blue truck at gate\") skip steps 1 and 2: a parser turns each "
    "line into the same objects, and the rest is identical. Video is processed in advance; the "
    "monitor replays it as if live."
)

st.subheader("Feature spec")
st.markdown(
    "**Value to a property owner:** one drone watches the whole property every day, and the "
    "owner gets only what matters: a short list of alerts, each with a reason, evidence frames "
    "and a recommended drone and human action, plus answers to questions like *\"did the blue "
    "pickup come back?\"* without watching hours of video."
)
st.markdown(
    "**Key requirements**\n"
    "1. **Alert in real time with a reason and an action**, from rules the owner can read and "
    "write in plain English; drone safety (battery, geofence) always wins.\n"
    "2. **Remember everything, frame by frame:** every object logged with time and place, "
    "searchable by time or object, vehicles recognised across visits.\n"
    "3. **Never make things up:** answers cite real frames or say *no evidence*; it keeps "
    "working without an AI model (rules plus templates)."
)
st.subheader("Architecture")
st.graphviz_chart(
    r"""
digraph {
  rankdir=LR; node [shape=box];
  input [label="Frame descriptions\n+ telemetry"];
  events [label="Event builder\n(per-track state)"];
  rules [label="Rules engine\n+ safety guard"];
  db [label="SQLite + FTS5 index"];
  agent [label="LLM agent\n(read-only tools)"];
  out [label="Alerts, actions,\ncited answers"];
  input -> events -> rules -> db -> out;
  db -> agent -> out;
}
"""
)
st.markdown(
    "- Rules run on every event. The language model is used only to triage alerts and "
    "answer questions, and code guards have the last word.\n"
    "- Model chain: Gemini, then Groq, then plain templates. All on free tiers."
)
st.subheader("How it scales")
metrics_path = common.ROOT / "eval" / "results" / "metrics.json"
ms = (
    json.loads(metrics_path.read_text())["alerts_rules_only"]["ms_per_frame"]
    if metrics_path.exists()
    else None
)
st.markdown(
    "- **One drone, 24 hours at 1 frame per second:** 86,400 frames."
    + (
        f" The rules take {ms} ms per frame, about {86_400 * ms / 1000:.0f} s of processor "
        f"time a day, so one core could check events for about {round(1000 / ms, -2):,.0f} "
        "drones."
        if ms
        else ""
    )
    + "\n"
    "- **AI only when needed:** a language model runs on alerts and questions (43 alerts on "
    "the demo day), not on 86,400 frames.\n"
    "- **Storage:** this build's index is about 6 KB per frame including every detection, "
    "about 0.5 GB per drone per day. Keep events for months and frames for a set period.\n"
    "- **Many drones and sites:** detection runs on a small computer in each dock and sends "
    "only events and key images over a message queue (MQTT or Kafka) to workers that can be "
    "added as load grows. Safety stays on the drone, so it holds when the network or the AI "
    "is down.\n"
    "- **Alert fatigue:** alerts of one kind, in one zone, within 5 minutes are grouped into "
    "one incident; per-site tuning and owner feedback on false alarms come next."
)

st.subheader("Data in this build")
day = load_manifest(common.DATA / "day_manifest.yaml")
st.markdown(
    f"- **Video day:** {len(day.segments)} segments from "
    f"{len({s.clip for s in day.segments})} clips (stock videos, screen-recorded CCTV demos "
    "and private recordings; only one is real drone footage), placed on one simulated day at a "
    "composite property. Replayed segments are disclosed: "
    + ", ".join(f"{s.id} replays {s.replay_of}" for s in day.segments if s.replay_of)
    + ".\n"
    "- **Telemetry** is generated for each flight, with a scripted battery drop at "
    + ", ".join(f"{d.at:%H:%M:%S} (to {d.level:.0f} %)" for d in day.battery_drops)
    + ".\n"
    f"- **Text scenarios:** {len(common.scenario_names())} scripted recordings written as "
    "camera descriptions plus telemetry, each with its expected alerts."
)
with st.expander("Known gaps of the video day"):
    st.markdown("\n".join(f"- {common.plain(g)}" for g in day.known_gaps))
with st.expander("Video sources and licences"):
    st.markdown((common.DATA / "SOURCES.md").read_text())

st.subheader("Evaluation")
if metrics_path.exists():
    m = json.loads(metrics_path.read_text())
    a, qa, comp = m["alerts_rules_only"], m["qa"], m["compiler"]
    cols = st.columns(4)
    cols[0].metric("Alert precision", f"{a['precision']:.2f}")
    cols[1].metric("Alert recall", f"{a['recall']:.2f}")
    cols[2].metric("'No evidence' on absent objects", f"{qa['no_evidence_rate_absent']:.2f}")
    cols[3].metric("Rule compiler accuracy", f"{comp['accuracy']:.2f}")
    st.caption(
        f"On {a['scenarios']} generated scenarios we did not write by hand: code picks the "
        "incidents and the expected alerts, an LLM only rewords the descriptions, and a "
        f"validator rejects any change of fact. Q&A: {qa['n']} questions on the video day. "
        f"Rule compiler: {comp['n']} plain-English rules."
    )
st.markdown(
    "- 500+ tests (pytest, LLM mocked) cover the parser, events, rules, safety guard, index, "
    "agent tools and every page.\n"
    "- Each text scenario is checked against its expected alerts on the Scenario runner page.\n"
    "- Vehicle re-identification threshold: chosen by a sweep, above every known-different pair."
)
