"""Read-only tools the agent may call (plan §5.11), and the schemas the LLM sees.

Every tool:
- reads the SQLite index only (writes happen in code, after validation and the safety guard);
- returns a JSON-safe dict with the frame_ids and ts of what it found, so answers can cite them;
- wraps feed text (captions) with `wrap_untrusted`;
- caps long lists at MAX_ROWS and says how many there were in total.

The toolbox remembers every frame_id it has shown the model (`seen_frames`). Code uses that set
to drop citations the model made up.

raise_alert / update_alert are not exposed to the model. The agent's triage JSON is applied by
code (agent/triage.py), after pydantic validation and the safety guard, so a prompt injection
can't write to the alert table.
"""

import json
import re
from datetime import datetime
from typing import Any

from agent.prompts import wrap_untrusted
from core.aliases import canonical_class
from core.index import Index, _iso
from core.rules import load_rules, safety_conditions
from core.schemas import TelemetryPacket
from core.zones import distance_m, load_property_map

MAX_ROWS = 25
# HH:MM or HH:MM:SS, also inside an ISO timestamp
CLOCK = re.compile(r"(?<![\d:])(\d\d:\d\d)(:\d\d)?(?![\d:])")

_TIME = {"type": "string", "description": "ISO time YYYY-MM-DDTHH:MM:SS, property-local"}
_CLS = {
    "type": "string",
    "description": "object class or alias, e.g. person, car, truck (pickup/F150), bus",
}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "count_objects",
        "description": (
            "Count distinct objects (entities) and frames per class in a time range. Without "
            "cls, returns every class seen. Gives the first and last frame for each class. "
            "Use for 'what objects were seen', 'how many', 'was there a ...'."
        ),
        "parameters": {
            "type": "object",
            "properties": {"cls": _CLS, "start": _TIME, "end": _TIME},
        },
    },
    {
        "name": "query_events",
        "description": (
            "Events (ENTERED, DWELLING, MOVED, EXITED, SAFETY) in time order, filtered by "
            "class, zone, time range or entity. Use for 'when did ... arrive/leave'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cls": _CLS,
                "zone": {"type": "string"},
                "start": _TIME,
                "end": _TIME,
                "entity_id": {"type": "string"},
                "type": {
                    "type": "string",
                    "enum": ["ENTERED", "DWELLING", "MOVED", "EXITED", "SAFETY"],
                },
            },
        },
    },
    {
        "name": "search_frames",
        "description": (
            "Keyword search over frame captions (colours, clothing, makes, actions). Class "
            "words match their aliases. Returns matching frames in time order."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "keywords, e.g. 'blue truck'"},
                "start": _TIME,
                "end": _TIME,
                "k": {"type": "integer", "description": "max frames to return (default 8)"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "get_entity_history",
        "description": (
            "One tracked object (e.g. V-001 vehicle, P-001 person): class, attributes, tag "
            "(unknown or whitelisted), visits with times, zones and frames."
        ),
        "parameters": {
            "type": "object",
            "properties": {"entity_id": {"type": "string"}},
            "required": ["entity_id"],
        },
    },
    {
        "name": "get_frame",
        "description": "One frame: time, zone, caption, detections and drone telemetry.",
        "parameters": {
            "type": "object",
            "properties": {"frame_id": {"type": "integer"}},
            "required": ["frame_id"],
        },
    },
    {
        "name": "get_telemetry",
        "description": "The last drone telemetry packet at or before a time.",
        "parameters": {
            "type": "object",
            "properties": {"ts": _TIME},
            "required": ["ts"],
        },
    },
    {
        "name": "get_drone_state",
        "description": (
            "Drone battery, status, distance to dock and the safety conditions active at a "
            "time (default: now). Check this before recommending a drone action."
        ),
        "parameters": {"type": "object", "properties": {"ts": _TIME}},
    },
    {
        "name": "list_alerts",
        "description": "Alerts already raised by the rules, in time order.",
        "parameters": {"type": "object", "properties": {"start": _TIME, "end": _TIME}},
    },
]

TOOL_NAMES = frozenset(spec["name"] for spec in TOOL_SPECS)


def _cap(rows: list, limit: int = MAX_ROWS) -> dict:
    """Keep the first and last rows of a long list: the edges matter most for 'when'."""
    if len(rows) <= limit:
        return {"total": len(rows), "rows": rows}
    head = limit - limit // 3
    return {
        "total": len(rows),
        "rows": rows[:head] + rows[-(limit - head) :],
        "note": f"showing first {head} and last {limit - head} of {len(rows)}",
    }


def _parse_time(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return _iso(datetime.fromisoformat(str(value)).replace(tzinfo=None))


class ToolError(ValueError):
    """A bad argument. The loop sends the message back to the model as the tool result."""


class Toolbox:
    def __init__(
        self,
        index: Index,
        now: datetime | str | None = None,
        rules: dict | None = None,
        property_map: dict | None = None,
    ):
        self.index = index
        self.rules = rules or {rule.rule_id: rule for rule in load_rules()}
        self.property_map = property_map or load_property_map()
        self.seen_frames: dict[int, str] = {}  # frame_id -> ts, everything shown to the model
        self.seen_times: set[str] = set()  # clock times shown to the model
        span = self.span()
        self.now = _parse_time(now) if now else (span[1] if span else None)

    # bookkeeping

    def span(self) -> tuple[str, str] | None:
        row = self.index.db.execute("SELECT MIN(ts), MAX(ts) FROM frames").fetchone()
        return (row[0], row[1]) if row and row[0] else None

    def zones(self) -> list[str]:
        return sorted(self.property_map["zones"])

    def frame_exists(self, frame_id: int) -> bool:
        sql = "SELECT 1 FROM frames WHERE frame_id = ?"
        return self.index.db.execute(sql, [frame_id]).fetchone() is not None

    def reset(self) -> None:
        """Forget what was shown: call at the start of each request."""
        self.seen_frames.clear()
        self.seen_times.clear()

    def _saw(self, frame_id: int | None) -> None:
        # the frame's own time: an event can be stamped later than the frame it points at
        if frame_id is not None and (ts := self._ts_of(int(frame_id))):
            self.seen_frames[int(frame_id)] = ts

    def call(self, name: str, args: dict | None) -> dict:
        """Run one tool by name. Errors come back as a result, never as an exception."""
        if name not in TOOL_NAMES:
            return {"error": f"unknown tool {name!r}; use one of {sorted(TOOL_NAMES)}"}
        try:
            result = getattr(self, name)(**(args or {}))
            for short, seconds in CLOCK.findall(tool_result_text(result)):
                self.seen_times.update((short, short + seconds))
            return result
        except (ToolError, ValueError, TypeError) as exc:
            return {"error": str(exc)[:300]}

    # tools

    def count_objects(self, cls=None, start=None, end=None) -> dict:
        where, params = ["1=1"], []
        if cls:
            canon = canonical_class(str(cls))
            if canon is None:
                return {"classes": {}, "note": f"{cls!r} is not a known object class"}
            where.append("d.cls = ?")
            params.append(canon)
        for op, value in ((">=", start), ("<=", end)):
            if (value := _parse_time(value)) is not None:
                where.append(f"f.ts {op} ?")
                params.append(value)
        sql = f"""
            SELECT d.cls, COUNT(DISTINCT d.entity_id) AS objects,
                   COUNT(DISTINCT d.frame_id) AS frames
            FROM detections d JOIN frames f ON f.frame_id = d.frame_id
            WHERE {" AND ".join(where)} GROUP BY d.cls ORDER BY d.cls"""
        classes = {}
        for row in self.index.db.execute(sql, params).fetchall():
            edge = f"""
                SELECT f.frame_id, f.ts FROM detections d JOIN frames f
                ON f.frame_id = d.frame_id WHERE {" AND ".join(where)} AND d.cls = ?
                ORDER BY f.ts {{}}, f.frame_id LIMIT 1"""
            first = self.index.db.execute(edge.format("ASC"), [*params, row["cls"]]).fetchone()
            last = self.index.db.execute(edge.format("DESC"), [*params, row["cls"]]).fetchone()
            for frame in (first, last):
                self._saw(frame["frame_id"])
            classes[row["cls"]] = {
                "objects": row["objects"],
                "frames": row["frames"],
                "first": {"frame_id": first["frame_id"], "ts": first["ts"]},
                "last": {"frame_id": last["frame_id"], "ts": last["ts"]},
            }
        return {"classes": classes}

    def query_events(
        self, cls=None, zone=None, start=None, end=None, entity_id=None, type=None
    ) -> dict:
        events = self.index.query_events(
            cls=cls, zone=zone, start=_parse_time(start), end=_parse_time(end), entity_id=entity_id
        )
        rows = []
        for e in events:
            if type and e.type != type:
                continue
            ts = _iso(e.ts)
            self._saw(e.frame_id)
            row = {
                "event_id": e.event_id,
                "ts": ts,
                "type": e.type,
                "entity_id": e.entity_id,
                "zone": e.zone,
                "frame_id": e.frame_id,
            }
            if e.dwell_s:
                row["dwell_s"] = round(e.dwell_s)
            if e.type == "EXITED" and e.frame_id in self.seen_frames:
                # the stored ts is when the exit was noticed; the model gets last_seen only
                row["ts"] = row["last_seen"] = self.seen_frames[e.frame_id]
            if "log" in e.attributes:
                row["log"] = e.attributes["log"]
            rows.append(row)
        return _cap(rows)

    def search_frames(self, text, start=None, end=None, k=8) -> dict:
        k = max(1, min(int(k or 8), MAX_ROWS))
        frames = self.index.search(str(text), _parse_time(start), _parse_time(end))
        result = _cap([self._frame_row(f) for f in frames], k)
        result["mode"] = "keyword"  # semantic search was cut (plan §10.1)
        return result

    def get_entity_history(self, entity_id) -> dict:
        entity = self.index.get_entity(str(entity_id))
        if entity is None:
            return {"error": f"no entity {entity_id!r}"}
        sql = """SELECT e.ts, e.type, e.zone, e.frame_id FROM events e
                 WHERE e.entity_id = ? ORDER BY e.ts, e.event_id"""
        visits, current = [], None
        for row in self.index.db.execute(sql, [entity.entity_id]):
            self._saw(row["frame_id"])
            if row["type"] == "ENTERED" or current is None:
                current = {"start": row["ts"], "zones": [], "frames": []}
                visits.append(current)
            # "end" is the last time seen, not when the exit was noticed
            current["end"] = self.seen_frames.get(row["frame_id"], row["ts"])
            if row["zone"] and row["zone"] not in current["zones"]:
                current["zones"].append(row["zone"])
            if row["frame_id"] is not None:
                current["frames"].append(row["frame_id"])
        for visit in visits:  # first and last frame are enough to cite
            frames = visit["frames"]
            visit["frames"] = sorted({frames[0], frames[-1]}) if frames else []
        return {
            "entity_id": entity.entity_id,
            "cls": entity.cls,
            "attributes": entity.attributes,
            "tag": entity.tag,
            "first_seen": _iso(entity.first_seen),
            "last_seen": _iso(entity.last_seen),
            "visits": entity.visits,
            "visit_log": visits[-10:],
        }

    def get_frame(self, frame_id) -> dict:
        row = self.index.db.execute(
            "SELECT * FROM frames WHERE frame_id = ?", [int(frame_id)]
        ).fetchone()
        if row is None:
            return {"error": f"no frame {frame_id}"}
        dets = self.index.db.execute(
            "SELECT cls, colour, object_zone, entity_id, conf FROM detections WHERE frame_id = ?",
            [row["frame_id"]],
        ).fetchall()
        result = self._frame_row(dict(row))
        result["detections"] = [dict(d) for d in dets]
        result["telemetry"] = {
            "alt_m": row["alt_m"],
            "battery": row["battery"],
            "stale": bool(row["telemetry_stale"]),
        }
        return result

    def get_telemetry(self, ts) -> dict:
        packet = self.index.telemetry_at(_parse_time(ts))
        if packet is None:
            return {"error": f"no telemetry at or before {ts}"}
        return packet.model_dump(mode="json")

    def get_drone_state(self, ts=None) -> dict:
        at = _parse_time(ts) or self.now
        packet = self.index.telemetry_at(at) if at else None
        if packet is None:
            return {"ts": at, "status": "unknown", "active_safety_conditions": {}}
        return state_of(packet, self.rules, self.property_map)

    def list_alerts(self, start=None, end=None) -> dict:
        rows = []
        for a in self.index.query_alerts(_parse_time(start), _parse_time(end)):
            ts = _iso(a.ts)
            for frame_id in a.evidence_frames:
                self._saw(frame_id)
            rows.append(
                {
                    "alert_id": a.alert_id,
                    "ts": ts,
                    "rule_id": a.rule_id,
                    "severity": a.severity,
                    "message": a.message,
                    "entity_id": a.entity_id,
                    "drone_action": a.drone_action,
                    "human_action": a.human_action,
                    "evidence_frames": a.evidence_frames,
                    "source": a.source,
                }
            )
        return _cap(rows)

    # helpers

    def _ts_of(self, frame_id: int) -> str | None:
        row = self.index.db.execute("SELECT ts FROM frames WHERE frame_id = ?", [frame_id])
        found = row.fetchone()
        return found[0] if found else None

    def _frame_row(self, frame: dict) -> dict:
        self._saw(frame["frame_id"])
        row = {
            "frame_id": frame["frame_id"],
            "ts": frame["ts"],
            "camera_zone": frame.get("camera_zone"),
        }
        caption = frame.get("caption")
        if not caption and (ref := frame.get("caption_ref")) is not None:
            sql = "SELECT caption FROM frames WHERE frame_id = ?"
            if linked := self.index.db.execute(sql, [ref]).fetchone():
                caption, row["caption_from_frame"] = linked[0], ref
        return row | {"caption": wrap_untrusted(caption)}


def state_of(packet: TelemetryPacket, rules: dict, property_map: dict) -> dict:
    """Drone state for one packet: the safety conditions come from the same code as the rules."""
    dock = tuple(property_map["dock"])
    return {
        "ts": _iso(packet.ts),
        "status": packet.status,
        "battery": packet.battery,
        "alt_m": packet.alt_m,
        "camera_zone": packet.camera_zone,
        "distance_to_dock_m": round(distance_m((packet.lat, packet.lon), dock)),
        "active_safety_conditions": safety_conditions(packet, rules, property_map),
    }


def tool_result_text(result: dict) -> str:
    return json.dumps(result, default=str, separators=(",", ":"))
