"""Paired-seed comparison and per-seed metrics (sgbp.evaluate) on synthetic runs."""
import numpy as np
import pandas as pd
import pytest

from sgbp import evaluate, report
from sgbp.paths import CONFIG, OUT, load_json

OCC = {"bus_central": 40, "car_central": 1.3, "car_persons_per_vehicle": [1.0, 1.3], "bus_passengers_per_bus": [20, 40]}
INFO = {"corridor_stops": ["A", "B", "C"], "corridor_edges": ["e1", "e2", "e3"],
        "corridor_edge_lengths": {"e1": 100.0, "e2": 200.0, "e3": 100.0},
        "corridor_edge_speeds": {"e1": 10.0, "e2": 10.0, "e3": 10.0},
        "signals": [{"tls": "J", "edge": "e2", "kind": "junction", "name": "Cross St"},
                    {"tls": "P", "edge": "e3", "kind": "midblock", "name": "crossing"}]}
STOPS = {"stops": {"A": {"edge": "e1"}, "B": {"edge": "e2"}, "C": {"edge": "e3"}}}


def bus(i, t0, tt, dwell_b=10.0):
    return {"id": f"bus_1_1_{i:03d}", "first": "A", "last": "C", "depart_first": t0, "arrive_last": t0 + tt,
            "dwell_inner": dwell_b, "stops": {"A": [t0 - 5, t0], "B": [t0 + 30, t0 + 30 + dwell_b],
                                              "C": [t0 + tt, t0 + tt + 5]},
            "edge_exit": {"e1": t0 + 12, "e2": t0 + 12 + 20 + dwell_b + 25, "e3": t0 + tt + 8}}


def summary(scheme, seed, tts, car_loss=3600.0):
    return {"scheme": scheme, "seed": seed, "buses": [bus(i, 1000 + 100 * i, t) for i, t in enumerate(tts)],
            "car_corridor_tt": [100.0, 120.0], "trips": {"car": [10, car_loss, 0.0, 0.0], "bus": [3, 360.0, 0.0, 0.0],
                                                           "car_not_inserted": [1, 360.0]},
            "edge_timeloss_cars": {"corridor_southbound": 720.0, "side_road": 36.0, "all_edges": 3600.0},
            "e2": {"X": {"name": "Side Rd", "group": "side_road", "length_m": 100.0, "mean_queue_m": 10.0 * seed,
                         "spillback_share": 0.25, "p95_queue_m": 80.0}}, "unfinished": 0,
            "teleports": {"total": 2}, "buses_incomplete": 1}


def test_per_seed_metrics():
    r = evaluate.per_seed(summary("baseline", 1, [300.0, 320.0, 400.0]), INFO, STOPS, OCC)
    assert r["bus_n"] == 3
    assert r["bus_tt_mean_s"] == pytest.approx(340.0)
    assert r["bus_tt_p90_s"] == pytest.approx(np.percentile([300, 320, 400], 90))
    assert r["bus_running_time_mean_s"] == pytest.approx(330.0)
    assert r["car_delay_veh_h"] == pytest.approx((3600.0 + 0.0 + 360.0) / 3600.0)  # includes never-inserted cars
    assert r["bus_delay_veh_h"] == pytest.approx(0.1)
    assert r["person_delay_h"] == pytest.approx(0.1 * 40 + 1.1 * 1.3)
    assert r["car_delay_corridor_sb_veh_h"] == pytest.approx(0.2)
    assert r["side_road_spillback_share_max"] == 0.25 and r["teleports"] == 2 and r["buses_incomplete"] == 1


def test_bus_edge_delays_subtract_free_flow_and_dwell():
    d = evaluate.bus_edge_delays(bus(0, 1000.0, 300.0), INFO, {"A": "e1", "B": "e2", "C": "e3"})
    # e2: exit-to-exit 55 s, free flow 20 s, dwell 10 s at B -> 25 s
    assert d["e2"] == pytest.approx(25.0)
    # e3: exit-to-exit 241 s, free flow 10 s, dwell 5 s at C
    assert d["e3"] == pytest.approx((1000 + 300 + 8) - (1000 + 12 + 55) - 10.0 - 5.0)
    assert "e1" not in d  # no exit time before the first edge


def test_compare_pairs_by_seed():
    rows = []
    rng = np.random.default_rng(3)
    for seed in range(1, 11):
        common = rng.normal(400, 50)
        rows.append(evaluate.per_seed(summary("baseline", seed, [common, common + 20]), INFO, STOPS, OCC))
        rows.append(evaluate.per_seed(summary("tsp", seed, [common - 15, common + 5], car_loss=4000.0),
                                      INFO, STOPS, OCC))
    df = pd.DataFrame(rows).sample(frac=1.0, random_state=0)  # shuffled: pairing must use the seed column
    c = evaluate.compare(df, ["baseline", "tsp"])
    d = c["tsp"]["bus_tt_mean_s"]["vs_baseline"]
    assert d["mean"] == pytest.approx(-15.0) and d["lo"] == pytest.approx(-15.0) and d["n"] == 10
    assert d["ci_excludes_zero"] and d["share_lower"] == 1.0
    assert c["tsp"]["car_delay_veh_h"]["vs_baseline"]["mean"] == pytest.approx(400.0 / 3600.0)
    assert "vs_baseline" not in c["baseline"]["bus_tt_mean_s"]


def test_person_delay_table_break_even():
    rows = []
    for seed in (1, 2, 3):
        b = evaluate.per_seed(summary("baseline", seed, [300.0]), INFO, STOPS, OCC)
        s = evaluate.per_seed(summary("x", seed, [280.0], car_loss=3600.0 + 360.0), INFO, STOPS, OCC)
        s["bus_delay_veh_h"] = b["bus_delay_veh_h"] - 0.05  # buses gain 0.05 veh-h, cars lose 0.1 veh-h
        rows += [b, s]
    t = evaluate.person_delay_table(pd.DataFrame(rows), ["baseline", "x"], OCC)
    r = t[(t.car_occupancy == 1.3) & (t.bus_passengers == 20)].iloc[0]
    assert r.break_even_bus_passengers == pytest.approx(0.1 * 1.3 / 0.05)
    assert r.d_person_h_mean == pytest.approx(-0.05 * 20 + 0.1 * 1.3)


def test_signal_windows_and_junction_delay():
    # edges end at 100, 300 and 400 m; the last 150 m before the stop line at 300 m is e2 only, before 400 m e3 only
    assert evaluate.corridor_positions(INFO) == {"e1": 100.0, "e2": 300.0, "e3": 400.0}
    assert evaluate.signal_windows(INFO) == {"J": ["e2"], "P": ["e3"]}
    res = [summary("baseline", 1, [300.0, 320.0]), summary("baseline", 2, [340.0]), summary("tsp", 1, [100.0])]
    jd = evaluate.junction_delay(res, INFO, STOPS).set_index("tls")
    assert jd.loc["J", "buses"] == 3 and jd.loc["J", "name"] == "Cross St" and jd.loc["J", "kind"] == "junction"
    assert jd.loc["J", "bus_delay_mean_s"] == pytest.approx(25.0)   # the tsp run is not a baseline run
    assert jd.loc["J", "stop_line_m"] == 300.0
    # e3: exit-to-exit (tt + 8) - 67, minus 10 s free flow and 5 s dwell at C
    assert jd.loc["P", "bus_delay_mean_s"] == pytest.approx((300 + 320 + 340) / 3 + 8 - 67 - 15)


def test_bus_edge_delay_and_side_road_tables():
    res = [summary("baseline", 1, [300.0]), summary("baseline", 2, [340.0]), summary("tsp", 1, [280.0])]
    bed = evaluate.bus_edge_delay_table(res, INFO, STOPS, ["baseline", "tsp"]).set_index(["scheme", "edge"])
    assert bed.loc[("baseline", "e2"), "bus_delay_mean_s"] == pytest.approx(25.0) and bed.loc[("baseline", "e2"), "n"] == 2
    assert bed.loc[("tsp", "e3"), "bus_delay_mean_s"] == pytest.approx(280 + 8 - 67 - 15)
    assert bed.loc[("baseline", "e3"), "end_m"] == 400.0
    sr = evaluate.side_road_table(res, ["baseline", "tsp"]).set_index(["scheme", "approach"])
    assert sr.loc[("baseline", "X"), "mean_queue_m"] == pytest.approx(15.0) and sr.loc[("baseline", "X"), "seeds"] == 2
    assert sr.loc[("tsp", "X"), "spillback_share"] == pytest.approx(0.25)


def test_bus_edge_delays_skip_loops_and_gaps():
    b = bus(0, 1000.0, 300.0)
    loop = {**b, "edge_exit": {**b["edge_exit"], "e1": 5000.0}}  # e1 passed again at the end of a loop
    assert evaluate.bus_edge_delays(loop, INFO, {"A": "e1", "B": "e2", "C": "e3"}) == {}
    gap = {**b, "edge_exit": {"e1": b["edge_exit"]["e1"], "e3": b["edge_exit"]["e3"]}}  # e2 not on its route
    assert evaluate.bus_edge_delays(gap, INFO, {"A": "e1", "B": "e2", "C": "e3"}) == {}


def test_committed_summary_follows_from_the_committed_seeds():
    """Every mean and interval in summary.json (the README's source) is recomputed from per_seed.csv."""
    df = pd.read_csv(OUT / "results" / "per_seed.csv")
    saved = load_json(OUT / "results" / "summary.json")
    schemes = list(saved["schemes"])
    assert {s: sorted(g.seed) for s, g in df.groupby("scheme")} == {s: saved["seeds"] for s in schemes}
    now = evaluate.compare(df, schemes)
    for sc in schemes:
        for m in evaluate.METRICS:
            a, b = now[sc][m], saved["results"][sc][m]
            assert b["mean"] == pytest.approx(a["mean"], abs=1e-3), (sc, m)
            if sc != "baseline":
                for k in ("n", "mean", "lo", "hi", "share_lower"):
                    assert b["vs_baseline"][k] == pytest.approx(a["vs_baseline"][k], abs=1e-3), (sc, m, k)
    occ = load_json(CONFIG / "assumptions.json")["occupancy"]
    table = evaluate.person_delay_table(df, schemes, occ)
    cols = ["d_person_h_mean", "d_person_h_lo", "d_person_h_hi", "break_even_bus_passengers"]
    kept = pd.read_csv(OUT / "results" / "person_delay_sensitivity.csv")
    assert list(kept.scheme) == list(table.scheme)
    assert np.allclose(kept[cols].astype(float), table[cols].astype(float), rtol=1e-2, atol=1e-2, equal_nan=True)
    assert saved["runs"]["buses_incomplete_total"] == df.buses_incomplete.sum()


def test_buses_that_missed_a_stop_account_for_every_incomplete_bus():
    """The list matches the per-seed counts, and putting the slow end-to-end buses back changes no conclusion."""
    df = pd.read_csv(OUT / "results" / "per_seed.csv").set_index(["scheme", "seed"])
    m = pd.read_csv(OUT / "results" / "buses_missing_a_stop.csv")
    counts = m.groupby(["scheme", "seed"]).size()
    assert counts.to_dict() == df.buses_incomplete[df.buses_incomplete > 0].to_dict()
    e2e = m[m.end_to_end]
    assert e2e.reached_last_stop.all() and e2e.first_to_last_s.notna().all()
    # with them, every scheme has the same number of end-to-end buses in a seed
    total = df.bus_n.add(e2e.groupby(["scheme", "seed"]).size(), fill_value=0)
    assert (total.groupby("seed").nunique() == 1).all()
    d = report.load_data()
    for k, v in d["derived"]["missed"]["diffs"].items():
        old = d["res"]["results"][k]["bus_tt_mean_s"]["vs_baseline"]
        assert (v["lo"] > 0, v["hi"] < 0) == (old["lo"] > 0, old["hi"] < 0), k
    g = e2e[(e2e.scheme == "bus_lane_extended") & (e2e.seed == 6)].first_to_last_s
    n, mean = df.bus_n["bus_lane_extended", 6], df.bus_tt_mean_s["bus_lane_extended", 6]
    b = e2e[(e2e.scheme == "baseline") & (e2e.seed == 6)].first_to_last_s
    nb, mb = df.bus_n["baseline", 6], df.bus_tt_mean_s["baseline", 6]
    one = report.missed_stop_buses(
        report._csv(OUT / "results" / "buses_missing_a_stop.csv"),
        [r for r in report._csv(OUT / "results" / "per_seed.csv") if r["seed"] == "6"], d)["diffs"]["bus_lane_extended"]
    assert one["mean"] == pytest.approx((n * mean + g.sum()) / (n + len(g)) - (nb * mb + b.sum()) / (nb + len(b)))
