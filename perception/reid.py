"""Vehicle re-identification across visits (plan §5.7, §6.3). People are never re-identified.

score = 0.6 * cos(embedding) + 0.3 * attribute match + 0.1 * size match

A false merge hides a stranger, a false split only adds a record, so tau is set high. On top of
the score, three rules that need no tuning:
- two tracks on screen together are different vehicles;
- a parked vehicle is only matched within its own place: look-alike parked cars in other places
  are where appearance alone goes wrong, and being parked is no evidence of an arrival;
- a vehicle last seen parked in this place has been there all along, so it is not a new visit.
  Being in its own spot is strong evidence, so such a match needs only SPOT_TAU.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

W_EMB, W_ATTR, W_SIZE = 0.6, 0.3, 0.1
EMA = 0.3  # weight of the newest sighting in the stored embedding
SPOT_IOU = 0.5
SPOT_BONUS = 0.1  # ranking only: prefer the car that is in this very spot
SPOT_TAU = 0.80  # lowest score of a car seen again in its own spot (reid_sweep.json)
VISIT_GAP_S = 600


@dataclass(frozen=True)
class Candidate:
    """One vehicle track, ready to be matched."""

    key: str
    segment: str
    scene: str  # segments filmed at the same place share a scene
    cls: str
    start: datetime
    end: datetime
    emb: tuple[float, ...] | None  # unit length; None when no whole view was seen
    colour: str | None
    vtype: str | None
    size: float  # box area / frame area
    stationary: bool
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True)
class Assignment:
    entity_id: str
    continuing: bool  # was there all along: not a new visit
    score: float | None  # None for a new entity


@dataclass
class _Known:
    cls: str
    emb: tuple[float, ...] | None
    colour: str | None
    vtype: str | None
    size: float
    last: Candidate
    seen: list[Candidate] = field(default_factory=list)


def _unit(values) -> tuple[float, ...]:
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return tuple(v / norm for v in values)


def _iou(a, b) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h
    return w * h / union if union else 0.0


def score(a, b) -> float:
    """`a` and `b` are candidates or stored entities."""
    cos = max(0.0, math.sumprod(a.emb, b.emb))
    attributes = [
        0.5 if x is None or y is None else float(x == y)
        for x, y in ((a.colour, b.colour), (a.vtype, b.vtype))
    ]
    size = min(a.size, b.size) / max(a.size, b.size) if a.size and b.size else 0.5
    return W_EMB * cos + W_ATTR * sum(attributes) / len(attributes) + W_SIZE * size


def same_spot(a: Candidate, b: Candidate) -> bool:
    return a.scene == b.scene and a.stationary and b.stationary and _iou(a.bbox, b.bbox) >= SPOT_IOU


class Gallery:
    def __init__(self, tau: float):
        self.tau = tau
        self._known: dict[str, _Known] = {}

    def embedding(self, entity_id: str) -> tuple[float, ...] | None:
        return self._known[entity_id].emb

    def has_spot_match(self, new: Candidate) -> bool:
        return any(same_spot(new, old) for known in self._known.values() for old in known.seen)

    def assign(self, new: Candidate) -> Assignment:
        best_id, best = None, 0.0
        for entity_id, known in self._known.items():
            if new.emb is None or known.emb is None or not self._eligible(new, known):
                continue
            value = score(new, known)
            spot = any(same_spot(new, old) for old in known.seen)
            if not (value >= self.tau or (spot and value >= SPOT_TAU)):
                continue
            rank = value + (SPOT_BONUS if spot else 0.0)
            if rank > best:
                best_id, best, matched = entity_id, rank, value
        if best_id is None:
            entity_id = f"V-{len(self._known) + 1:03d}"
            self._known[entity_id] = _Known(
                new.cls, new.emb, new.colour, new.vtype, new.size, new, [new]
            )
            return Assignment(entity_id, False, None)
        known = self._known[best_id]
        continuing = known.last.stationary and known.last.scene == new.scene
        known.emb = _unit(
            [(1 - EMA) * a + EMA * b for a, b in zip(known.emb, new.emb, strict=True)]
        )
        known.colour = known.colour or new.colour
        known.vtype = known.vtype or new.vtype
        known.size = new.size
        known.last = new
        known.seen.append(new)
        return Assignment(best_id, continuing, round(matched, 4))

    def _eligible(self, new: Candidate, known: _Known) -> bool:
        if known.cls != new.cls:
            return False
        if any(
            old.segment == new.segment and old.start <= new.end and new.start <= old.end
            for old in known.seen
        ):
            return False
        if any(old.scene == new.scene for old in known.seen):
            return True
        return not new.stationary and any(not old.stationary for old in known.seen)


def assign_all(candidates: list[Candidate], tau: float) -> tuple[Gallery, dict[str, Assignment]]:
    """Segment by segment in time order; cars still in their own spot are settled first."""
    gallery, out = Gallery(tau), {}
    segments: dict[str, list[Candidate]] = {}
    for c in sorted(candidates, key=lambda c: (c.start, c.key)):
        segments.setdefault(c.segment, []).append(c)
    for group in segments.values():
        parked_first = sorted(group, key=lambda c: not gallery.has_spot_match(c))
        for c in parked_first:
            out[c.key] = gallery.assign(c)
    return gallery, out


def sweep(
    candidates: list[Candidate], pairs: list[tuple[str, str, bool]], taus: list[float]
) -> list[dict]:
    """Run the whole gallery at each tau. `pairs` are labelled (key, key, same vehicle?)."""
    by_key = {c.key: c for c in candidates}
    rows = []
    for tau in taus:
        _, assigned = assign_all(candidates, tau)
        ids = {key: a.entity_id for key, a in assigned.items()}
        last_end: dict[str, datetime] = {}
        returned = set()
        for c in sorted(candidates, key=lambda c: (c.start, c.key)):
            entity = ids[c.key]
            gap = (c.start - last_end[entity]).total_seconds() if entity in last_end else 0
            if gap >= VISIT_GAP_S and not assigned[c.key].continuing:
                returned.add(entity)
            last_end[entity] = max(c.end, last_end.get(entity, c.end))
        labelled = [(a, b, same) for a, b, same in pairs if a in by_key and b in by_key]
        rows.append(
            {
                "tau": tau,
                "entities": len(set(ids.values())),
                "returning_entities": len(returned),
                "false_merges": sum(not same and ids[a] == ids[b] for a, b, same in labelled),
                "false_splits": sum(same and ids[a] != ids[b] for a, b, same in labelled),
            }
        )
    return rows


def rates(same: list[float], different: list[float], taus: list[float]) -> list[dict]:
    """How often a threshold is wrong on pair scores whose truth is known."""
    return [
        {
            "tau": tau,
            "false_accept_rate": round(sum(s >= tau for s in different) / len(different), 4)
            if different
            else None,
            "false_reject_rate": round(sum(s < tau for s in same) / len(same), 4) if same else None,
        }
        for tau in taus
    ]
