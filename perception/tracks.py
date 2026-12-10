"""Per-track clean-up after the detector and tracker (§5.3-§5.6): class vote, debounce,
stationary test and best-crop choice."""

import math
from collections import Counter
from dataclasses import dataclass
from statistics import median

CLASSES = {name: name for name in ("person", "car", "truck", "bus", "motorcycle", "bicycle")}
CLASSES |= {name: "animal" for name in ("dog", "cat", "horse", "cow")}
CLASSES |= {"small vehicle": "car", "large vehicle": "truck"}  # the aerial detector's names
MIN_SAMPLES = 3
MIN_CONF = 0.5  # average over the track
EDGE_PX = 3  # a box this close to the border is cut off
STILL_SHIFT = 0.35  # of the box's short side
STILL_GROWTH = 1.6  # area ratio
LOCATE_S = 0.5


@dataclass(frozen=True)
class Det:
    t: float  # clip seconds
    track_id: int
    cls: str
    conf: float
    bbox: tuple[float, float, float, float]
    sharp: float = 0.0  # variance of the Laplacian of the crop


def map_class(coco_name: str) -> str | None:
    return CLASSES.get(coco_name)


def _area(box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _centre(box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[round(q * (len(ordered) - 1))]


@dataclass
class Track:
    track_id: int
    cls: str
    dets: list[Det]  # in time order
    frame_size: tuple[int, int]

    @property
    def start(self) -> float:
        return self.dets[0].t

    @property
    def end(self) -> float:
        return self.dets[-1].t

    @property
    def conf(self) -> float:
        return sum(d.conf for d in self.dets) / len(self.dets)

    @property
    def box(self) -> tuple[float, float, float, float]:
        return tuple(median(d.bbox[i] for d in self.dets) for i in range(4))

    @property
    def size(self) -> float:
        """Typical box area as a fraction of the frame."""
        width, height = self.frame_size
        return median(_area(d.bbox) for d in self.dets) / (width * height)

    @property
    def stationary(self) -> bool:
        x1, y1, x2, y2 = self.box
        centre = _centre((x1, y1, x2, y2))
        shifts = [math.dist(_centre(d.bbox), centre) for d in self.dets]
        areas = [_area(d.bbox) for d in self.dets]
        growth = _percentile(areas, 0.9) / max(_percentile(areas, 0.1), 1.0)
        still = _percentile(shifts, 0.9) < STILL_SHIFT * min(x2 - x1, y2 - y1)
        return still and growth < STILL_GROWTH

    def best(self, n: int = 3) -> list[Det]:
        """Whole (not cut off) views, biggest and sharpest first."""
        width, height = self.frame_size
        whole = [
            d
            for d in self.dets
            if d.bbox[0] > EDGE_PX
            and d.bbox[1] > EDGE_PX
            and d.bbox[2] < width - EDGE_PX
            and d.bbox[3] < height - EDGE_PX
        ]
        return sorted(whole, key=lambda d: _area(d.bbox) * d.sharp, reverse=True)[:n]

    def near(self, t: float) -> Det | None:
        det = min(self.dets, key=lambda d: abs(d.t - t))
        return det if abs(det.t - t) <= LOCATE_S else None


def build_tracks(dets: list[Det], frame_size: tuple[int, int]) -> list[Track]:
    grouped: dict[int, list[Det]] = {}
    for det in sorted(dets, key=lambda d: (d.t, d.track_id)):
        grouped.setdefault(det.track_id, []).append(det)
    tracks = []
    for track_id, own in grouped.items():
        cls = Counter(d.cls for d in own).most_common(1)[0][0]
        track = Track(track_id, cls, own, frame_size)
        if len(own) >= MIN_SAMPLES and track.conf >= MIN_CONF:
            tracks.append(track)
    return sorted(tracks, key=lambda t: (t.start, t.track_id))


def locate(tracks: list[Track], t: float, point: tuple[float, float]) -> Track | None:
    """The track whose box holds `point` around time t; the smallest box wins."""
    x, y = point
    hits = []
    for track in tracks:
        det = track.near(t)
        if det and det.bbox[0] <= x <= det.bbox[2] and det.bbox[1] <= y <= det.bbox[3]:
            hits.append((_area(det.bbox), track.track_id, track))
    return min(hits, key=lambda h: h[:2])[2] if hits else None
