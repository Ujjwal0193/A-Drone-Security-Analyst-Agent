import streamlit as st

from app import common
from core.rules import load_rules

common.header("Rules")
st.markdown(
    "Every event is checked against these rules. **Security** rules watch objects; **safety** "
    "rules watch the drone, and they win: a security action that would keep a drone with a low "
    "battery in the air is replaced with *return to dock*."
)
st.dataframe(
    [
        {
            "rule": r.rule_id,
            "name": r.name,
            "kind": r.category,
            "objects": ", ".join(r.classes) or "-",
            "zones": ", ".join(r.zones) or "any",
            "severity": r.severity,
            "drone action": r.default_drone_action or "-",
            "human action": r.default_human_action or "-",
        }
        for r in load_rules()
    ],
    hide_index=True,
)
st.caption(
    "On the video day the library stairs (s8) are the restricted area. Night is 22:00 to 05:00. "
    "Writing your own rules in plain English is coming in the next build."
)
