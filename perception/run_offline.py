"""Build the video day: data/property.db, thumbnails, annotated clips and the re-ID sweep.

uv run --group perception python -m perception.run_offline [--tau 0.85] [--no-llm]

Detections and model answers are cached under perception/cache, so a rerun gives the same
result and spends no quota.
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import time
from collections import Counter
from pathlib import Path

from core.manifest import DayManifest, Segment, load_manifest, scene_name
from core.zones import load_clip_zones
from perception import day as day_builder
from perception import models, reid, timeline, tracks, video, vlm

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = ROOT / "perception" / "cache"
RESULTS = ROOT / "eval" / "results"
TAU = 0.995  # above every known-different pair (max 0.991); see report/notes.md S6
TAUS = [0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.97, 0.98, 0.99, 0.995, 0.999]
MIN_CROP_PX = 32  # smaller views are too few pixels to tell vehicles apart
VEHICLES = ("car", "truck", "bus", "motorcycle", "bicycle")
CAPTION_WIDTH = 1280
REQUEST_GAP_S = 5.0  # about 12 requests a minute, under the free per-minute limit
log = logging.getLogger("perception")


def clip_path(segment: Segment) -> Path:
    return DATA / segment.clip


def detect(segment: Segment) -> dict:
    """Frames sampled at 5 fps through the tracker, cached on disk."""
    path = clip_path(segment)
    key = json.dumps(
        [
            path.name,
            path.stat().st_size,
            segment.clip_start_s,
            segment.clip_end_s,
            timeline.DETECT_FPS,
            *models.DETECTORS[segment.view],
            models.CONF,
        ]
    )
    cached = CACHE / "detections" / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.json"
    if data := video.load_json(cached):
        return data
    started = time.monotonic()
    pts = video.timestamps(path, segment.clip_end_s)
    positions = timeline.sample_frames(
        pts, timeline.DETECT_FPS, segment.clip_start_s, segment.clip_end_s
    )
    tracker = models.Tracker(segment.view)
    samples, dets, changes, size, before = [], [], [], None, None
    for position, image in video.read(path, positions):
        t = pts[position]
        size = (image.shape[1], image.shape[0])
        now = video.histogram(image)
        if before is not None and video.changed(before, now):
            changes.append(t)
        before = now
        samples.append([position, t])
        try:
            for track_id, cls, conf, bbox in tracker(image):
                sharp = video.sharpness(video.crop(image, bbox, pad=0))
                dets.append([t, track_id, cls, conf, bbox, sharp])
        except Exception:  # one bad frame must not stop the day
            log.exception("%s: detection failed at %.1f s", segment.id, t)
    data = {
        "size": size,
        "samples": samples,
        "changes": changes,
        "dets": dets,
        "seconds": round(time.monotonic() - started, 1),
        "device": models.device(),
    }
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(data))
    return data


class Footage:
    """One segment's detections, tracks and the images cut from it."""

    def __init__(self, segment: Segment):
        self.segment = segment
        raw = detect(segment)
        self.raw = raw
        self.size = tuple(raw["size"])
        self.position = {t: position for position, t in raw["samples"]}
        self.samples = [t for _, t in raw["samples"]]
        dets = [tracks.Det(d[0], d[1], d[2], d[3], tuple(d[4]), d[5]) for d in raw["dets"]]
        self.tracks = tracks.build_tracks(dets, self.size)
        self.zones = load_clip_zones(DATA / "zones" / f"{Path(segment.clip).stem}.json")

    def images(self, times):
        """{clip time: image} for sampled times."""
        wanted = {self.position[t]: t for t in times}
        return {wanted[p]: img for p, img in video.read(clip_path(self.segment), list(wanted))}


def crops_of(footage: Footage) -> dict[int, list]:
    """Up to three whole, big, sharp views of each track."""
    chosen = {t.track_id: t.best(3) for t in footage.tracks}
    images = footage.images({d.t for best in chosen.values() for d in best})
    return {
        track_id: [video.crop(images[d.t], d.bbox) for d in best if d.t in images]
        for track_id, best in chosen.items()
    }


def read_attributes(day: DayManifest, footages, crops, reader) -> dict[tuple[str, int], dict]:
    keys, items = [], []
    for f in footages:
        for track in f.tracks:
            views = crops[f.segment.id][track.track_id]
            if views and min(views[0].shape[:2]) >= MIN_CROP_PX:  # enough pixels to judge
                keys.append((f.segment.id, track.track_id))
                items.append((track.cls, video.jpeg(video.resized(views[0], 384))))
    return {
        key: found
        for key, found in zip(keys, reader.attributes(items), strict=True)
        if found is not None
    }


def candidates_of(day: DayManifest, footages, crops, attributes) -> list[reid.Candidate]:
    embed = models.Embedder()
    out = []
    for f in footages:
        s = f.segment
        for track in f.tracks:
            if track.cls not in VEHICLES:
                continue
            big = [c for c in crops[s.id][track.track_id] if min(c.shape[:2]) >= MIN_CROP_PX]
            found = attributes.get((s.id, track.track_id), {})
            out.append(
                reid.Candidate(
                    key=f"{s.id}:{track.track_id}",
                    segment=s.id,
                    scene=scene_name(s),
                    cls=track.cls,
                    start=timeline.property_ts(day.date, s, track.start),
                    end=timeline.property_ts(day.date, s, track.end),
                    emb=embed(big) if big else None,
                    colour=found.get("colour"),
                    vtype=found.get("vtype"),
                    size=track.size,
                    stationary=track.stationary,
                    bbox=track.box,
                )
            )
    return out


def labelled_pairs(day: DayManifest, footages) -> list[tuple[str, str, str, bool]]:
    """(name, key a, key b, same vehicle) for the manifest's hand-picked checks."""
    by_id = {f.segment.id: f for f in footages}
    pairs = []
    for check in day.reid_checks:
        keys = []
        for sighting in (check.a, check.b):
            track = tracks.locate(by_id[sighting.segment].tracks, sighting.at_s, sighting.point)
            if track is None:
                raise ValueError(f"re-ID check {check.name!r}: no track at {sighting}")
            keys.append(f"{sighting.segment}:{track.track_id}")
        pairs.append((check.name, keys[0], keys[1], check.same))
    return pairs


def known_pairs(day: DayManifest, candidates) -> tuple[list[float], list[float]]:
    """Pair scores whose truth needs no hand labelling (see reid_sweep.json "assumptions")."""
    replayed = {s.id for s in day.segments if s.replay_of}
    usable = [c for c in candidates if c.emb is not None]
    same, different = [], []
    for i, a in enumerate(usable):
        for b in usable[i + 1 :]:
            if a.cls != b.cls:
                continue
            together = a.segment == b.segment and a.start <= b.end and b.start <= a.end
            if together and reid._iou(a.bbox, b.bbox) < 0.2:
                different.append(reid.score(a, b))
            elif a.segment != b.segment and not {a.segment, b.segment} & replayed:
                if reid.same_spot(a, b):
                    same.append(reid.score(a, b))
    return same, different


def run_sweep(day, footages, candidates, tau: float) -> dict:
    pairs = labelled_pairs(day, footages)
    by_key = {c.key: c for c in candidates}
    _, assigned = reid.assign_all(candidates, tau)
    same, different = known_pairs(day, candidates)

    def quantiles(xs: list[float]) -> list[float]:
        if not xs:
            return []
        ordered = sorted(xs)
        return [round(ordered[round(q * (len(xs) - 1))], 4) for q in (0, 0.05, 0.5, 0.95, 0.99, 1)]

    return {
        "chosen_tau": tau,
        "score": "0.6*cos(CLIP ViT-B/32) + 0.3*attribute match + 0.1*size match",
        "assumptions": {
            "same": "parked in the same spot of the same camera in two segments (no replays)",
            "different": "two same-class vehicles on screen together, boxes not overlapping",
        },
        "vehicle_tracks": len(candidates),
        "with_embedding": sum(c.emb is not None for c in candidates),
        "labelled_pairs": [
            {
                "name": name,
                "a": a,
                "b": b,
                "same_vehicle": same_vehicle,
                "score": round(reid.score(by_key[a], by_key[b]), 4)
                if by_key[a].emb and by_key[b].emb
                else None,
                "merged_at_chosen_tau": assigned[a].entity_id == assigned[b].entity_id,
            }
            for name, a, b, same_vehicle in pairs
        ],
        "known_same_pairs": len(same),
        "known_different_pairs": len(different),
        "score_quantiles_min_p5_p50_p95_p99_max": {
            "same": quantiles(same),
            "different": quantiles(different),
        },
        "pair_rates": reid.rates(same, different, TAUS),
        "gallery": reid.sweep(candidates, [(a, b, s) for _, a, b, s in pairs], TAUS),
    }


def plain_caption(frame: day_builder.Frame) -> str:
    """Written from the detections when no model could describe the picture."""
    seen = Counter(f"{b.colour or ''} {b.cls}".strip() for b in frame.boxes)
    parts = [f"{n} {name}" for name, n in sorted(seen.items())]
    where = frame.camera_zone.replace("_", " ")
    return f"{', '.join(parts) or 'Nothing detected'} at {where}, {frame.ts:%H:%M}."


def context(frame: day_builder.Frame) -> str:
    seen = Counter(b.cls for b in frame.boxes)
    found = ", ".join(f"{n} {cls}" for cls, n in sorted(seen.items())) or "nothing"
    where = frame.camera_zone.replace("_", " ")
    return f"camera zone: {where}; time {frame.ts:%H:%M}; detector found: {found}"


def pictures_and_captions(footages, result, reader, out: Path):
    """Thumbnails for every indexed frame, captions for the chosen ones."""
    thumbs, refs, captions, requests = {}, {}, {}, {}
    arrivals = {e.frame_id for e in result.engine.events if e.type == "ENTERED"}
    required = {f for a in result.engine.alerts for f in a.evidence_frames}
    shutil.rmtree(out, ignore_errors=True)
    for f in footages:
        own = [result.frames[i] for i in result.indexed if result.frames[i].segment == f.segment.id]
        scene = {
            frame.frame_id for frame in own if any(0 <= frame.t - t < 1 for t in f.raw["changes"])
        }
        chosen = day_builder.choose_captions(
            [(x.frame_id, x.t) for x in own], arrivals | scene, required
        )
        refs |= day_builder.link_captions([x.frame_id for x in own], set(chosen))
        images = f.images({x.t for x in own})
        folder = out / f.segment.id
        folder.mkdir(parents=True)
        for frame in own:
            image = images[frame.t]
            (folder / f"{frame.frame_id}.jpg").write_bytes(video.thumbnail(image))
            thumbs[frame.frame_id] = f"{out.name}/{f.segment.id}/{frame.frame_id}.jpg"
            if frame.frame_id in chosen:
                shot = video.jpeg(video.resized(image, CAPTION_WIDTH))
                requests[frame.frame_id] = (context(frame), shot)
    answers = reader.captions(list(requests.values()))
    plain = 0
    for frame_id, answer in zip(requests, answers, strict=True):
        plain += answer is None
        captions[frame_id] = answer or plain_caption(result.frames[frame_id])
    return thumbs, captions, refs, plain


def render_clips(day, footages, result, out: Path) -> dict[str, str]:
    shutil.rmtree(out, ignore_errors=True)
    clips = {}
    labels = {s.id: s for s in day.segments}
    for f in footages:
        s = labels[f.segment.id]
        boxes = [
            (frame.t, [(f"{b.entity_id} {b.colour or ''} {b.cls}", b.bbox) for b in frame.boxes])
            for frame in result.frames.values()
            if frame.segment == s.id
        ]
        replay = f"REPLAY of {s.replay_of}: simulated return visit | " if s.replay_of else ""

        def banner(t, s=s, replay=replay):
            ts = timeline.property_ts(day.date, s, t)
            return f"{replay}{s.id} {s.camera_zone} | simulated time {ts:%H:%M:%S}"

        video.annotate(
            clip_path(s),
            out / f"{s.id}.mp4",
            s.clip_start_s,
            s.clip_end_s,
            f.zones.zones,
            boxes,
            banner,
        )
        clips[s.id] = f"clips_annotated/{s.id}.mp4"  # data/clips_annotated links to `out`
    return clips


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tau", type=float, default=TAU)
    parser.add_argument("--no-llm", action="store_true", help="cached answers only")
    parser.add_argument("--no-clips", action="store_true", help="skip the annotated clips")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    clock = time.monotonic()
    times = {}

    def lap(name: str) -> None:
        nonlocal clock
        times[name] = round(time.monotonic() - clock, 1)
        log.info("%s: %.1f s", name, times[name])
        clock = time.monotonic()

    day = load_manifest(DATA / "day_manifest.yaml")
    ordered = sorted(day.segments, key=lambda s: s.property_start)
    footages = [Footage(s) for s in ordered]
    for f in footages:
        log.info("  %s: %d frames, %d tracks", f.segment.id, len(f.samples), len(f.tracks))
    lap("detect_and_track")

    key = None if args.no_llm else os.getenv("GEMINI_API_KEY")
    reader = vlm.Reader(vlm.gemini_models(key), CACHE / "vlm.json", min_interval=REQUEST_GAP_S)
    crops = {f.segment.id: crops_of(f) for f in footages}
    attributes = read_attributes(day, footages, crops, reader)
    attribute_requests = reader.requests
    lap("attributes")

    candidates = candidates_of(day, footages, crops, attributes)
    lap("embeddings")
    sweep = run_sweep(day, footages, candidates, args.tau)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "reid_sweep.json").write_text(json.dumps(sweep, indent=1) + "\n")
    gallery, assigned = reid.assign_all(candidates, args.tau)
    lap("re_id_and_sweep")

    data = []
    entity_attributes, embeddings = {}, {}
    for f in footages:
        vehicles, colours = {}, {}
        for track in f.tracks:
            key_ = f"{f.segment.id}:{track.track_id}"
            found = attributes.get((f.segment.id, track.track_id), {})
            if who := assigned.get(key_):
                vehicles[track.track_id] = day_builder.Seen(
                    who.entity_id, found.get("colour"), who.continuing
                )
                known = entity_attributes.setdefault(who.entity_id, {})
                for name in ("colour", "vtype", "description"):
                    if found.get(name):
                        known.setdefault(name, found[name])
                if (emb := gallery.embedding(who.entity_id)) is not None:
                    embeddings[who.entity_id] = emb
            elif found.get("colour"):
                colours[track.track_id] = found["colour"]
        data.append(
            day_builder.SegmentData(
                f.segment, f.size, f.samples, f.tracks, f.zones, vehicles, colours
            )
        )
    result = day_builder.simulate(day, data)
    lap("events_and_rules")

    thumbs, captions, refs, plain = pictures_and_captions(footages, result, reader, DATA / "thumbs")
    lap("thumbnails_and_captions")
    clips_dir = ROOT / "app" / "static" / "clips"  # served to the live monitor
    if args.no_clips:
        clips = {s.id: f"clips_annotated/{s.id}.mp4" for s in day.segments}
    else:
        clips = render_clips(day, footages, result, clips_dir)
    lap("annotated_clips")

    day_builder.write_db(
        DATA / "property.db",
        day,
        result,
        captions,
        refs,
        thumbs,
        clips,
        entity_attributes,
        embeddings,
    )
    lap("database")

    returning = {e: x.visits for e, x in result.engine.entities.items() if x.visits > 1}
    stats = {
        "device": footages[0].raw["device"],
        "footage_s": round(sum(s.clip_end_s - s.clip_start_s for s in day.segments), 1),
        "detector_seconds_when_first_run": round(sum(f.raw["seconds"] for f in footages), 1),
        "frames_tracked": len(result.frames),
        "frames_indexed": len(result.indexed),
        "tracks": sum(len(f.tracks) for f in footages),
        "entities": dict(Counter(x.cls for x in result.engine.entities.values())),
        "returning_vehicles": returning,
        "events": len(result.engine.events),
        "alerts": len(result.engine.alerts),
        "captions": len(captions),
        "captions_without_a_model": plain,
        "attributes_read": len(attributes),
        "gemini_requests_this_run": reader.requests,
        "gemini_attribute_requests_this_run": attribute_requests,
        "answers_by_model_this_run": dict(reader.by_model),
        "last_model_error": reader.last_error,
        "step_seconds": times,
    }
    (RESULTS / "perception_stats.json").write_text(json.dumps(stats, indent=1) + "\n")
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
