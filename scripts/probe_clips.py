"""Duration, fps, size and global-motion score of clips (plan §2.1, §5.5).

uv run python scripts/probe_clips.py data/clips_raw/pixabay-28092.mp4 [...]
"""

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

# Largest camera drift allowed from a segment's first frame, as a fraction of frame width.
# Zone polygons are drawn on that frame, so beyond this they no longer sit on the ground.
MOTION_THRESHOLD = 0.01
SAMPLE_EVERY_S = 0.5
MIN_INLIERS = 20
WORK_WIDTH = 960


@dataclass(frozen=True)
class ClipInfo:
    width: int
    height: int
    fps: float
    duration_s: float
    motion: float  # inf when the camera motion could not be measured


def _drift(reference, current, detector, matcher) -> float:
    """How far the background moved between two grey frames, as a fraction of width.

    RANSAC keeps the matches that agree on one camera motion, so moving objects drop out.
    """
    kp_a, des_a = reference
    kp_b, des_b = detector.detectAndCompute(current, None)
    if des_a is None or des_b is None:
        return math.inf
    matches = matcher.match(des_a, des_b)
    if len(matches) < MIN_INLIERS:
        return math.inf
    src = np.float32([kp_a[m.queryIdx].pt for m in matches])
    dst = np.float32([kp_b[m.trainIdx].pt for m in matches])
    transform, inliers = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2.0)
    if transform is None or inliers.sum() < MIN_INLIERS:
        return math.inf
    h, w = current.shape
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    moved = corners @ transform[:, :2].T + transform[:, 2]
    return float(np.linalg.norm(moved - corners, axis=1).max() / w)


def probe(path: Path, start_s: float = 0.0, end_s: float | None = None) -> ClipInfo:
    video = cv2.VideoCapture(str(path))
    fps, frames = video.get(cv2.CAP_PROP_FPS), video.get(cv2.CAP_PROP_FRAME_COUNT)
    if not video.isOpened() or fps <= 0 or frames <= 0:
        raise ValueError(f"cannot read video: {path}")
    width = int(video.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = frames / fps
    cv2.setRNGSeed(0)
    detector = cv2.ORB_create(nfeatures=2000)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    first = round(start_s * fps)
    last = round(min(duration, duration if end_s is None else end_s) * fps)
    step = max(1, round(SAMPLE_EVERY_S * fps))
    video.set(cv2.CAP_PROP_POS_FRAMES, first)
    reference, worst = None, 0.0
    for index in range(first, last):
        if not video.grab():
            break
        if (index - first) % step and index != last - 1:
            continue
        grey = cv2.cvtColor(video.retrieve()[1], cv2.COLOR_BGR2GRAY)
        if width > WORK_WIDTH:
            grey = cv2.resize(grey, (WORK_WIDTH, round(height * WORK_WIDTH / width)))
        if reference is None:
            reference = detector.detectAndCompute(grey, None)
        worst = max(worst, _drift(reference, grey, detector, matcher))
    video.release()
    return ClipInfo(width, height, fps, duration, worst if reference else math.inf)


def main() -> int:
    for path in map(Path, sys.argv[1:]):
        info = probe(path)
        verdict = "static" if info.motion <= MOTION_THRESHOLD else "MOVING"
        print(
            f"{path.name}: {info.width}x{info.height} {info.fps:.2f} fps "
            f"{info.duration_s:.1f} s  motion {info.motion:.4f} {verdict}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
