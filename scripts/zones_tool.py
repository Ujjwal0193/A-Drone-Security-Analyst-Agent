"""Draw zones without a GUI (plan §5.5).

uv run python scripts/zones_tool.py grid data/clips_raw/<clip>.mp4 <seconds> <out.png>
uv run python scripts/zones_tool.py overlay      # all data/zones/*.json -> data/overlays/
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OVERLAY_WIDTH = 1280  # large enough to read in the report, small enough for git
COLOURS = {  # BGR
    "main_gate": (0, 200, 255),
    "driveway": (255, 160, 0),
    "parking": (0, 220, 0),
    "building_entrance": (255, 0, 200),
    "garage": (255, 255, 0),
    "restricted_area": (0, 0, 255),
    "perimeter_fence": (0, 0, 255),
}


def read_frame(clip: Path, t_s: float) -> np.ndarray:
    video = cv2.VideoCapture(str(clip))
    video.set(cv2.CAP_PROP_POS_FRAMES, round(t_s * video.get(cv2.CAP_PROP_FPS)))
    ok, frame = video.read()
    video.release()
    if not ok:
        raise ValueError(f"no frame at {t_s} s in {clip}")
    return frame


def grid(frame: np.ndarray, step: int = 100) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    for x in range(step, w, step):
        cv2.line(out, (x, 0), (x, h), (0, 255, 255), 1)
        cv2.putText(out, str(x), (x + 3, 18), 0, 0.5, (0, 255, 255), 1)
    for y in range(step, h, step):
        cv2.line(out, (0, y), (w, y), (0, 255, 255), 1)
        cv2.putText(out, str(y), (3, y - 4), 0, 0.5, (0, 255, 255), 1)
    return out


def overlay(clip: Path, zone_file: Path, out: Path) -> None:
    data = json.loads(Path(zone_file).read_text())
    frame = read_frame(clip, data.get("ref_s", 0))
    scale = frame.shape[1] / OVERLAY_WIDTH  # keeps lines and labels the same size on any clip
    thick = max(1, round(3 * scale))
    tint = frame.copy()
    rings = {name: np.int32(points) for name, points in data["zones"].items()}
    for name, ring in rings.items():
        cv2.fillPoly(tint, [ring], COLOURS.get(name, (255, 255, 255)))
    image = cv2.addWeighted(tint, 0.3, frame, 0.7, 0)
    for name, ring in rings.items():
        colour = COLOURS.get(name, (255, 255, 255))
        cv2.polylines(image, [ring], True, colour, thick)
        size = max(0.6, 0.9 * scale)
        (tw, th), _ = cv2.getTextSize(name, 0, size, thick)
        cx, cy = ring.mean(axis=0).astype(int)
        corner = (int(cx - tw // 2), int(cy + th // 2))
        cv2.rectangle(
            image,
            (corner[0] - 6, corner[1] - th - 8),
            (corner[0] + tw + 6, corner[1] + 8),
            (0, 0, 0),
            -1,
        )
        cv2.putText(image, name, corner, 0, size, colour, thick, cv2.LINE_AA)
    if image.shape[1] > OVERLAY_WIDTH:
        height = round(image.shape[0] / scale)
        image = cv2.resize(image, (OVERLAY_WIDTH, height), interpolation=cv2.INTER_AREA)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), image)


def main(argv: list[str]) -> int:
    if argv[:1] == ["grid"] and len(argv) == 4:
        frame = read_frame(Path(argv[1]), float(argv[2]))
        cv2.imwrite(argv[3], grid(frame, step=100 if frame.shape[1] <= 1920 else 200))
    elif argv == ["overlay"]:
        for zone_file in sorted((DATA / "zones").glob("*.json")):
            out = DATA / "overlays" / f"{zone_file.stem}.png"
            overlay(DATA / "clips_raw" / f"{zone_file.stem}.mp4", zone_file, out)
            print(out.relative_to(ROOT))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
