import streamlit as st

from app import common

common.header("Drone Security Analyst Agent")
st.markdown(
    "A docked drone patrols a property. This agent watches what its camera sees, "
    "**logs every object with a time and a place**, raises **alerts with a recommended drone "
    "action and a human action**, and **answers questions** about the day, citing the frames "
    "behind each answer."
)

st.subheader("30-second tour")
tour = st.columns(4)
common.link("views/monitor.py", "1. Watch the day", ":material/sensors:", where=tour[0])
tour[0].caption("Replay the patrol: clips, alerts as they are raised, drone telemetry.")
common.link("views/timeline.py", "2. Search it", ":material/search:", where=tour[1])
tour[1].caption('Filter or type "truck" to find frames; open one for its details.')
common.link("views/ask.py", "3. Ask the agent", ":material/chat:", where=tour[2])
tour[2].caption("Plain-English questions; open Tool calls to see what it looked up.")
common.link("views/scenarios.py", "4. Test it yourself", ":material/science:", where=tour[3])
tour[3].caption("Run a scripted night, or paste your own scenario.")

st.subheader("What is real and what is simulated")
st.markdown(
    "- **Real:** the video clips, the object detection and tracking (YOLO, run offline), "
    "the frame captions, vehicle re-identification, the rules, the safety guard and the agent.\n"
    "- **Simulated:** the *property* is a composite of 9 clips filmed in different places; the "
    "*clock* places them on one day (08:12 to 20:30); the *drone telemetry* is generated, "
    "including a scripted battery drop at 16:40:30; segments **s9** and **s12** replay **s1** "
    "to show return visits (disclosed on the page).\n"
    "- **Text scenarios:** 8 scripted nights and days written as camera descriptions, used for "
    "night alerts and loitering, which no clip shows."
)

st.subheader("Highlights to look for")
st.markdown(
    "- **16:40, library stairs (s8):** the stairs are a restricted area. People on them raise "
    "alerts; when the battery drops, the **safety override** sends the drone home instead.\n"
    "- **20:30, driveway (s12):** the blue car comes back for a third visit: a repeat-vehicle "
    "alert.\n"
    "- **Without API keys** the app still works: rules raise the alerts, and answers come from "
    "a cache or from templates."
)
