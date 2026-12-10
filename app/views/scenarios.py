import tempfile
from pathlib import Path

import streamlit as st

from app import common
from core.index import Index
from sim import pasted
from sim.run_scenario import SCENARIO_DIR, compare_alerts, ingest, load_scenario

# a person lingering at the gate after dark, one frame every 4 s (as a camera samples)
EXAMPLE = "zone: main_gate\n23:58:00 blue Ford F150 at main gate\n" + "\n".join(
    f"23:{58 + s // 60}:{s % 60:02d} person standing at main gate" for s in range(4, 72, 4)
)


def show_results(db: Path, expected=None) -> None:
    with Index(db) as index:
        frames = index.query_frames()
        events = index.query_events()
        alerts = index.query_alerts()

    for column, (label, rows) in zip(
        st.columns(3), (("Frames", frames), ("Events", events), ("Alerts", alerts)), strict=True
    ):
        column.metric(label, len(rows))

    if expected is not None:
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


def built_in() -> None:
    name = st.selectbox("Scenario", common.scenario_names(), key="scenario")
    if st.button("Run scenario", key="run", type="primary"):
        st.session_state["ran"] = name
    if st.session_state.get("ran") == name:
        show_results(common.scenario_db(name), load_scenario(SCENARIO_DIR / name)[2].alerts)


def paste_your_own() -> None:
    st.markdown(
        "One line per camera frame: a time, then what the camera sees. Times after midnight "
        "roll into the next day. Write a line every few seconds, as a camera samples: a gap of "
        "5 s or more counts as a lost video feed. An optional first line `zone: <zone>` sets "
        f"where the camera points. At most {pasted.MAX_LINES} lines."
    )
    st.caption("Zones: " + ", ".join(pasted.load_property_map()["zones"]))
    text = st.text_area("Your scenario", EXAMPLE, height=200, key="pasted")
    if st.button("Run my scenario", key="run_pasted", type="primary"):
        try:
            frames, zone = pasted.parse(text)
        except pasted.PasteError as error:
            st.session_state.pop("pasted_db", None)
            st.error(
                "Could not run this scenario:\n"
                + "\n".join(f"- {common.plain(p)}" for p in error.problems)
            )
            return
        if found := pasted.gaps(frames):
            st.warning(
                "These gaps count as a lost video feed (FEED_LOST alerts): "
                + "; ".join(common.plain(g) for g in found[:5])
            )
        if "db_dir" not in st.session_state:
            st.session_state["db_dir"] = tempfile.TemporaryDirectory(prefix="drone-")
        folder = Path(st.session_state["db_dir"].name) / "pasted"
        pasted.write_folder(frames, zone, folder)
        ingest(folder, folder / "pasted.db")
        st.session_state["pasted_db"] = folder / "pasted.db"
    if "pasted_db" in st.session_state:
        show_results(st.session_state["pasted_db"])


common.header("Scenario runner")
st.caption(
    "Scenarios are written as camera descriptions plus drone telemetry, and run live through "
    "the same pipeline as the video: events, rules, safety guard."
)
source = st.radio(
    "Source", ["Built-in scenario", "Paste your own"], key="scenario_source", horizontal=True
)
if source == "Built-in scenario":
    built_in()
else:
    paste_your_own()
