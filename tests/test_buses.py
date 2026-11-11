"""Bus services: per-service frequencies recovered from link sums, stop runs inside the area, stop headings."""
import json

import numpy as np
import pandas as pd
import pytest

from sgbp import buses
from sgbp.paths import OUT


def routes_df(rows):
    return pd.DataFrame(rows, columns=["ServiceNo", "Direction", "StopSequence", "BusStopCode", "Distance"])


def test_frequencies_recovered_from_link_sums():
    # service 1 (dir 1): A-B-C at 6 bph; service 2 (dir 1): B-C-D at 4 bph; service 2 (dir 2): D-C at 3 bph
    routes = routes_df([("1", 1, 1, "A", 0), ("1", 1, 2, "B", .5), ("1", 1, 3, "C", 1.0),
                        ("2", 1, 1, "B", 0), ("2", 1, 2, "C", .5), ("2", 1, 3, "D", 1.0),
                        ("2", 2, 1, "D", 0), ("2", 2, 2, "C", .5)])
    links = pd.DataFrame({"from_stop": ["A", "B", "C", "D"], "to_stop": ["B", "C", "D", "C"],
                          "service_list": ["1", "1 2", "2", "2"], "AM_Peak_bph": [6.0, 10.0, 4.0, 3.0]})
    freq, fitted = buses.service_frequencies(links, routes)
    f = {(r.ServiceNo, r.Direction): r.am_peak_bph for r in freq.itertuples()}
    assert f[("1", 1)] == pytest.approx(6.0, abs=1e-6)
    assert f[("2", 1)] == pytest.approx(4.0, abs=1e-6)
    assert f[("2", 2)] == pytest.approx(3.0, abs=1e-6)
    assert np.allclose(fitted.model_bph, fitted.AM_Peak_bph, atol=1e-6)


def test_ambiguous_links_are_left_out_of_the_fit():
    # service 1 runs A->B in both directions: the direction cannot be told from the link alone
    routes = routes_df([("1", 1, 1, "A", 0), ("1", 1, 2, "B", .5), ("1", 2, 1, "A", 0), ("1", 2, 2, "B", .5)])
    links = pd.DataFrame({"from_stop": ["A"], "to_stop": ["B"], "service_list": ["1"], "AM_Peak_bph": [5.0]})
    A, keys, keep = buses.design_matrix(links, routes)
    assert keep == [] and A.shape[0] == 0


def test_area_runs_take_longest_inside_stretch():
    stops = pd.DataFrame({"lat": [1.0, 1.0, 5.0, 1.0, 1.0, 1.0], "lon": [1.0] * 6},
                         index=["S1", "S2", "OUT", "S3", "S4", "S5"])
    routes = routes_df([("9", 1, k + 1, s, k) for k, s in enumerate(["S1", "S2", "OUT", "S3", "S4", "S5"])])
    runs = buses.area_runs(routes, stops, (0.0, 0.0, 2.0, 2.0))
    assert runs == [{"ServiceNo": "9", "Direction": 1, "stops": ["S3", "S4", "S5"]}]


def test_stop_heading_is_circular_mean_over_runs():
    stops = pd.DataFrame({"lat": [1.3000, 1.2990, 1.2980, 1.2990], "lon": [103.86, 103.86, 103.86, 103.861]},
                         index=["N", "M", "S", "E"])
    runs = [{"stops": ["N", "M", "S"]}, {"stops": ["N", "M", "S"]}, {"stops": ["N", "M", "E"]}]
    h = buses.stop_headings(runs, stops)
    # two runs head due south (180), one south-east (about 135): the circular mean is about 165
    assert h["M"] == pytest.approx(165.4, abs=1.0)
    assert h["N"] == pytest.approx(180.0, abs=1.0)


def test_committed_bus_model_carries_the_monitor_bus_volumes():
    s = json.load(open(OUT / "buses" / "bus_summary.json", encoding="utf-8"))
    for link in s["corridor_bph"]:
        assert link["modelled_bph"] == pytest.approx(link["monitor_bph"], abs=0.05)
    assert s["frequency_fit"]["max_abs_err_bph_study_area"] < 0.1
    assert s["max_stop_to_edge_m"] < 45.0
