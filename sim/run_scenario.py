"""Ingest a text scenario into the SQLite index.

uv run python -m sim.run_scenario night_intrusion [--db data/dev/night_intrusion.db]
"""

import argparse
import sys
from pathlib import Path

from core.index import Index
from core.schemas import Detection, Expected, FrameRecord, TelemetryPacket, TextFrame
from core.sync import match_telemetry
from sim.text_parser import Fallback, parse_description

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "sim" / "scenarios"


def _read_jsonl(path: Path, model):
    return [model.model_validate_json(line) for line in path.read_text().splitlines() if line]


def load_scenario(folder: Path) -> tuple[list[TextFrame], list[TelemetryPacket], Expected]:
    return (
        _read_jsonl(folder / "frames.jsonl", TextFrame),
        _read_jsonl(folder / "telemetry.jsonl", TelemetryPacket),
        Expected.model_validate_json((folder / "expected.json").read_text()),
    )


def ingest(folder: Path, db_path: Path, fallback: Fallback | None = None) -> dict[str, int]:
    """Replace the contents of db_path with this scenario."""
    frames, telemetry, _ = load_scenario(folder)
    telemetry.sort(key=lambda p: p.ts)
    counts = {"frames": 0, "detections": 0, "stale_frames": 0}
    with Index(db_path) as index:
        index.clear()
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
            for obj in parse_description(frame.desc, fallback=fallback):
                index.add_detection(
                    Detection(
                        frame_id=frame.frame_id,
                        cls=obj.cls,
                        conf=1.0,
                        object_zone=obj.object_zone,
                        colour=obj.colour,
                    )
                )
                counts["detections"] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenario", help="name under sim/scenarios, or a scenario folder")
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
    counts = ingest(folder, db)
    print(f"{folder.name} -> {db}: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
