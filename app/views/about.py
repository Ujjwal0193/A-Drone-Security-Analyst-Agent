import streamlit as st

from app import common

common.header("Drone Security Analyst Agent")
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
st.markdown(
    "The recordings here are **scripted text scenarios**, not real drone footage. "
    "Video perception is not part of this build yet."
)
