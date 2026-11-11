"""Calibration scoring and the consistency of the committed calibration outputs."""
import json

import numpy as np
import pandas as pd
import pytest

from sgbp import calibrate
from sgbp.paths import OUT

LINKS = [{"from_stop": "A", "to_stop": "B", "v_peak": 30.0, "v_peak_min": 28.0, "v_peak_max": 33.0, "v_ref": 50.0,
          "corridor": True, "screen_rank": 3, "match_ratio": 1.0, "model_m": 300.0},
         {"from_stop": "C", "to_stop": "D", "v_peak": 40.0, "v_peak_min": 38.0, "v_peak_max": 41.0, "v_ref": 55.0,
          "corridor": False, "screen_rank": 90, "match_ratio": 0.9, "model_m": 400.0}]


def summaries(level, speeds_by_seed):
    out = []
    for seed, (ab, cd) in speeds_by_seed.items():
        out.append({"q_major": level[0], "q_minor": level[1], "q_feed": level[2], "seed": seed,
                    "calibration": [{"from_stop": "A", "to_stop": "B", "sim_kmh": ab},
                                    {"from_stop": "C", "to_stop": "D", "sim_kmh": cd}]})
    return out


def test_link_table_averages_seeds_and_score_picks_lowest_rmse():
    res = summaries((100, 50, 2000), {1: (34.0, 44.0), 2: (36.0, 46.0)})      # errors +5, +5
    res += summaries((120, 50, 2000), {1: (31.0, 39.0), 2: (29.0, 41.0)})     # errors 0, 0 on average
    res += summaries((140, 50, 2000), {1: (20.0, 30.0), 2: (22.0, 32.0)})     # errors -9, -9
    t = calibrate.link_table(res, LINKS)
    row = t[(t.q_major == 100) & (t.from_stop == "A")].iloc[0]
    assert row["mean"] == pytest.approx(35.0) and row["std"] == pytest.approx(np.std([34, 36], ddof=1))
    s = calibrate.score(t)
    best = calibrate.choose(s)
    assert (best.q_major, best.q_minor, best.q_feed) == (120, 50, 2000)
    assert best.all_rmse == pytest.approx(0.0)
    assert best.corridor_n == 1 and best.all_n == 2
    worst = s.iloc[-1]
    assert worst.q_major == 140 and worst.all_bias == pytest.approx(-9.0)


def test_committed_calibration_is_the_grid_minimum():
    cal = json.load(open(OUT / "calibration" / "calibration.json", encoding="utf-8"))
    grid = pd.read_csv(OUT / "calibration" / "grid_scores.csv")
    best = grid.sort_values("all_rmse").iloc[0]
    assert cal["q_major_veh_per_h_per_lane"] == best.q_major
    assert cal["q_minor_veh_per_h_per_lane"] == best.q_minor
    assert cal["q_feed_veh_per_h"] == best.q_feed
    assert cal["rmse_kmh"] == pytest.approx(best.all_rmse, abs=1e-3)
    assert len(grid) == len(cal["grid"]["q_major"]) * len(cal["grid"]["q_minor"]) * len(cal["grid"]["q_feed"])


def test_committed_link_errors_reproduce_the_fit():
    cal = json.load(open(OUT / "calibration" / "calibration.json", encoding="utf-8"))
    t = pd.read_csv(OUT / "calibration" / "links_at_chosen.csv")
    assert np.allclose(t.error_kmh, t.sim_kmh_mean - t.v_peak, atol=2e-3)
    assert cal["rmse_kmh"] == pytest.approx(float(np.sqrt(np.mean(t.error_kmh ** 2))), abs=2e-3)
    assert cal["bias_kmh"] == pytest.approx(float(t.error_kmh.mean()), abs=2e-3)
    c = t[t.corridor]
    assert cal["corridor_rmse_kmh"] == pytest.approx(float(np.sqrt(np.mean(c.error_kmh ** 2))), abs=2e-3)
    assert cal["share_in_daily_range"] == pytest.approx(float(t.in_daily_range.mean()), abs=1e-9)
    assert cal["targets"] == len(t)
