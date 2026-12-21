import json
from collections import Counter

import streamlit as st

from app import cache, common

common.header("Drone Security Analyst Agent")
st.markdown(
    "##### A docked drone patrols a property. This agent **sees** what its camera sees, "
    "**remembers** every object with time and place, **alerts** with a drone and a human "
    "action, and **answers** your questions with proof."
)

# ---- live numbers from the recorded day ---------------------------------------------------
with common.day_index() as index:
    db = index.db
    n_frames = db.execute("SELECT COUNT(*) FROM frames").fetchone()[0]
    n_logs = db.execute(
        "SELECT COUNT(*) FROM events WHERE json_extract(attrs, '$.log') IS NOT NULL"
    ).fetchone()[0]
    alerts = index.query_alerts()
    day_logs = [
        r[0]
        for r in db.execute(
            "SELECT json_extract(attrs, '$.log') FROM events "
            "WHERE json_extract(attrs, '$.log') IS NOT NULL AND zone != 'parking' "
            "ORDER BY ts LIMIT 400"
        )
    ]
    trucks = index.query_events(cls="truck")
    arrivals = [e for e in trucks if e.type == "ENTERED"]
metrics_path = common.ROOT / "eval" / "results" / "metrics.json"
evals = json.loads(metrics_path.read_text()) if metrics_path.exists() else None

cols = st.columns(5)
cols[0].metric("Frames indexed", f"{n_frames:,}")
cols[1].metric("Objects logged", f"{n_logs:,}")
cols[2].metric("Alerts raised", len(alerts))
cols[3].metric("Safety overrides", sum(a.overridden_by_safety for a in alerts))
if evals:
    a = evals["alerts_rules_only"]
    cols[4].metric("Alert precision / recall", f"{a['precision']:.2f} / {a['recall']:.2f}")

summary = cache.summary(common.VIDEO_DAY)
if summary:
    st.info(f"**AI summary of the day:** {summary.text}", icon=":material/auto_awesome:")

# ---- the brief's three outputs, live -------------------------------------------------------
st.subheader("The outputs the brief asks for, live from this build")
with common.scenario_index("night_intrusion") as night:
    night_logs = [e.attributes["log"] for e in night.query_events() if "log" in e.attributes]
    night_alerts = night.query_alerts()

out = st.columns(3)
with out[0].container(border=True):
    st.markdown("**Logs** · every object, with time and place")
    picked = list(dict.fromkeys(night_logs[:2] + day_logs[::60]))[:5]
    st.code("\n".join(picked), language=None, wrap_lines=True)
    common.link("views/timeline.py", "Open the full log", ":material/list:")
with out[1].container(border=True):
    st.markdown("**Alerts** · from rules, with actions")
    lines = [a.message for a in night_alerts]
    by_rule = Counter(a.rule_id for a in alerts)
    lines += [next(a.message for a in alerts if a.rule_id == r) for r in by_rule]
    st.code("\n".join(dict.fromkeys(lines)), language=None, wrap_lines=True)
    common.link("views/monitor.py", "See alerts on the live monitor", ":material/sensors:")
with out[2].container(border=True):
    st.markdown('**Indexed frames** · "show all truck events"')
    rows = [f"{e.ts:%H:%M}  {e.zone:<9} {e.entity_id}" for e in arrivals[:5]]
    st.code("\n".join(rows) + f"\n… {len(arrivals)} truck arrivals, {len(trucks)} truck events in total", language=None, wrap_lines=True)
    common.link("views/timeline.py", "Query by time or object", ":material/search:")
st.caption(
    "Logs and the first alerts come from the scripted text scenario *night_intrusion* "
    '("Frame 1: blue Ford F150 at main gate"); the rest from the video day.'
)

# ---- checklist: brief → where to see it --------------------------------------------------
st.subheader("What the brief asks for, and where to find it")
checklist = [
    ("Feature spec", "Value to the owner + 3 key requirements", "views/about.py", "How it works"),
    ("Architecture", "One frame, step by step: detect → log → rules → agent", "views/about.py", "How it works"),
    ("Prototype", "Text frames + telemetry, run live; paste your own", "views/scenarios.py", "Scenarios"),
    ("AI-generated component", "Plain-English rule → checked rule → back-test", "views/rule_book.py", "Rules"),
    ("Frame-by-frame index", "SQLite + full-text search; query by time or object", "views/timeline.py", "Timeline"),
    ("Testing", "500+ tests + 15 generated scenarios, measured", "views/about.py", "How it works"),
    ("Dashboard ★", "Live monitor: video, telemetry, alerts on one clock", "views/monitor.py", "Monitor"),
    ("Video summary ★", "One-sentence AI summary (above)", "views/ask.py", "Ask"),
    ("Follow-up questions ★", 'Ask, then follow up ("what colour was it?"); answers cite frames', "views/ask.py", "Ask"),
]
for i in range(0, len(checklist), 3):
    row = st.columns(3)
    for col, (name, what, page, short) in zip(row, checklist[i : i + 3], strict=False):
        with col.container(border=True):
            st.markdown(f":green[:material/check_circle:] **{name}**  \n{what}")
            common.link(page, f"Open {short}", ":material/arrow_forward:")
st.caption("★ = brownie points")

with st.expander("What is real and what is simulated"):
    st.markdown(
        "- **Real:** video clips, object detection and tracking (YOLO), captions, vehicle "
        "re-identification, rules, safety guard, agent.\n"
        "- **Simulated:** one property built from 12 clips on one clock (08:12 to 23:10); drone "
        "telemetry, with a battery drop at 16:40:30. Segments s9 and s12 replay s1 to show "
        "return visits.\n"
        "- **Text scenarios:** scripted days and nights written as camera descriptions."
    )
