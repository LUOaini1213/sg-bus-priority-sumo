"""Demand generation: common random numbers across schemes, Poisson car trips, bus departures and dwell times."""
import numpy as np
import pytest

from sgbp import demand

CAR = {"speed_factor_mean": 1.0, "speed_factor_sd": 0.1}
BUS = {"dwell_dead_time_s": 6.0, "dwell_per_boarding_s": 2.5, "headway_jitter_sd_frac": 0.2}
STOPS = {"stops": {}, "boardings_per_hour": {"A": 120.0, "B": 60.0},
         "services": [{"service": "10", "direction": 1, "bph": 6.0, "stops": ["A", "B", "C"], "edges": ["e"]},
                      {"service": "20", "direction": 1, "bph": 4.0, "stops": ["A", "B"], "edges": ["e"]}]}
ODS = [("o1", "d1", 600.0), ("o1", "d2", 120.0), ("o2", "d1", 0.5)]


def test_same_seed_same_cars_different_seed_different_cars():
    a = demand.car_trips(ODS, 7, 3600, CAR)
    b = demand.car_trips(ODS, 7, 3600, CAR)
    c = demand.car_trips(ODS, 8, 3600, CAR)
    assert a == b
    assert a != c
    assert all(x[0] <= y[0] for x, y in zip(a, a[1:]))  # sorted by departure


def test_car_counts_follow_od_flows():
    n = {(o, d): 0 for o, d, _ in ODS}
    seeds = range(30)
    for s in seeds:
        for t, o, d, sf in demand.car_trips(ODS, s, 1800, CAR):
            n[(o, d)] += 1
            assert 0 <= t < 1800 and sf >= 0.6
    assert n[("o1", "d1")] / len(seeds) == pytest.approx(300.0, rel=0.05)
    assert n[("o1", "d2")] / len(seeds) == pytest.approx(60.0, rel=0.1)


def test_bus_departures_are_headway_spaced():
    rng = np.random.default_rng(1)
    t = demand.bus_departures(6.0, rng, 3600, 0.0)
    assert len(t) == 6
    assert np.allclose(np.diff(t), 600.0)
    assert t[0] == pytest.approx(np.random.default_rng(1).uniform(0, 600.0))  # random phase within one headway


def test_buses_identical_for_a_seed_and_dwell_formula():
    a = demand.bus_vehicles(3, 3600, STOPS, BUS)
    b = demand.bus_vehicles(3, 3600, STOPS, BUS)
    assert a == b
    assert a != demand.bus_vehicles(4, 3600, STOPS, BUS)
    for v in a:
        for st, dw in zip(v["stops"], v["dwell"]):
            k = (dw - BUS["dwell_dead_time_s"]) / BUS["dwell_per_boarding_s"]
            assert k >= 0 and abs(k - round(k)) < 1e-6  # dead time + whole boardings x per-boarding time


def test_boardings_per_bus_split_over_the_services_at_a_stop():
    """Stop A: 120 boardings/h over 6 + 4 buses/h -> mean 12 boardings per bus; C has no data -> fallback."""
    dw = {}
    for seed in range(200):
        for v in demand.bus_vehicles(seed, 3600, STOPS, BUS):
            for st, d in zip(v["stops"], v["dwell"]):
                dw.setdefault(st, []).append((d - 6.0) / 2.5)
    assert np.mean(dw["A"]) == pytest.approx(12.0, rel=0.05)
    assert np.var(dw["A"]) == pytest.approx(12.0, rel=0.15)  # Poisson: variance = mean
    assert np.mean(dw["B"]) == pytest.approx(6.0, rel=0.05)
    assert np.mean(dw["C"]) == pytest.approx(np.median([12.0, 6.0]), rel=0.1)
