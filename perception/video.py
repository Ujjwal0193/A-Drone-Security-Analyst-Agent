"""Reading frames by their container timestamps, thumbnails and annotated H.264 clips."""

import json
import logging
from bisect import bisect_right
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

THUMB_WIDTH = 320
CLIP_WIDTH = 960
CROP_PAD = 0.08
SCENE_CHANGE = 0.35  # Bhattacharyya distance between grey histograms


def timestamps(path: Path, end_s: float) -> list[float]:
    """Presentation time of every frame up to end_s (frame rates can vary)."""
    video = cv2.VideoCapture(str(path))
    if not video.isOpened():
        raise ValueError(f"cannot read video: {path}")
    pts = []
    while video.grab():
        t = video.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t >= end_s:
            break
        pts.append(round(t, 4))
    video.release()
    return pts


def read(path: Path, positions: list[int]):
    """Yield (position, image) for the given frame positions; broken frames are skipped."""
    wanted = set(positions)
    video = cv2.VideoCapture(str(path))
    for position in range(max(wanted, default=-1) + 1):
        if not video.grab():
            break
        if position not in wanted:
            continue
        ok, image = video.retrieve()
        if ok and image is not None:
            yield position, image
        else:
            log.warning("%s: unreadable frame %d", path.name, position)
    video.release()


def histogram(image) -> np.ndarray:
    grey = cv2.cvtColor(cv2.resize(image, (320, 180)), cv2.COLOR_BGR2GRAY)
    return cv2.normalize(cv2.calcHist([grey], [0], None, [32], [0, 256]), None).astype("float32")


def changed(before: np.ndarray, after: np.ndarray) -> bool:
    return cv2.compareHist(before, after, cv2.HISTCMP_BHATTACHARYYA) > SCENE_CHANGE


def crop(image, bbox, pad: float = CROP_PAD):
    x1, y1, x2, y2 = bbox
    dx, dy = (x2 - x1) * pad, (y2 - y1) * pad
    h, w = image.shape[:2]
    return image[
        max(0, int(y1 - dy)) : min(h, int(y2 + dy) + 1),
        max(0, int(x1 - dx)) : min(w, int(x2 + dx) + 1),
    ].copy()


def sharpness(image) -> float:
    if image.size == 0:
        return 0.0
    grey = cv2.cvtColor(cv2.resize(image, (128, 128)), cv2.COLOR_BGR2GRAY)
    return round(float(cv2.Laplacian(grey, cv2.CV_64F).var()), 1)


def resized(image, width: int):
    h, w = image.shape[:2]
    if w <= width:
        return image
    return cv2.resize(image, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)


def jpeg(image, quality: int = 85) -> bytes:
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("could not encode a JPEG")
    return data.tobytes()


def thumbnail(image) -> bytes:
    return jpeg(resized(image, THUMB_WIDTH), 80)


def _banner(image, text: str) -> None:
    cv2.rectangle(image, (0, 0), (image.shape[1], 30), (0, 0, 0), -1)
    cv2.putText(
        image, text, (8, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA
    )


def annotate(
    source: Path,
    target: Path,
    start_s: float,
    end_s: float,
    zones: dict[str, list],
    boxes: list[tuple[float, list[tuple[str, tuple]]]],  # (clip time, [(label, box)])
    banner,  # clip time -> text
) -> None:
    """Write the segment with zones, boxes and entity ids burned in, as H.264."""
    import imageio_ffmpeg

    pts = timestamps(source, end_s)
    positions = [i for i, t in enumerate(pts) if t >= start_s - 1e-6]
    video = cv2.VideoCapture(str(source))
    fps = video.get(cv2.CAP_PROP_FPS) or 25.0
    video.release()
    times = [t for t, _ in boxes]
    writer = None
    target.parent.mkdir(parents=True, exist_ok=True)
    for position, image in read(source, positions):
        scale = min(1.0, CLIP_WIDTH / image.shape[1])
        width = int(image.shape[1] * scale) // 2 * 2
        height = int(image.shape[0] * scale) // 2 * 2
        frame = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
        for name, ring in zones.items():
            points = (np.array(ring) * scale).astype(int)
            cv2.polylines(frame, [points], True, (255, 160, 0), 1, cv2.LINE_AA)
            cv2.putText(
                frame,
                name,
                tuple(points[0] + (4, 14)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (255, 160, 0),
                1,
                cv2.LINE_AA,
            )
        i = bisect_right(times, pts[position] + 1e-6) - 1
        for label, bbox in boxes[i][1] if i >= 0 else []:
            x1, y1, x2, y2 = (int(v * scale) for v in bbox)
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 220, 0), 1)
            cv2.putText(
                frame,
                label,
                (x1, max(40, y1 - 4)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (0, 220, 0),
                1,
                cv2.LINE_AA,
            )
        _banner(frame, banner(pts[position]))
        if writer is None:
            writer = imageio_ffmpeg.write_frames(
                str(target),
                (width, height),
                pix_fmt_in="bgr24",
                fps=fps,
                codec="libx264",
                macro_block_size=2,
                quality=None,
                output_params=["-crf", "30", "-preset", "veryfast", "-movflags", "+faststart"],
            )
            writer.send(None)
        writer.send(np.ascontiguousarray(frame))
    if writer is None:
        raise ValueError(f"no frames to write for {target.name}")
    writer.close()


def codec(path: Path) -> str:
    video = cv2.VideoCapture(str(path))
    code = int(video.get(cv2.CAP_PROP_FOURCC))
    video.release()
    return "".join(chr((code >> 8 * i) & 0xFF) for i in range(4)).lower()


def load_json(path: Path):
    return json.loads(path.read_text()) if path.exists() else None
