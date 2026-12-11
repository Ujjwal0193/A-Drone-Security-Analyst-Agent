import streamlit as st

from app import common

common.header("Drone Security Analyst Agent")
st.markdown(
    "A drone patrols a property. This agent **logs every object it sees, with time and place**, "
    "**raises alerts with a drone action and a human action**, and **answers questions** about "
    "the day, showing the frames behind each answer."
)

st.subheader("Quick tour")
tour = st.columns(5)
common.link("views/monitor.py", "1. Watch the day", ":material/sensors:", where=tour[0])
tour[0].caption("Video, alerts and drone telemetry on one clock.")
common.link("views/timeline.py", "2. Search", ":material/search:", where=tour[1])
tour[1].caption('Type "truck" to find frames.')
common.link("views/ask.py", "3. Ask", ":material/chat:", where=tour[2])
tour[2].caption("Questions in plain English, with cited frames.")
common.link("views/scenarios.py", "4. Test", ":material/science:", where=tour[3])
tour[3].caption("Run a scripted night, or paste your own.")
common.link("views/rule_book.py", "5. Add a rule", ":material/rule:", where=tour[4])
tour[4].caption("Write a rule in English; see where it would have fired.")

left, right = st.columns(2)
with left:
    st.subheader("Real vs simulated")
    st.markdown(
        "- **Real:** video clips, object detection and tracking (YOLO), captions, vehicle "
        "re-identification, rules, safety guard, agent.\n"
        "- **Simulated:** one property built from 12 clips; one clock (08:12 to 23:10); drone "
        "telemetry, with a battery drop at 16:40:30. Segments s9 and s12 replay s1 to show "
        "return visits.\n"
        "- **Text scenarios:** scripted days and nights written as camera descriptions."
    )
with right:
    st.subheader("What to look for")
    st.markdown(
        "- **16:40, library stairs (s8):** a restricted area. When the battery drops, the "
        "**safety override** sends the drone home instead of tracking.\n"
        "- **20:30, driveway (s12):** the blue car's third visit raises a repeat-vehicle alert.\n"
        "- **22:39, main gate (s13):** a person at night.\n"
        "- **No API keys?** It still works: rules raise alerts; answers come from a cache or "
        "templates."
    )
