import streamlit as st

from app import common
from core.index import Index
from sim.run_scenario import SCENARIO_DIR, compare_alerts, load_scenario

common.header("Scenario runner")
name = st.selectbox("Scenario", common.scenario_names(), key="scenario")
if st.button("Run scenario", key="run", type="primary"):
    st.session_state["ran"] = name

if st.session_state.get("ran") == name:
    with Index(common.scenario_db(name)) as index:
        frames = index.query_frames()
        events = index.query_events()
        alerts = index.query_alerts()

    for column, (label, rows) in zip(
        st.columns(3), (("Frames", frames), ("Events", events), ("Alerts", alerts)), strict=True
    ):
        column.metric(label, len(rows))

    expected = load_scenario(SCENARIO_DIR / name)[2].alerts
    problems = compare_alerts(expected, alerts)
    if problems:
        st.error("Differs from the expected alerts: " + "; ".join(problems))
    else:
        st.success(f"All {len(alerts)} alerts match the expected alerts for this scenario.")

    st.subheader("Alerts")
    if alerts:
        st.dataframe(
            [
                {
                    "time": f"{a.ts:%H:%M:%S}",
                    "severity": a.severity,
                    "rule": a.rule_id,
                    "message": a.message,
                    "drone action": a.drone_action,
                    "human action": a.human_action,
                    "safety override": a.overridden_by_safety,
                    "evidence frames": ", ".join(map(str, a.evidence_frames)),
                }
                for a in alerts
            ],
            hide_index=True,
        )
    else:
        st.info("No alerts: nothing in this scenario breaks a rule.")

    st.subheader("Event log")
    st.dataframe(
        [
            {
                "time": f"{e.ts:%H:%M:%S}",
                "type": e.type,
                "zone": e.zone,
                "entity": e.entity_id,
                "log": e.attributes.get("log", ""),
            }
            for e in events
        ],
        hide_index=True,
    )

    with st.expander(f"Input frames ({len(frames)})"):
        st.dataframe(
            [
                {
                    "frame": f["frame_id"],
                    "time": f["ts"][11:],
                    "description": f["caption"],
                    "camera zone": f["camera_zone"],
                    "battery %": f["battery"],
                }
                for f in frames
            ],
            hide_index=True,
        )
