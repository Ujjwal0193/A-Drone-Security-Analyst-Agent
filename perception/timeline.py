"""Which frames to look at, and where they fall on the simulated property clock (§5.0-§5.2)."""

import math
from datetime import date, datetime, timedelta

from core.manifest import DayManifest, Segment
from sim.telemetry_gen import TRANSIT_S, Window

DETECT_FPS = 5
INDEX_FPS = 1
EPSILON = 1e-6


def sample_frames(pts: list[float], fps: float, start_s: float, end_s: float) -> list[int]:
    """Positions of the first frame at or after each sample time, using container timestamps."""
    step, due, chosen = 1 / fps, start_s, []
    for i, t in enumerate(pts):
        if t < start_s - EPSILON:
            continue
        if t >= end_s - EPSILON:
            break
        if t >= due - EPSILON:
            chosen.append(i)
            due += step * (math.floor((t - due) / step + EPSILON) + 1)
    return chosen


def property_ts(day: date, segment: Segment, t_clip: float) -> datetime:
    start = datetime.combine(day, segment.property_start)
    return start + timedelta(seconds=t_clip - segment.clip_start_s)


def segment_end(day: date, segment: Segment) -> datetime:
    return property_ts(day, segment, segment.clip_end_s)


def flight_windows(day: DayManifest) -> list[Window]:
    """One flight per segment, joined when the drone has no time to dock in between."""
    windows: list[Window] = []
    for s in sorted(day.segments, key=lambda s: s.property_start):
        start = datetime.combine(day.date, s.property_start)
        end = start + timedelta(seconds=math.ceil(s.clip_end_s - s.clip_start_s))
        last = windows[-1] if windows else None
        turnaround = timedelta(seconds=2 * TRANSIT_S + 1)
        if last and last.camera_zone == s.camera_zone and start - last.end < turnaround:
            windows[-1] = Window(last.start, end, s.camera_zone)
        else:
            windows.append(Window(start, end, s.camera_zone))
    return windows
