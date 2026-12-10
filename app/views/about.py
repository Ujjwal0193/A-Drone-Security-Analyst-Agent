import streamlit as st

from app import common
from core.manifest import load_manifest

common.header("About and evaluation")
st.markdown(
    "A docked drone patrols a property. This agent reads its camera descriptions and "
    "telemetry, logs what it sees, raises alerts with a recommended drone action, and "
    "answers questions about the recording with the frames that back each answer."
)
st.markdown(
    "**Try it**\n"
    "1. **Scenario runner:** run a scripted night or day and see the events and alerts.\n"
    "2. **Ask the agent:** question a recording and open *Tool calls* to see what it looked up."
)
st.subheader("How it works")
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
st.markdown(
    "- Deterministic tests (pytest, LLM mocked) cover the parser, events, rules, safety guard, "
    "index, agent tools and every page of this app.\n"
    "- Each text scenario is checked against its expected alerts on the Scenario runner page.\n"
    "- Vehicle re-identification threshold: chosen by a sweep, above every known-different pair."
)
