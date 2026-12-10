"""Deterministic dock-mission telemetry (plan §5.2) with fault injection.

Each window is one flight: docked -> launching -> hover over the zone -> rtd -> charging.
"""

import json
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from core.schemas import TelemetryPacket

PROPERTY_MAP = Path(__file__).resolve().parents[1] / "data" / "property_map.json"
TRANSIT_S = 30
HOVER_ALT_M = 30.0
DRAIN_PER_S = 0.05  # about 33 minutes of flight
CHARGE_PER_S = 0.1
HEARTBEAT_S = 60
JITTER_DEG = 0.00001  # about 1 m
DRIFT_LAT_DEG = 0.0025  # pushes any hover point outside the boundary


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    camera_zone: str


@dataclass(frozen=True)
class Dropout:
    start: datetime
    end: datetime  # exclusive


@dataclass(frozen=True)
class BatteryDrop:
    at: datetime
    level: float


@dataclass(frozen=True)
class GeofenceDrift:
    start: datetime
    end: datetime  # exclusive


@cache
def load_property_map() -> dict:
    return json.loads(PROPERTY_MAP.read_text())


def _plan(windows: list[Window]) -> list[tuple[datetime, str, str, float]]:
    """(ts, status, camera_zone, fraction of the way from the dock to the zone)."""
    zones = load_property_map()["zones"]
    steps = []
    free_from = None
    for w in sorted(windows, key=lambda w: w.start):
        if w.camera_zone not in zones:
            raise ValueError(f"unknown zone: {w.camera_zone}")
        launch = w.start - timedelta(seconds=TRANSIT_S)
        idle = launch - timedelta(seconds=HEARTBEAT_S)
        if free_from is not None:
            if free_from > launch:
                raise ValueError(f"window at {w.start} starts before the drone is back")
            idle = free_from
        while idle < launch:
            steps.append((idle, "docked" if not steps else "charging", w.camera_zone, 0.0))
            idle += timedelta(seconds=HEARTBEAT_S)
        for i in range(TRANSIT_S):
            ts = launch + timedelta(seconds=i)
            steps.append((ts, "launching", w.camera_zone, i / TRANSIT_S))
        for i in range(int((w.end - w.start).total_seconds()) + 1):
            steps.append((w.start + timedelta(seconds=i), "flying", w.camera_zone, 1.0))
        for i in range(1, TRANSIT_S + 1):
            ts = w.end + timedelta(seconds=i)
            steps.append((ts, "rtd", w.camera_zone, 1 - i / TRANSIT_S))
        free_from = w.end + timedelta(seconds=TRANSIT_S + 1)
    if free_from is not None:
        steps.append((free_from, "charging", steps[-1][2], 0.0))
    return steps


def generate_telemetry(
    windows: list[Window],
    seed: int = 0,
    start_battery: float = 100.0,
    dropouts: list[Dropout] = (),
    battery_drops: list[BatteryDrop] = (),
    drifts: list[GeofenceDrift] = (),
) -> list[TelemetryPacket]:
    rng = random.Random(seed)
    prop = load_property_map()
    dock_lat, dock_lon = prop["dock"]
    pending_drops = sorted(battery_drops, key=lambda d: d.at)
    battery = start_battery
    previous = None
    packets = []
    for ts, status, zone, fraction in _plan(windows):
        if previous:
            previous_ts, previous_status = previous
            elapsed = (ts - previous_ts).total_seconds()
            on_ground = previous_status in ("docked", "charging")
            battery += elapsed * (CHARGE_PER_S if on_ground else -DRAIN_PER_S)
            battery = min(max(battery, 0.0), 100.0)
        previous = (ts, status)
        while pending_drops and ts >= pending_drops[0].at:
            battery = pending_drops.pop(0).level
        zone_lat, zone_lon = prop["zones"][zone]
        lat = dock_lat + (zone_lat - dock_lat) * fraction + rng.uniform(-JITTER_DEG, JITTER_DEG)
        lon = dock_lon + (zone_lon - dock_lon) * fraction + rng.uniform(-JITTER_DEG, JITTER_DEG)
        altitude = HOVER_ALT_M * fraction + (rng.uniform(-0.3, 0.3) if fraction else 0.0)
        if any(d.start <= ts < d.end for d in drifts):
            lat += DRIFT_LAT_DEG
        if any(d.start <= ts < d.end for d in dropouts):
            continue
        packets.append(
            TelemetryPacket(
                ts=ts,
                lat=round(lat, 6),
                lon=round(lon, 6),
                alt_m=round(max(altitude, 0.0), 2),
                heading=round(rng.uniform(85, 95), 1),
                battery=round(battery, 2),
                camera_zone=zone,
                status=status,
            )
        )
    return packets
