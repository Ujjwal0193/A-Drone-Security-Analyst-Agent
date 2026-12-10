import json

from core import zones as z

SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10)]


def test_bottom_centre_is_the_ground_contact_point():
    assert z.bottom_centre((2, 3, 6, 9)) == (4, 9)


def test_zone_at_inside_edge_and_outside():
    polygons = {"driveway": SQUARE}
    assert z.zone_at((5, 5), polygons) == "driveway"
    assert z.zone_at((10, 5), polygons) == "driveway"  # an edge counts as inside
    assert z.zone_at((11, 5), polygons) is None


def test_restricted_area_wins_when_polygons_overlap():
    polygons = {"driveway": SQUARE, "restricted_area": [(5, 5), (15, 5), (15, 15), (5, 15)]}
    assert z.zone_at((7, 7), polygons) == "restricted_area"
    assert z.zone_at((2, 2), polygons) == "driveway"


def test_object_zone_beats_camera_zone():
    assert z.resolve_zone("garage", "main_gate") == "garage"
    assert z.resolve_zone(None, "main_gate") == "main_gate"
    assert z.resolve_zone(None, None) is None


def test_load_zone_file(tmp_path):
    path = tmp_path / "clip.json"
    line = {"a": [0, 5], "b": [10, 5], "inside": [5, 9]}
    path.write_text(json.dumps({"zones": {"garage": SQUARE}, "perimeter_line": line}))
    clip = z.load_clip_zones(path)
    assert z.zone_at((1, 1), clip.zones) == "garage"
    assert clip.perimeter == z.Line((0, 5), (10, 5), (5, 9))


def test_inward_crossing_is_direction_aware():
    line = z.Line(a=(0, 5), b=(10, 5), inside=(5, 9))
    assert z.crossed_inward(line, (5, 3), (5, 7))
    assert not z.crossed_inward(line, (5, 7), (5, 3))  # leaving
    assert not z.crossed_inward(line, (5, 2), (5, 4))  # never crossed
    assert not z.crossed_inward(line, (20, 3), (20, 7))  # passes beyond the end of the fence


def test_geofence_polygon():
    boundary = [[20.2590, 84.9000], [20.2590, 84.9024], [20.2612, 84.9024], [20.2612, 84.9000]]
    assert z.inside_boundary((20.2600, 84.9010), boundary)
    assert not z.inside_boundary((20.2625, 84.9010), boundary)


def test_distance_in_metres():
    assert z.distance_m((20.0, 84.0), (20.0, 84.0)) == 0
    assert 110 < z.distance_m((20.0, 84.0), (20.001, 84.0)) < 112
