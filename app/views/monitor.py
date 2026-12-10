"""Live monitor: the simulated day replayed with its clips, alerts and telemetry (plan §5.12.1).

State: `monitor_t` is the replay position in seconds of footage (the gaps between segments are
skipped); `monitor_playing` runs the clock. Only the right-hand panel reruns on each tick; the
whole page reruns when the clock enters another segment, so the video follows.
"""

from datetime import datetime

import streamlit as st

from app import cache, common, replay
from core.rules import load_rules

SEVERITY_COLOUR = {"CRITICAL": "red", "HIGH": "red", "MED": "orange", "LOW": "yellow"}
SPEEDS = {"1x": 1, "5x": 5, "20x": 20}

common.header("Live monitor")
if not common.DAY_DB.is_file():
    st.error("The video day database is missing: run perception (see README).")
    st.stop()


@st.cache_data(show_spinner=False)
def load_day():
    with common.day_index() as index:
        return index.segments(), index.query_alerts()


segments, alerts = load_day()
spans = replay.spans(segments)
total = replay.total_seconds(spans)
rule_names = {r.rule_id: r.name for r in load_rules()}
triaged = {t.alert.alert_id: t for t in cache.triage(common.VIDEO_DAY) if t.mode == "agent"}
state = st.session_state

if "monitor_t" not in state:
    start = st.query_params.get("t", "0")
    state["monitor_t"] = float(start) if start.replace(".", "", 1).isdigit() else 0.0
state.setdefault("monitor_playing", False)
state["monitor_t"] = min(max(float(state["monitor_t"]), 0.0), float(total))
state["monitor_fresh"] = True  # a full page run: the fragment must not count it as a tick


def place(zone: str | None) -> str:
    return (zone or "unknown place").replace("_", " ")


def jump() -> None:
    chosen = state.get("monitor_jump")
    span = next((s for s in spans if s.segment_id == chosen), None)
    if span:
        state["monitor_t"] = replay.playhead_of(spans, span.start)


def seek() -> None:
    state["monitor_t"] = float(state["monitor_slider"])
    state["monitor_seeked"] = True


def toggle() -> None:
    state["monitor_playing"] = not state["monitor_playing"]
    if state["monitor_playing"] and state["monitor_t"] >= total:
        state["monitor_t"] = 0.0


span, now = replay.at_playhead(spans, state["monitor_t"])
state["monitor_segment"] = span.segment_id

st.caption(
    "The patrol day replayed as if live. Press play, drag the slider, or jump to a segment. "
    "Alerts appear when the system raised them. Gaps between segments are skipped."
)
controls = st.columns([1, 1, 4])
controls[0].button(
    "⏸ Pause" if state["monitor_playing"] else "▶ Play",
    key="monitor_play",
    on_click=toggle,
    type="primary",
    width="stretch",
)
controls[1].selectbox("Speed", list(SPEEDS), key="monitor_speed", label_visibility="collapsed")
st.pills(
    "Jump to a segment",
    [s.segment_id for s in spans],
    format_func=lambda sid: f"{sid} · {next(s for s in spans if s.segment_id == sid).start:%H:%M}",
    key="monitor_jump",
    on_change=jump,
    label_visibility="collapsed",
)

left, right = st.columns([3, 2])
with left:
    st.markdown(f"**{span.segment_id} · {span.start:%H:%M}** · {common.plain(span.label)}")
    clip = common.DATA / span.clip
    if clip.is_file():
        st.video(
            str(clip),
            start_time=int((now - span.start).total_seconds()),
            autoplay=state["monitor_playing"],
            muted=True,
        )
    else:
        st.info("No clip for this segment.")
    note = next((s.get("note") for s in segments if s["segment_id"] == span.segment_id), "")
    if note:
        st.caption(f"Note: {common.plain(note)}")


def show_alert(alert) -> None:
    st.markdown(f"**{(alert.raised_at or alert.ts):%H:%M:%S}** · {common.plain(alert.message)}")
    chips = [
        f":blue-badge[Drone: {common.plain(alert.drone_action or 'none')}]",
        f":violet-badge[Human: {common.plain(alert.human_action or 'none')}]",
    ]
    if alert.overridden_by_safety:
        chips.append(":red-badge[:material/shield: Safety override]")
    st.markdown(" ".join(chips))
    if alert.reason:
        st.caption(common.plain(alert.reason))
    if (result := triaged.get(alert.alert_id)) is not None:
        note = f"Agent triage ({result.provider}): {result.alert.reason}"
        if result.guards:
            note += " Code guards: " + "; ".join(result.guards)
        st.caption(common.plain(note))


def feed(now: datetime) -> None:
    visible = [replay.as_of(a, alerts, now) for a in alerts if (a.raised_at or a.ts) <= now]
    st.markdown(f"#### Alerts ({len(visible)})")
    if not visible:
        st.info("No alerts yet at this time.")
        return
    for i, incident in enumerate(replay.incidents(visible)):
        colour = SEVERITY_COLOUR.get(incident.severity, "gray")
        name = rule_names.get(incident.rule_id, incident.rule_id)
        count = len(incident.alerts)
        when = f"{incident.first:%H:%M:%S}"
        if count > 1:
            when += f"-{incident.last:%H:%M:%S}"
        severity = f":{colour}[**{incident.severity}**]"
        title = f"{severity} · {count} × {name} · {place(incident.zone)} · {when}"
        with st.expander(title, expanded=i == 0, icon=":material/notifications_active:"):
            for alert in reversed(incident.alerts):
                show_alert(alert)


def telemetry(now: datetime) -> None:
    with common.day_index() as index:
        packet = index.telemetry_at(now)
    cells = st.columns(4)
    if packet is None:
        st.caption("No telemetry yet.")
        return
    cells[0].metric("Altitude (m)", f"{packet.alt_m:.0f}")
    cells[1].metric("Battery (%)", f"{packet.battery:.0f}")
    cells[2].metric("Status", packet.status)
    cells[3].metric("To dock (m)", f"{replay.dock_distance_m(packet):.0f}")


@st.fragment(run_every=1 if state["monitor_playing"] else None)
def panel() -> None:
    if state["monitor_playing"] and not state.pop("monitor_fresh", False):
        state["monitor_t"] = min(state["monitor_t"] + SPEEDS[state["monitor_speed"]], total)
        if state["monitor_t"] >= total:
            state["monitor_playing"] = False
            st.rerun(scope="app")  # show the Play button again and stop the timer
    state.pop("monitor_fresh", None)
    current, now = replay.at_playhead(spans, state["monitor_t"])
    if current.segment_id != state["monitor_segment"] or state.pop("monitor_seeked", False):
        st.rerun(scope="app")  # the video on the left must change or seek too
    st.markdown(f"### :material/schedule: {now:%H:%M:%S}")
    state["monitor_slider"] = int(state["monitor_t"])
    st.slider(
        "Replay position",
        0,
        total,
        key="monitor_slider",
        on_change=seek,
        format="%d s",
        label_visibility="collapsed",
    )
    telemetry(now)
    feed(now)


with right:
    panel()
