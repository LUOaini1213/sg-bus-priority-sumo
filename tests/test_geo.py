"""Geometry helpers and the projection of lane markings onto a road edge."""
import pytest

from sgbp import corridor_net, geo, paths

NORTHBOUND = [(0.0, 0.0), (0.0, 100.0), (0.0, 300.0)]  # an edge running due north, 300 m


def test_bearing_and_angle_diff():
    assert geo.bearing((0, 0), (0, 10)) == pytest.approx(0.0)
    assert geo.bearing((0, 0), (10, 0)) == pytest.approx(90.0)
    assert geo.bearing((0, 0), (-10, -10)) == pytest.approx(225.0)
    assert geo.angle_diff(350.0, 10.0) == pytest.approx(20.0)
    assert geo.angle_diff(90.0, 270.0) == pytest.approx(180.0)


def test_compass():
    got = [geo.compass(b) for b in (0, 22, 23, 135, 180, 225, 270, 315, 359)]
    assert got == ["N", "N", "NE", "SE", "S", "SW", "W", "NW", "N"]


def test_project_offset_distance_and_side():
    off, dist, brg, side = geo.project((-3.0, 150.0), NORTHBOUND)  # 3 m west of a northbound edge = left of travel
    assert (off, dist, brg, side) == (pytest.approx(150.0), pytest.approx(3.0), pytest.approx(0.0), 1)
    off, dist, brg, side = geo.project((4.0, 20.0), NORTHBOUND)
    assert (off, dist, side) == (pytest.approx(20.0), pytest.approx(4.0), -1)
    off, dist, _, _ = geo.project((0.0, 350.0), NORTHBOUND)  # beyond the end: clamped to the last point
    assert (off, dist) == (pytest.approx(300.0), pytest.approx(50.0))


def test_polyline_length_and_interval_overlap():
    assert geo.polyline_length(NORTHBOUND) == pytest.approx(300.0)
    assert geo.interval_overlap([(0, 10), (5, 20), (40, 50)], 0, 100) == pytest.approx(30.0)
    assert geo.interval_overlap([(0, 10), (5, 20), (40, 50)], 8, 45) == pytest.approx(17.0)
    assert geo.interval_overlap([], 0, 100) == 0.0


def test_marking_intervals_keep_kerb_side_parallel_lines_only():
    markings = [
        ("L", [(-3.0, 20.0), (-3.0, 80.0)]),      # kerb side, parallel: kept
        ("L", [(-3.0, 200.0), (-3.0, 120.0)]),    # drawn the other way round: still kept
        ("L", [(3.0, 20.0), (3.0, 80.0)]),        # median side: dropped
        ("L", [(-30.0, 20.0), (-30.0, 80.0)]),    # too far away: dropped
        ("L", [(-8.0, 250.0), (-2.0, 250.0)]),    # across the road: dropped
        ("A1", [(-3.0, 80.0), (-3.0, 120.0)]),    # another code: not asked for
    ]
    iv = corridor_net.marking_intervals(NORTHBOUND, markings, {"L"}, lateral_m=12.0, angle_deg=30.0)
    assert sorted(iv) == [(pytest.approx(20.0), pytest.approx(80.0)), (pytest.approx(120.0), pytest.approx(200.0))]
    assert corridor_net.marking_intervals(NORTHBOUND, markings, {"A1"}, 12.0, 30.0) == [
        (pytest.approx(80.0), pytest.approx(120.0))]


def test_stable_bytes_ignores_the_dated_header_of_a_network(tmp_path):
    a, b, c = tmp_path / "a" / "x.net.xml", tmp_path / "b" / "x.net.xml", tmp_path / "x.txt"
    for p, stamp in ((a, "2026-01-01"), (b, "2026-12-31")):
        p.parent.mkdir()
        p.write_text(f"<?xml version='1.0'?>\n<!-- generated on {stamp} -->\n<net><edge id='e'/></net>\n")
    assert paths.stable_bytes(a) == paths.stable_bytes(b)
    assert b"generated" not in paths.stable_bytes(a) and b"<edge id='e'/>" in paths.stable_bytes(a)
    c.write_text("<!-- kept --> body")
    assert paths.stable_bytes(c) == b"<!-- kept --> body"
    assert paths.stable_bytes(tmp_path / "missing.net.xml") == b"missing"
