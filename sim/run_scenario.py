"""Run a text scenario end to end: frames -> events -> alerts -> SQLite.

uv run python -m sim.run_scenario night_intrusion [--db data/dev/night_intrusion.db]
"""

import argparse
import sys
from pathlib import Path

from core.engine import Engine
from core.events import TEXT, Observation
from core.index import Index
from core.rules import load_rules
from core.safety import leading_verb
from core.schemas import (
    Alert,
    Detection,
    Expected,
    ExpectedAlert,
    FrameRecord,
    Rule,
    TelemetryPacket,
    TextFrame,
)
from core.sync import match_telemetry
from core.zones import resolve_zone
from sim.text_parser import Fallback, ParsedObject, parse_description

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "sim" / "scenarios"
TS_TOLERANCE_S = 5


def _read_jsonl(path: Path, model):
    return [model.model_validate_json(line) for line in path.read_text().splitlines() if line]


def load_scenario(folder: Path) -> tuple[list[TextFrame], list[TelemetryPacket], Expected]:
    return (
        _read_jsonl(folder / "frames.jsonl", TextFrame),
        _read_jsonl(folder / "telemetry.jsonl", TelemetryPacket),
        Expected.model_validate_json((folder / "expected.json").read_text()),
    )


def _observation(obj: ParsedObject, camera_zone: str | None) -> Observation:
    zone = resolve_zone(obj.object_zone, camera_zone)
    return Observation(
        cls=obj.cls,
        zone=zone,
        colour=obj.colour,
        make=obj.make,
        crossed=obj.action == "climb" and zone == "perimeter_fence",
    )


def compare_alerts(expected: list[ExpectedAlert], actual: list[Alert]) -> list[str]:
    """Every difference between the two: rule, severity, ts (±5 s) and drone action verb."""
    unmatched = list(actual)
    problems = []
    for want in expected:
        match = next(
            (
                a
                for a in unmatched
                if a.rule_id == want.rule_id
                and a.severity == want.severity
                and abs((a.ts - want.ts).total_seconds()) <= TS_TOLERANCE_S
                and leading_verb(a.drone_action) == want.drone_action
            ),
            None,
        )
        if match:
            unmatched.remove(match)
        else:
            problems.append(
                f"missing {want.rule_id} {want.severity} {want.ts:%H:%M:%S} {want.drone_action}"
            )
    problems += [
        f"unexpected {a.rule_id} {a.severity} {a.ts:%H:%M:%S} {a.drone_action}" for a in unmatched
    ]
    return problems


def ingest(
    folder: Path,
    db_path: Path,
    fallback: Fallback | None = None,
    extra_rules: list[Rule] | None = None,
) -> dict[str, int]:
    """Replace the contents of db_path with this scenario. extra_rules: owner rules."""
    frames, telemetry, _ = load_scenario(folder)
    telemetry.sort(key=lambda p: p.ts)
    engine = Engine(load_rules() + list(extra_rules or []), config=TEXT)
    fed = 0  # telemetry packets already given to the engine
    counts = {"frames": 0, "detections": 0, "stale_frames": 0}
    with Index(db_path) as index:
        index.clear()
        for packet in telemetry:
            index.add_telemetry(packet)
        for frame in sorted(frames, key=lambda f: f.ts):
            packet, stale = match_telemetry(frame.ts, telemetry)
            record = FrameRecord(
                frame_id=frame.frame_id,
                ts=frame.ts,
                source="text",
                camera_zone=packet.camera_zone if packet else None,
                caption=frame.desc,
                telemetry_ref=packet.ts.isoformat(timespec="seconds") if packet else None,
                telemetry_stale=stale,
            )
            index.add_frame(
                record,
                alt_m=packet.alt_m if packet else None,
                battery=packet.battery if packet else None,
            )
            counts["frames"] += 1
            counts["stale_frames"] += stale
            while fed < len(telemetry) and telemetry[fed].ts <= frame.ts:
                engine.telemetry(telemetry[fed])
                fed += 1
            camera_zone = record.camera_zone
            objects = parse_description(frame.desc, fallback=fallback)
            update = engine.frame(
                frame.frame_id, frame.ts, [_observation(o, camera_zone) for o in objects]
            )
            for obj, entity_id in zip(objects, update.entity_ids, strict=True):
                index.add_detection(
                    Detection(
                        frame_id=frame.frame_id,
                        cls=obj.cls,
                        conf=1.0,
                        object_zone=obj.object_zone,
                        colour=obj.colour,
                    ),
                    entity_id=entity_id,
                )
                counts["detections"] += 1
        for packet in telemetry[fed:]:
            engine.telemetry(packet)
        for entity in engine.entities.values():
            index.add_entity(entity)
        for event in engine.events:
            index.add_event(event)
        for alert in engine.alerts:
            index.add_alert(alert)
    return counts | {"events": len(engine.events), "alerts": len(engine.alerts)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenario", help="name under sim/scenarios, or a scenario folder")
    parser.add_argument("--llm", action="store_true", help="LLM fallback for odd phrasing")
    parser.add_argument("--db", type=Path, help="default: data/dev/<scenario>.db")
    args = parser.parse_args(argv)

    folder = Path(args.scenario)
    if not (folder / "frames.jsonl").exists():
        folder = SCENARIO_DIR / args.scenario
    if not (folder / "frames.jsonl").exists():
        known = ", ".join(sorted(p.name for p in SCENARIO_DIR.iterdir() if p.is_dir()))
        print(f"unknown scenario: {args.scenario} (known: {known})", file=sys.stderr)
        return 2
    db = args.db or ROOT / "data" / "dev" / f"{folder.name}.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    fallback = None
    if args.llm:
        from agent.parser_fallback import llm_parser
        from agent.providers import from_env

        fallback = llm_parser(from_env())
    counts = ingest(folder, db, fallback=fallback)
    print(f"{folder.name} -> {db}: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    with Index(db) as index:
        for alert in index.query_alerts():
            print(
                f"  [{alert.severity}] {alert.message} drone={alert.drone_action} "
                f"human={alert.human_action}"
                + (" (safety override)" if alert.overridden_by_safety else "")
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
