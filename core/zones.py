"""Polygons, zone precedence, line crossing and geofence geometry (plan §4.2, §5.5)."""

import json
import math
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from shapely.geometry import LineString, Point, Polygon

Xy = tuple[float, float]

PROPERTY_MAP = Path(__file__).resolve().parents[1] / "data" / "property_map.json"

# Where polygons overlap, the more sensitive zone wins.
PRIORITY = ("restricted_area",)


@dataclass(frozen=True)
class Line:
    """A fence line in pixels. `inside` is any point on the property side."""

    a: Xy
    b: Xy
    inside: Xy


@dataclass(frozen=True)
class ClipZones:
    zones: dict[str, list[Xy]]
    perimeter: Line | None = None


@cache
def load_property_map() -> dict:
    return json.loads(PROPERTY_MAP.read_text())


def load_clip_zones(path: Path) -> ClipZones:
    data = json.loads(Path(path).read_text())
    zones = {name: [tuple(p) for p in points] for name, points in data.get("zones", {}).items()}
    line = data.get("perimeter_line")
    perimeter = Line(*(tuple(line[k]) for k in ("a", "b", "inside"))) if line else None
    return ClipZones(zones, perimeter)


def bottom_centre(bbox: tuple[float, float, float, float]) -> Xy:
    x1, _, x2, y2 = bbox
    return ((x1 + x2) / 2, y2)


def zone_at(point: Xy, polygons: dict[str, list[Xy]]) -> str | None:
    hits = [name for name, ring in polygons.items() if Polygon(ring).covers(Point(point))]
    return next((name for name in PRIORITY if name in hits), hits[0] if hits else None)


def resolve_zone(object_zone: str | None, camera_zone: str | None) -> str | None:
    return object_zone or camera_zone


def _side(line: Line, point: Xy) -> float:
    (ax, ay), (bx, by) = line.a, line.b
    return (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)


def crossed_inward(line: Line, previous: Xy, current: Xy) -> bool:
    """True if the move previous -> current goes through the fence towards the inside."""
    inside = _side(line, line.inside)
    if _side(line, previous) * inside >= 0 or _side(line, current) * inside <= 0:
        return False
    return LineString([previous, current]).intersects(LineString([line.a, line.b]))


def inside_boundary(position: Xy, boundary: list[Xy]) -> bool:
    return Polygon(boundary).covers(Point(position))


def distance_m(a: Xy, b: Xy) -> float:
    """Great-circle distance between two (lat, lon) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(h))
