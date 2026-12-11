"""The simulated patrol day (plan §2.2, §5.0) and the checks that keep it honest."""

import json
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict
from shapely.geometry import Polygon

from core.zones import load_property_map


class Segment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    clip: str  # relative to the data directory
    clip_start_s: float
    clip_end_s: float
    property_start: time
    camera_zone: str
    label: str = ""  # shown in the UI, e.g. that the footage is replayed
    replay_of: str | None = None
    note: str = ""
    scene: str | None = None  # segments filmed at the same place share one
    view: Literal["ground", "aerial"] = "ground"  # aerial: looking straight down


class Sighting(BaseModel):
    """A vehicle picked out by eye: the box around `point` (native pixels) at clip time at_s."""

    model_config = ConfigDict(extra="forbid")

    segment: str
    at_s: float
    point: tuple[float, float]


class ReidCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    same: bool  # are a and b the same vehicle?
    a: Sighting
    b: Sighting


class BatteryDrop(BaseModel):
    """A scripted battery fault (simulated telemetry): the level is set at this property time."""

    model_config = ConfigDict(extra="forbid")

    at: time
    level: float


class DayManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    property_tz: str
    date: date
    segments: list[Segment]
    reid_negative_checks: list[str] = []
    reid_checks: list[ReidCheck] = []
    known_gaps: list[str] = []
    battery_drops: list[BatteryDrop] = []


def load_manifest(path: Path) -> DayManifest:
    return DayManifest.model_validate(yaml.safe_load(Path(path).read_text()))


def scene_name(segment: Segment) -> str:
    return segment.scene or Path(segment.clip).stem


def _zone_problems(path: Path, width: int, height: int) -> list[str]:
    data = json.loads(path.read_text())
    known = load_property_map()["zones"]
    found = []
    if (data.get("width"), data.get("height")) != (width, height):
        found.append(f"{path.name}: frame size does not match the clip's {width}x{height}")
    shapes = dict(data.get("zones", {}))
    for name, ring in shapes.items():
        if name not in known:
            found.append(f"{path.name}: unknown zone {name}")
        if len(ring) < 3 or not Polygon(ring).is_valid or Polygon(ring).area == 0:
            found.append(f"{path.name}: {name} is not a valid polygon")
    if line := data.get("perimeter_line"):
        shapes["perimeter_line"] = [line["a"], line["b"], line["inside"]]
    for name, ring in shapes.items():
        if not all(0 <= x <= width and 0 <= y <= height for x, y in ring):
            found.append(f"{path.name}: {name} has a point outside the frame")
    return found


def schedule_problems(day: DayManifest) -> list[str]:
    """Checks on the day itself that need no files."""
    found = []
    for drop in day.battery_drops:
        at = datetime.combine(day.date, drop.at)
        inside = any(
            datetime.combine(day.date, s.property_start)
            <= at
            <= datetime.combine(day.date, s.property_start)
            + timedelta(seconds=s.clip_end_s - s.clip_start_s)
            for s in day.segments
        )
        if not inside:
            found.append(f"battery drop at {drop.at} is not inside any segment")
        if not 0 <= drop.level <= 100:
            found.append(f"battery drop at {drop.at}: level {drop.level} is not 0-100")
    return found


PRIVATE = re.compile(r"private:\s*\w")


def _names_source(line: str) -> bool:
    """A web page, or footage that is not online: `private: <who gave it>`."""
    return "https://" in line or bool(PRIVATE.search(line))


def problems(data_dir: Path, clips: dict[str, tuple[float, int, int]]) -> list[str]:
    """Everything wrong with the day. `clips` maps a clip path to (duration_s, width, height)."""
    day = load_manifest(data_dir / "day_manifest.yaml")
    sources = (data_dir / "SOURCES.md").read_text().splitlines()
    known = load_property_map()["zones"]
    found, seen, windows, zone_files = schedule_problems(day), set(), [], {}
    for s in day.segments:
        if s.id in seen:
            found.append(f"{s.id}: duplicate id")
        if s.replay_of is not None and s.replay_of not in seen:
            found.append(f"{s.id}: replay_of does not name an earlier segment")
        seen.add(s.id)
        if s.camera_zone not in known:
            found.append(f"{s.id}: unknown zone {s.camera_zone}")
        if s.clip_end_s <= s.clip_start_s:
            found.append(f"{s.id}: empty range")
        start = datetime.combine(day.date, s.property_start)
        end = start + timedelta(seconds=max(0.0, s.clip_end_s - s.clip_start_s))
        found += [
            f"{s.id}: overlaps {i} on the property clock"
            for i, a, b in windows
            if start < b and a < end
        ]
        windows.append((s.id, start, end))
        if not (data_dir / s.clip).is_file() or s.clip not in clips:
            found.append(f"{s.id}: missing clip {s.clip}")
            continue
        duration, width, height = clips[s.clip]
        if s.clip_start_s < 0 or s.clip_end_s > duration:
            found.append(f"{s.id}: range {s.clip_start_s}-{s.clip_end_s} s is outside the clip")
        zone_files[s.clip] = (width, height)
        zone_path = data_dir / "zones" / f"{Path(s.clip).stem}.json"
        # camera drift is measured from the segment's first frame, so the zones must be too
        if zone_path.is_file():
            if json.loads(zone_path.read_text()).get("ref_s", 0) != s.clip_start_s:
                found.append(f"{s.id}: {zone_path.name} ref_s is not the segment's start")

    for clip in zone_files:
        name = Path(clip).name
        if not any(name in line and _names_source(line) for line in sources):
            found.append(f"{name}: no source URL (or private: who gave it) in SOURCES.md")
        if not (data_dir / "zones" / f"{Path(clip).stem}.json").is_file():
            found.append(f"{name}: no zone file")
    # every zone file is checked, including any the manifest no longer uses
    for path in sorted((data_dir / "zones").glob("*.json")):
        size = next((s for c, s in zone_files.items() if Path(c).stem == path.stem), None)
        if size is None:
            found.append(f"{path.name}: zone file has no clip in the manifest")
            continue
        found += _zone_problems(path, *size)
        if not (data_dir / "overlays" / f"{path.stem}.png").is_file():
            found.append(f"{path.name}: no overlay PNG")
    return found
