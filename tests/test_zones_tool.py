import json

import cv2
import numpy as np

from scripts.zones_tool import grid, overlay, read_frame


def clip(path):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (640, 360))
    for i in range(30):
        out.write(np.full((360, 640, 3), 0 if i < 15 else 200, np.uint8))
    out.release()
    return path


def test_read_frame_takes_the_requested_time(tmp_path):
    path = clip(tmp_path / "a.mp4")
    assert read_frame(path, 0).mean() < 50
    assert read_frame(path, 2.0).mean() > 150


def test_grid_keeps_the_frame_size_and_draws_lines():
    frame = np.zeros((360, 640, 3), np.uint8)
    drawn = grid(frame, step=100)
    assert drawn.shape == frame.shape
    assert drawn[50, 100].any() and drawn[100, 50].any()
    assert not frame.any(), "the input frame must not be changed"


def test_overlay_tints_the_zones_on_the_reference_frame(tmp_path):
    zone_file = tmp_path / "a.json"
    zone_file.write_text(
        json.dumps(
            {
                "width": 640,
                "height": 360,
                "ref_s": 0,
                "zones": {"main_gate": [[100, 100], [300, 100], [300, 300], [100, 300]]},
            }
        )
    )
    out = tmp_path / "a.png"
    overlay(clip(tmp_path / "a.mp4"), zone_file, out)
    image = cv2.imread(str(out))
    assert image.shape == (360, 640, 3)
    assert image[250, 250].any(), "inside the zone is tinted"
    assert not image[340, 620].any(), "outside the zone is untouched"
