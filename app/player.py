"""Data for the live monitor's player (no Streamlit here, so it is unit-tested).

The browser has one clock: the playing video. Everything else on the monitor follows it, so it is
precomputed here and the browser only looks up the latest entry at or before the playhead:
- `telemetry`: a sample every half second of footage
- `feeds`: the alert feed as HTML, one snapshot per moment it changes (an alert is raised or a
  safety override takes effect), built with the tested replay helpers.
- `captions`: what the camera sees, in words: each captioned frame, carried forward until the next
  one. Each segment starts with an empty row, so a caption never runs into the next clip.
- `logs`: the event log lines ("Blue car spotted at driveway, 08:12."); the browser shows the last
  `LOG_LINES` at or before the playhead.
All text from the day (captions, reasons, model replies) is HTML-escaped in the feed; captions and
log lines are plain text with tags removed, and the browser sets them with textContent.
"""

import re
from bisect import bisect_right
from datetime import datetime
from html import escape

from app import replay
from core.index import Index

STEP_S = 0.5
SEVERITY_CLASS = {"CRITICAL": "red", "HIGH": "red", "MED": "orange", "LOW": "yellow"}
STATIC = "app/static/clips"
LOG_LINES = 6
_TAG = re.compile(r"<[^>]*>")


def _text(value: str | None) -> str:
    """Plain text: no tags (captions are wrapped in <untrusted>) and no stray angle brackets."""
    return " ".join(_TAG.sub("", value or "").replace("<", "").replace(">", "").split())


def _place(zone: str | None) -> str:
    return (zone or "unknown place").replace("_", " ")


def _alert_html(alert, triage) -> str:
    when = (alert.raised_at or alert.ts).strftime("%H:%M:%S")
    chips = [
        f'<span class="chip blue">Drone: {escape(alert.drone_action or "none")}</span>',
        f'<span class="chip violet">Human: {escape(alert.human_action or "none")}</span>',
    ]
    if alert.overridden_by_safety:
        chips.append('<span class="chip red">Safety override</span>')
    parts = [f"<p><b>{when}</b> · {escape(alert.message)}</p>", f"<p>{' '.join(chips)}</p>"]
    if alert.reason:
        parts.append(f'<p class="muted">{escape(alert.reason)}</p>')
    if triage is not None:
        note = f"Agent triage ({triage.provider}): {triage.alert.reason}"
        if triage.guards:
            note += " Code guards: " + "; ".join(triage.guards)
        if triage.tool_calls:
            note += " Tools used: " + ", ".join(c.get("name", "?") for c in triage.tool_calls)
        parts.append(f'<p class="muted">{escape(note)}</p>')
    return '<div class="alert">' + "".join(parts) + "</div>"


def _feed_html(alerts, now, rule_names, triaged) -> str:
    visible = [replay.as_of(a, alerts, now) for a in alerts if (a.raised_at or a.ts) <= now]
    head = f"<h4>Alerts ({len(visible)})</h4>"
    if not visible:
        return head + '<div class="info">No alerts yet at this time.</div>'
    blocks = []
    for incident in replay.incidents(visible):
        colour = SEVERITY_CLASS.get(incident.severity, "gray")
        when = incident.first.strftime("%H:%M:%S")
        if len(incident.alerts) > 1:
            when += "-" + incident.last.strftime("%H:%M:%S")
        name = rule_names.get(incident.rule_id, incident.rule_id)
        title = (
            f'<b class="sev {colour}">{incident.severity}</b> · {len(incident.alerts)} × '
            f"{escape(name)} · {escape(_place(incident.zone))} · {when}"
        )
        body = "".join(
            _alert_html(a, triaged.get(a.alert_id)) for a in reversed(incident.alerts)
        )
        blocks.append(
            f'<details data-incident="{escape(incident.incident_id)}">'
            f"<summary>{title}</summary>{body}</details>"
        )
    return head + "".join(blocks)


def build(index: Index, triaged: dict, rule_names: dict | None = None) -> dict:
    segments = index.segments()
    spans = replay.spans(segments)
    alerts = index.query_alerts()
    rule_names = rule_names or {}
    notes = {s["segment_id"]: s.get("note") or "" for s in segments}
    total = replay.total_seconds(spans)

    segs, offset = [], 0
    for span in spans:
        segs.append(
            {
                "id": span.segment_id,
                "label": span.label,
                "note": notes.get(span.segment_id, ""),
                "start": span.start.strftime("%H:%M:%S"),
                "start_iso": span.start.isoformat(),
                "end_iso": span.end.isoformat(),
                "offset": offset,
                "seconds": span.seconds,
                "src": f"{STATIC}/{span.segment_id}.mp4",
            }
        )
        offset += span.seconds

    telemetry = []
    t = 0.0
    while t <= total:
        _, now = replay.at_playhead(spans, t)
        packet = index.telemetry_at(now)
        if packet is not None:
            telemetry.append(
                {
                    "t": t,
                    "alt": round(packet.alt_m),
                    "battery": round(packet.battery),
                    "status": packet.status,
                    "dock": round(replay.dock_distance_m(packet)),
                }
            )
        t += STEP_S

    changes = {0.0}
    for alert in alerts:
        changes.add(replay.playhead_of(spans, alert.raised_at or alert.ts))
        if (when := replay.override_at(alert, alerts)) is not None:
            changes.add(replay.playhead_of(spans, when))
    feeds = []
    for t in sorted(c for c in changes if c <= total):
        _, now = replay.at_playhead(spans, t)
        feeds.append({"t": t, "html": _feed_html(alerts, now, rule_names, triaged)})

    return {
        "segments": segs,
        "total": total,
        "telemetry": telemetry,
        "feeds": feeds,
        "captions": _captions(index, spans, segs),
        "logs": _logs(index, spans, total),
    }


def _captions(index: Index, spans, segs: list[dict]) -> list[dict]:
    rows = [
        {"t": float(s["offset"]), "seg": s["id"], "frame_id": None, "at": "", "text": ""}
        for s in segs
    ]
    ends = {s["id"]: s["offset"] + s["seconds"] for s in segs}
    for frame in index.query_frames():
        text = _text(frame["caption"])
        if not text or frame["segment_id"] not in ends:
            continue
        t = replay.playhead_of(spans, datetime.fromisoformat(frame["ts"]))
        if t >= ends[frame["segment_id"]]:  # the clip's last instant is the next clip's first
            continue
        rows.append(
            {
                "t": t,
                "seg": frame["segment_id"],
                "frame_id": frame["frame_id"],
                "at": frame["ts"][11:19],
                "text": text,
            }
        )
    # the empty row of a segment comes before a caption at the same moment
    rows.sort(key=lambda r: (r["t"], r["frame_id"] is not None))
    return rows


def _logs(index: Index, spans, total: float) -> list[dict]:
    rows, last = [], None
    for event in index.query_events():
        line = _text(event.attributes.get("log"))
        if not line or line == last:  # one tracker often logs the same line twice in a row
            continue
        t = replay.playhead_of(spans, event.ts)
        if t > total:
            continue
        rows.append({"t": t, "line": line})
        last = line
    rows.sort(key=lambda r: r["t"])
    return rows


def _latest(rows: list[dict], t: float) -> dict | None:
    i = bisect_right([r["t"] for r in rows], t)
    return rows[i - 1] if i else None


def feed_at(data: dict, t: float) -> str:
    return _latest(data["feeds"], t)["html"]


def telemetry_at(data: dict, t: float) -> dict | None:
    return _latest(data["telemetry"], t)


def caption_at(data: dict, t: float) -> dict | None:
    row = _latest(data["captions"], t)
    return row if row and row["text"] else None


def log_at(data: dict, t: float) -> list[dict]:
    i = bisect_right([r["t"] for r in data["logs"]], t)
    return data["logs"][max(0, i - LOG_LINES) : i]


def start_at(data: dict, raw: str | None) -> float:
    """The ?t= start position, clamped to the day; anything unreadable starts at 0."""
    try:
        t = float(raw or 0)
    except ValueError:
        return 0.0
    return min(max(t, 0.0), float(data["total"]))
