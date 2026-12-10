"""SQLite + FTS5 index (plan §4.3, §5.8). Results are always ordered by time."""

import json
import re
import sqlite3
import struct
from datetime import datetime
from pathlib import Path

from core.aliases import CLASS_ALIASES, canonical_class, normalise_text
from core.schemas import (
    Alert,
    Detection,
    Entity,
    Event,
    FrameRecord,
    TelemetryPacket,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames(frame_id INTEGER PRIMARY KEY, ts TEXT, source TEXT,
    segment_id TEXT, camera_zone TEXT, caption TEXT, thumb TEXT, alt_m REAL, battery REAL,
    telemetry_ref TEXT, telemetry_stale INT DEFAULT 0, caption_ref INT);
CREATE TABLE IF NOT EXISTS detections(id INTEGER PRIMARY KEY, frame_id INT, cls TEXT, conf REAL,
    x1 REAL, y1 REAL, x2 REAL, y2 REAL, track_id INT, entity_id TEXT, object_zone TEXT,
    colour TEXT, crop_path TEXT);
CREATE TABLE IF NOT EXISTS entities(entity_id TEXT PRIMARY KEY, cls TEXT, attrs TEXT,
    first_seen TEXT, last_seen TEXT, visits INT, tag TEXT, emb BLOB);
CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY, ts TEXT, type TEXT, entity_id TEXT,
    track_id INT, zone TEXT, frame_id INT, dwell_s REAL, attrs TEXT);
CREATE TABLE IF NOT EXISTS rules(rule_id TEXT PRIMARY KEY, name TEXT, source TEXT, spec TEXT,
    enabled INT);
CREATE TABLE IF NOT EXISTS alerts(alert_id TEXT PRIMARY KEY, ts TEXT, rule_id TEXT,
    severity TEXT, entity_id TEXT, zone TEXT, reason TEXT, drone_action TEXT, human_action TEXT,
    evidence TEXT, status TEXT, source TEXT, overridden_by_safety INT, message TEXT,
    incident_id TEXT, raised_at TEXT);
CREATE TABLE IF NOT EXISTS telemetry(ts TEXT PRIMARY KEY, packet TEXT);
CREATE TABLE IF NOT EXISTS segments(segment_id TEXT PRIMARY KEY, start TEXT, "end" TEXT,
    camera_zone TEXT, label TEXT, replay_of TEXT, note TEXT, clip TEXT);
CREATE TABLE IF NOT EXISTS caption_emb(frame_id INTEGER PRIMARY KEY, emb BLOB);
CREATE VIRTUAL TABLE IF NOT EXISTS frames_fts USING fts5(caption, content='frames',
    content_rowid='frame_id');
CREATE TRIGGER IF NOT EXISTS frames_ai AFTER INSERT ON frames BEGIN
    INSERT INTO frames_fts(rowid, caption) VALUES (new.frame_id, new.caption); END;
CREATE TRIGGER IF NOT EXISTS frames_ad AFTER DELETE ON frames BEGIN
    INSERT INTO frames_fts(frames_fts, rowid, caption)
    VALUES ('delete', old.frame_id, old.caption); END;
CREATE INDEX IF NOT EXISTS idx_frames_ts ON frames(ts);
CREATE INDEX IF NOT EXISTS idx_det_cls ON detections(cls, frame_id);
CREATE INDEX IF NOT EXISTS idx_det_frame ON detections(frame_id);
CREATE INDEX IF NOT EXISTS idx_events_entity ON events(entity_id, ts);
"""
TABLES = (
    "frames",
    "detections",
    "entities",
    "events",
    "rules",
    "alerts",
    "caption_emb",
    "telemetry",
    "segments",
)

_STOPWORDS = set(
    "a an the all any show find me list of at in on near by with and or event events".split()
)
# Spellings the FTS tokenizer splits into two tokens.
_SPLIT_SPELLINGS = {"truck": ("f 150", "pick up")}


def _iso(value: datetime | str) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.isoformat(timespec="seconds")


def _fts_query(text: str) -> str:
    """Build a safe FTS5 query: every term quoted, class words expanded to all aliases."""
    groups = []
    for word in re.findall(r"\w+", normalise_text(text)):
        if word in _STOPWORDS:
            continue
        cls = canonical_class(word)
        terms = (*CLASS_ALIASES[cls], *_SPLIT_SPELLINGS.get(cls, ())) if cls else (word,)
        groups.append("(" + " OR ".join(f'"{term}"' for term in terms) + ")")
    return " AND ".join(groups)


def _time_filter(column: str, start, end) -> tuple[list[str], list]:
    where, params = [], []
    if start is not None:
        where.append(f"{column} >= ?")
        params.append(_iso(start))
    if end is not None:
        where.append(f"{column} <= ?")
        params.append(_iso(end))
    return where, params


def _where(clauses: list[str]) -> str:
    return f"WHERE {' AND '.join(clauses)}" if clauses else ""


class Index:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._upgrade()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.db.commit()
        self.db.close()

    def _upgrade(self) -> None:
        """Add columns that older databases do not have."""
        added = {
            "alerts": (("message", "TEXT"), ("incident_id", "TEXT"), ("raised_at", "TEXT")),
            "frames": (("caption_ref", "INT"),),
        }
        for table, columns in added.items():
            present = {row["name"] for row in self.db.execute(f"PRAGMA table_info({table})")}
            for column, kind in columns:
                if column not in present:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

    def clear(self) -> None:
        for table in TABLES:
            self.db.execute(f"DELETE FROM {table}")

    def _insert(self, table: str, row: dict, replace: bool = False) -> None:
        verb = "INSERT OR REPLACE" if replace else "INSERT"
        marks = ", ".join("?" * len(row))
        self.db.execute(
            f"{verb} INTO {table}({', '.join(row)}) VALUES ({marks})", list(row.values())
        )

    # writes

    def add_frame(
        self,
        frame: FrameRecord,
        alt_m: float | None = None,
        battery: float | None = None,
        caption_ref: int | None = None,  # uncaptioned: the frame whose caption applies
    ) -> None:
        row = frame.model_dump()
        row["ts"] = _iso(frame.ts)
        row["thumb"] = row.pop("thumb_path")
        extra = {"alt_m": alt_m, "battery": battery, "caption_ref": caption_ref}
        self._insert("frames", row | extra)

    def add_telemetry(self, packet: TelemetryPacket) -> None:
        row = {"ts": _iso(packet.ts), "packet": packet.model_dump_json()}
        self._insert("telemetry", row, replace=True)

    def add_segment(self, segment_id, start, end, camera_zone, label="", replay_of=None,
                    note="", clip=None) -> None:
        """A part of the video day. The UI shows its label, e.g. that footage is replayed."""
        row = {"segment_id": segment_id, "start": _iso(start), '"end"': _iso(end)}
        row |= {"camera_zone": camera_zone, "label": label, "replay_of": replay_of}
        self._insert("segments", row | {"note": note, "clip": clip}, replace=True)

    def add_detection(self, det: Detection, entity_id: str | None = None) -> None:
        row = det.model_dump(exclude={"bbox"})
        row.update(zip(("x1", "y1", "x2", "y2"), det.bbox or (None,) * 4, strict=True))
        self._insert("detections", row | {"entity_id": entity_id})

    def add_entity(self, entity: Entity) -> None:
        row = entity.model_dump(exclude={"attributes", "emb"})
        row["first_seen"] = _iso(entity.first_seen)
        row["last_seen"] = _iso(entity.last_seen)
        row["attrs"] = json.dumps(entity.attributes)
        emb = entity.emb
        row["emb"] = struct.pack(f"<{len(emb)}f", *emb) if emb is not None else None
        self._insert("entities", row, replace=True)

    def add_event(self, event: Event) -> None:
        row = event.model_dump(exclude={"attributes"})
        row["ts"] = _iso(event.ts)
        row["attrs"] = json.dumps(event.attributes)
        self._insert("events", row, replace=True)

    def add_alert(self, alert: Alert) -> None:
        row = alert.model_dump(exclude={"evidence_frames"})
        row["ts"] = _iso(alert.ts)
        row["raised_at"] = _iso(alert.raised_at) if alert.raised_at else None
        row["evidence"] = json.dumps(alert.evidence_frames)
        self._insert("alerts", row, replace=True)

    # reads

    def query_frames(self, start=None, end=None, cls=None, zone=None, entity_id=None) -> list[dict]:
        where, params = _time_filter("f.ts", start, end)
        det, det_params = ["d.frame_id = f.frame_id"], []
        if cls is not None:
            det.append("d.cls = ?")
            det_params.append(canonical_class(cls))
        if entity_id is not None:
            det.append("d.entity_id = ?")
            det_params.append(entity_id)
        if zone is not None:
            det.append("COALESCE(d.object_zone, f.camera_zone) = ?")
            det_params.append(zone)
        if det_params:
            clause = f"EXISTS (SELECT 1 FROM detections d WHERE {' AND '.join(det)})"
            params += det_params
            if zone is not None and cls is None and entity_id is None:
                # an empty view still counts as footage of that zone
                clause = (
                    f"({clause} OR (f.camera_zone = ? AND NOT EXISTS "
                    "(SELECT 1 FROM detections d WHERE d.frame_id = f.frame_id)))"
                )
                params.append(zone)
            where.append(clause)
        sql = f"SELECT f.* FROM frames f {_where(where)} ORDER BY f.ts, f.frame_id"
        return [dict(row) for row in self.db.execute(sql, params)]

    def search(self, text: str, start=None, end=None, limit: int = 200) -> list[dict]:
        match = _fts_query(text)
        if not match:
            return []
        where, params = _time_filter("f.ts", start, end)
        sql = (
            "SELECT f.* FROM frames_fts JOIN frames f ON f.frame_id = frames_fts.rowid "
            f"{_where(['frames_fts MATCH ?', *where])} ORDER BY f.ts, f.frame_id LIMIT ?"
        )
        return [dict(row) for row in self.db.execute(sql, [match, *params, limit])]

    def query_events(
        self, cls=None, zone=None, start=None, end=None, entity_id=None
    ) -> list[Event]:
        where, params = _time_filter("e.ts", start, end)
        if cls is not None:
            where.append("COALESCE(en.cls, json_extract(e.attrs, '$.cls')) = ?")
            params.append(canonical_class(cls))
        if zone is not None:
            where.append("e.zone = ?")
            params.append(zone)
        if entity_id is not None:
            where.append("e.entity_id = ?")
            params.append(entity_id)
        sql = (
            "SELECT e.* FROM events e LEFT JOIN entities en ON en.entity_id = e.entity_id "
            f"{_where(where)} ORDER BY e.ts, e.event_id"
        )
        events = []
        for row in self.db.execute(sql, params):
            data = dict(row)
            data["attributes"] = json.loads(data.pop("attrs"))
            events.append(Event(**data))
        return events

    def get_entity(self, entity_id: str) -> Entity | None:
        row = self.db.execute("SELECT * FROM entities WHERE entity_id = ?", [entity_id]).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["attributes"] = json.loads(data.pop("attrs"))
        blob = data["emb"]
        data["emb"] = list(struct.unpack(f"<{len(blob) // 4}f", blob)) if blob else None
        return Entity(**data)

    def telemetry_at(self, ts) -> TelemetryPacket | None:
        """The last packet at or before ts."""
        sql = "SELECT packet FROM telemetry WHERE ts <= ? ORDER BY ts DESC LIMIT 1"
        row = self.db.execute(sql, [_iso(ts)]).fetchone()
        return TelemetryPacket.model_validate_json(row["packet"]) if row else None

    def segments(self) -> list[dict]:
        sql = "SELECT * FROM segments ORDER BY start, segment_id"
        return [dict(row) for row in self.db.execute(sql)]

    def query_alerts(self, start=None, end=None) -> list[Alert]:
        where, params = _time_filter("ts", start, end)
        sql = f"SELECT * FROM alerts {_where(where)} ORDER BY ts, alert_id"
        alerts = []
        for row in self.db.execute(sql, params):
            data = dict(row)
            data["evidence_frames"] = json.loads(data.pop("evidence"))
            alerts.append(Alert(**data))
        return alerts
