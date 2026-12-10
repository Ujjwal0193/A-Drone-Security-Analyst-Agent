import cv2
import numpy as np
import pytest

from scripts.probe_clips import MOTION_THRESHOLD, probe


def write_clip(path, pan_px=0, moving_box=False, seconds=4, fps=10):
    """A textured scene; `pan_px` shifts the camera each frame, `moving_box` moves an object."""
    rng = np.random.default_rng(0)
    scene = cv2.resize(rng.integers(0, 255, (90, 200), np.uint8), (800, 360), interpolation=0)
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (480, 360))
    for i in range(seconds * fps):
        frame = scene[:, i * pan_px : i * pan_px + 480].copy()
        if moving_box:
            cv2.rectangle(frame, (i * 8, 100), (i * 8 + 90, 220), 0, -1)
        out.write(cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR))
    out.release()
    return path


def test_probe_reports_size_rate_and_duration(tmp_path):
    info = probe(write_clip(tmp_path / "a.mp4"))
    assert (info.width, info.height) == (480, 360)
    assert info.fps == pytest.approx(10)
    assert info.duration_s == pytest.approx(4)


def test_static_camera_with_a_moving_object_passes(tmp_path):
    assert probe(write_clip(tmp_path / "a.mp4", moving_box=True)).motion < MOTION_THRESHOLD


def test_panning_camera_fails(tmp_path):
    assert probe(write_clip(tmp_path / "a.mp4", pan_px=3)).motion > MOTION_THRESHOLD


def test_motion_is_measured_only_inside_the_segment(tmp_path):
    path = write_clip(tmp_path / "a.mp4", pan_px=3)
    assert probe(path, start_s=1.0, end_s=1.1).motion < MOTION_THRESHOLD


def test_featureless_video_is_not_called_static(tmp_path):
    path = tmp_path / "blank.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (480, 360))
    for _ in range(30):
        out.write(np.zeros((360, 480, 3), np.uint8))
    out.release()
    assert probe(path).motion > MOTION_THRESHOLD


def test_unreadable_file_raises(tmp_path):
    with pytest.raises(ValueError):
        probe(tmp_path / "missing.mp4")
