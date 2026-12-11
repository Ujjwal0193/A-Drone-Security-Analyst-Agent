import json

import pytest
import yaml

from core import manifest as m

SEGMENT = {
    "id": "s1",
    "clip": "clips_raw/a.mp4",
    "clip_start_s": 0,
    "clip_end_s": 20,
    "property_start": "08:12:00",
    "camera_zone": "main_gate",
}
SQUARE = [[0, 0], [100, 0], [100, 100], [0, 100]]


def project(tmp_path, segments=(SEGMENT,), zones=None, sources="https://x.example/a a.mp4"):
    (tmp_path / "clips_raw").mkdir()
    (tmp_path / "clips_raw" / "a.mp4").write_bytes(b"x")
    (tmp_path / "zones").mkdir()
    zone_file = {"width": 640, "height": 360, "zones": zones or {"main_gate": SQUARE}}
    (tmp_path / "zones" / "a.json").write_text(json.dumps(zone_file))
    (tmp_path / "overlays").mkdir()
    (tmp_path / "overlays" / "a.png").write_bytes(b"x")
    (tmp_path / "SOURCES.md").write_text(f"| {sources} |\n")
    day = {"property_tz": "Asia/Kolkata", "date": "2026-12-10", "segments": list(segments)}
    (tmp_path / "day_manifest.yaml").write_text(yaml.safe_dump(day))
    return tmp_path


def problems(data, duration=20.0, size=(640, 360)):
    return m.problems(data, {"clips_raw/a.mp4": (duration, *size)})


def test_a_complete_project_has_no_problems(tmp_path):
    assert problems(project(tmp_path)) == []


def test_manifest_loads_typed_segments(tmp_path):
    day = m.load_manifest(project(tmp_path) / "day_manifest.yaml")
    assert day.segments[0].property_start.hour == 8


def test_unknown_manifest_field_is_rejected(tmp_path):
    data = project(tmp_path, segments=[{**SEGMENT, "camra_zone": "x"}])
    with pytest.raises(ValueError):
        m.load_manifest(data / "day_manifest.yaml")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"clip_end_s": 25}, "outside the clip"),
        ({"clip_start_s": 20}, "empty range"),
        ({"camera_zone": "swimming_pool"}, "unknown zone"),
        ({"clip": "clips_raw/gone.mp4"}, "missing clip"),
    ],
)
def test_bad_segments_are_reported(tmp_path, change, expected):
    data = project(tmp_path, segments=[{**SEGMENT, **change}])
    assert any(expected in p for p in problems(data))


def test_duplicate_ids_and_overlapping_property_times(tmp_path):
    data = project(tmp_path, segments=[SEGMENT, {**SEGMENT, "property_start": "08:12:10"}])
    found = " | ".join(problems(data))
    assert "duplicate id" in found and "overlaps" in found


@pytest.mark.parametrize(
    ("zones", "expected"),
    [
        ({"main_gate": [[0, 0], [100, 100], [100, 0], [0, 100]]}, "not a valid polygon"),
        ({"main_gate": [[0, 0], [10, 0]]}, "not a valid polygon"),
        ({"main_gate": [[0, 0], [700, 0], [700, 100]]}, "outside the frame"),
        ({"moon": SQUARE}, "unknown zone"),
    ],
)
def test_bad_zones_are_reported(tmp_path, zones, expected):
    assert any(expected in p for p in problems(project(tmp_path, zones=zones)))


def test_zone_file_must_match_the_clip_size(tmp_path):
    assert any("size" in p for p in problems(project(tmp_path), size=(1280, 720)))


def test_missing_overlay_and_source_url(tmp_path):
    data = project(tmp_path, sources="a.mp4 no link")
    (data / "overlays" / "a.png").unlink()
    found = " | ".join(problems(data))
    assert "overlay" in found and "source URL" in found


def test_perimeter_line_must_be_inside_the_frame(tmp_path):
    data = project(tmp_path)
    path = data / "zones" / "a.json"
    zone_file = json.loads(path.read_text())
    zone_file["perimeter_line"] = {"a": [0, 5], "b": [900, 5], "inside": [5, 9]}
    path.write_text(json.dumps(zone_file))
    assert any("outside the frame" in p for p in problems(data))


def test_zones_must_be_drawn_on_the_segments_first_frame(tmp_path):
    data = project(tmp_path, segments=[{**SEGMENT, "clip_start_s": 5}])
    assert any("ref_s" in p for p in problems(data))


@pytest.mark.parametrize(
    ("sources", "ok"),
    [
        ("https://x.example/a a.mp4", True),
        ("a.mp4 | private: CCTV of the owner's neighbour, given to the owner", True),
        ("a.mp4 | private: ", False),  # a private source must say who gave it
        ("a.mp4 | from somewhere", False),
        ("https://x.example/b b.mp4", False),
    ],
)
def test_every_clip_names_its_source(tmp_path, sources, ok):
    found = problems(project(tmp_path, sources=sources))
    assert (not any("no source" in p for p in found)) == ok
