import json

import streamlit as st

from app import common
from core.manifest import load_manifest

common.header("About and evaluation")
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
st.subheader("Data in this build")
day = load_manifest(common.DATA / "day_manifest.yaml")
st.markdown(
    f"- **Video day:** {len(day.segments)} segments from "
    f"{len({s.clip for s in day.segments})} stock and screen-recorded clips, placed on one "
    "simulated day at a composite property. Replayed segments are disclosed: "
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
metrics_path = common.ROOT / "eval" / "results" / "metrics.json"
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
