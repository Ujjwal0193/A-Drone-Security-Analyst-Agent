"""Timeline and search: filter or search the recording's frames, open one, browse events and
the vehicles seen (plan §5.12.2)."""

import json
import re
from datetime import datetime

import streamlit as st

from agent.tools import Toolbox
from app import common
from core.index import Index

PAGE_SIZE = 24
COLUMNS = 4
CLASSES = ("any", "person", "car", "truck", "bus", "motorcycle", "bicycle")
QUESTION_WORDS = {"what", "when", "was", "were", "how", "did", "does", "is", "are", "who", "why"}
STOP_WORDS = QUESTION_WORDS | {"the", "a", "an", "come", "came", "there", "any", "at", "in", "on"}
TAG = re.compile(r"</?untrusted>")

common.header("Timeline and search")
state = st.session_state
recording = st.selectbox(
    "Recording",
    list(common.RECORDINGS),
    format_func=common.RECORDINGS.get,
    key="timeline_recording",
    on_change=lambda: state.pop("timeline_frame", None),  # frame ids differ per recording
)


def clean(text: str | None) -> str:
    return common.plain(TAG.sub("", text or ""))


def card_caption(frame: dict, by_id: dict) -> str:
    """A frame's own caption, or the earlier caption that still describes its scene."""
    if own := clean(frame["caption"]):
        return own[:90]
    ref = by_id.get(frame.get("caption_ref"))
    if ref and (borrowed := clean(ref["caption"])):
        return f"same scene as {ref['ts'][11:19]}: {borrowed[:70]}"
    return "no caption for this frame"


def search_terms(text: str) -> tuple[str, bool]:
    """Keywords for the full-text index, and whether the input reads like a question."""
    words = re.findall(r"[\w-]+", text.lower())
    question = text.strip().endswith("?") or bool(words and words[0] in QUESTION_WORDS)
    if question:
        words = [w for w in words if w not in STOP_WORDS]
    return " ".join(words), question


def details(index: Index, frame_id: int) -> None:
    frame = Toolbox(index).get_frame(frame_id)
    if "error" in frame:
        st.warning(f"No frame {frame_id} in this recording.")
        return
    row = index.db.execute("SELECT thumb FROM frames WHERE frame_id = ?", [frame_id]).fetchone()
    with st.container(border=True):
        st.markdown(f"#### Frame {frame_id} · {frame['ts'][11:19]} · {frame['camera_zone']}")
        image, info = st.columns([3, 2])
        if row and row["thumb"] and (common.DATA / row["thumb"]).is_file():
            image.image(str(common.DATA / row["thumb"]))
        caption = clean(frame["caption"]) or "none"
        if (ref := frame.get("caption_from_frame")) is not None:
            at = index.db.execute("SELECT ts FROM frames WHERE frame_id = ?", [ref]).fetchone()
            when = f" at {at['ts'][11:19]}" if at else ""
            caption += f" *(same scene: caption of frame {ref}{when})*"
        info.markdown(f"**Caption:** {caption}")
        telemetry = frame["telemetry"]
        battery = telemetry["battery"]
        info.markdown(
            f"**Telemetry:** altitude {telemetry['alt_m'] or 0:.0f} m · "
            f"Battery {battery if battery is not None else '?'} %"
            + (" · stale" if telemetry["stale"] else "")
        )
        if st.button("Close", key="timeline_close"):
            state.pop("timeline_frame", None)
            st.rerun()
        st.markdown(f"**Detections ({len(frame['detections'])})**")
        if frame["detections"]:
            st.dataframe(
                [
                    {
                        "object": d["cls"],
                        "colour": d["colour"] or "",
                        "entity": d["entity_id"] or "",
                        "zone": d["object_zone"] or "",
                        "confidence": d["conf"],
                    }
                    for d in frame["detections"]
                ],
                hide_index=True,
            )


def frames_tab(index: Index) -> None:
    every = index.query_frames()
    if not every:
        st.info("This recording has no frames.")
        return
    first = datetime.fromisoformat(every[0]["ts"])
    last = datetime.fromisoformat(every[-1]["ts"])
    zones = sorted({f["camera_zone"] for f in every if f["camera_zone"]})
    by_id = {f["frame_id"]: f for f in every}

    query = st.text_input(
        "Search the captions",
        key="timeline_q",
        placeholder='e.g. "truck", "blue car", "person"',
    )
    filters = st.columns([3, 1, 1, 1])
    start, end = filters[0].slider(
        "Time", min_value=first, max_value=last, value=(first, last), format="HH:mm:ss"
    )
    cls = filters[1].selectbox("Object", CLASSES)
    zone = filters[2].selectbox("Zone", ["any", *zones])
    entity = filters[3].text_input("Entity", placeholder="V-001").strip() or None

    picked = index.query_frames(
        start=start,
        end=end,
        cls=None if cls == "any" else cls,
        zone=None if zone == "any" else zone,
        entity_id=entity,
    )
    if query.strip():
        terms, question = search_terms(query)
        if question:
            st.info(
                "That reads like a question: **Ask the agent** answers questions in plain "
                "English. Below are the frames whose captions match its keywords."
            )
        hits = (
            {f["frame_id"] for f in index.search(terms, start, end, limit=1000)} if terms else set()
        )
        picked = [f for f in picked if f["frame_id"] in hits]
    st.markdown(f"**{len(picked)} matching frames**")

    if "timeline_frame" in state:
        details(index, int(state["timeline_frame"]))
    if not picked:
        return
    pages = max(1, -(-len(picked) // PAGE_SIZE))
    page = st.number_input("Page", 1, pages, 1, key="timeline_page") if pages > 1 else 1
    shown = picked[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    for i in range(0, len(shown), COLUMNS):
        for column, frame in zip(st.columns(COLUMNS), shown[i : i + COLUMNS], strict=False):
            with column.container(border=True):
                thumb = frame.get("thumb")
                if thumb and (common.DATA / thumb).is_file():
                    st.image(str(common.DATA / thumb))
                st.caption(
                    f"{frame['ts'][11:19]} · {frame['camera_zone']} · {card_caption(frame, by_id)}"
                )
                if st.button("Details", key=f"frame_{frame['frame_id']}"):
                    state["timeline_frame"] = frame["frame_id"]
                    st.rerun()


def events_tab(index: Index) -> None:
    events = index.query_events()
    st.markdown(f"**{len(events)} events**: an object entering, moving, staying or leaving.")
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


def entities_tab(index: Index) -> None:
    rows = index.db.execute(
        "SELECT entity_id, cls, attrs, visits, first_seen, last_seen FROM entities "
        "WHERE cls NOT IN ('person', 'animal') ORDER BY visits DESC, first_seen"
    ).fetchall()
    if not rows:
        st.info("No vehicles in this recording.")
        return
    returning = [r for r in rows if r["visits"] > 1]
    st.markdown(
        f"**{len(rows)} vehicles**, {len(returning)} seen on more than one visit "
        "(matched by appearance across visits)."
    )
    for i in range(0, len(returning), 3):
        for column, row in zip(st.columns(3), returning[i : i + 3], strict=False):
            attrs = json.loads(row["attrs"] or "{}")
            thumb = index.db.execute(
                "SELECT f.thumb FROM detections d JOIN frames f USING (frame_id) "
                "WHERE d.entity_id = ? AND f.thumb IS NOT NULL ORDER BY f.ts LIMIT 1",
                [row["entity_id"]],
            ).fetchone()
            with column.container(border=True):
                if thumb and (common.DATA / thumb["thumb"]).is_file():
                    st.image(str(common.DATA / thumb["thumb"]))
                kind = " ".join(
                    filter(None, [attrs.get("colour"), attrs.get("vtype") or row["cls"]])
                )
                st.markdown(
                    f"**{row['entity_id']}** · {common.plain(kind)} · {row['visits']} visits"
                )
                st.caption(f"First {row['first_seen'][11:16]}, last {row['last_seen'][11:16]}")
    with st.expander("All vehicles"):
        st.dataframe(
            [
                {
                    "entity": r["entity_id"],
                    "type": r["cls"],
                    "colour": json.loads(r["attrs"] or "{}").get("colour") or "",
                    "visits": r["visits"],
                    "first seen": r["first_seen"][11:19],
                    "last seen": r["last_seen"][11:19],
                }
                for r in rows
            ],
            hide_index=True,
        )


st.caption(
    "IDs: **V-025** is vehicle 25 and **P-003** is person 3, numbered in the order they were "
    "first seen. A vehicle keeps its ID when it returns (matched by appearance); a person is "
    "followed only while in view, so a new visit gets a new number."
)
with Index(common.recording_db(recording)) as index:
    frames, events, entities = st.tabs(["Frames", "Events", "Vehicles"])
    with frames:
        frames_tab(index)
    with events:
        events_tab(index)
    with entities:
        entities_tab(index)
