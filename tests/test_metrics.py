"""Metric arithmetic: travel-time statistics, paired differences, person delay, calibration errors."""
import math

import numpy as np
import pytest
from scipy import stats

from sgbp import metrics


def test_describe_mean_p90_sd():
    x = [100.0, 120.0, 140.0, 160.0, 400.0]
    d = metrics.describe(x)
    assert d["n"] == 5
    assert d["mean"] == pytest.approx(184.0)
    # P90 with linear interpolation: rank 0.9*(5-1) = 3.6 -> 160 + 0.6*(400-160)
    assert d["p90"] == pytest.approx(304.0)
    # sample SD (ddof = 1)
    assert d["sd"] == pytest.approx(math.sqrt(sum((v - 184.0) ** 2 for v in x) / 4))


def test_describe_edge_cases():
    assert metrics.describe([])["n"] == 0 and math.isnan(metrics.describe([])["mean"])
    one = metrics.describe([42.0])
    assert one["sd"] == 0.0 and one["p90"] == 42.0


def test_paired_diff_pairs_by_seed_not_by_order():
    base = {1: 100.0, 2: 110.0, 3: 90.0, 4: 105.0}
    scheme = {4: 101.0, 2: 100.0, 1: 95.0, 3: 88.0}  # different insertion order
    d = metrics.paired_diff(scheme, base)
    diffs = np.array([95 - 100, 100 - 110, 88 - 90, 101 - 105], dtype=float)
    assert d["n"] == 4
    assert d["mean"] == pytest.approx(diffs.mean())
    half = stats.t.ppf(0.975, 3) * diffs.std(ddof=1) / 2.0
    assert d["lo"] == pytest.approx(diffs.mean() - half)
    assert d["hi"] == pytest.approx(diffs.mean() + half)
    assert d["share_lower"] == 1.0


def test_paired_diff_share_lower_counts_strict_gains_only():
    d = metrics.paired_diff({1: 1.0, 2: 2.0}, {1: 1.0, 2: 3.0})  # differences 0 and -1
    assert d["share_lower"] == 0.5


def test_paired_diff_uses_common_seeds_only():
    d = metrics.paired_diff({1: 10.0, 2: 12.0, 7: 99.0}, {1: 11.0, 2: 11.0, 3: 50.0})
    assert d["n"] == 2
    assert d["mean"] == pytest.approx(0.0)
    assert d["share_lower"] == 0.5


def test_paired_ci_is_narrower_than_unpaired_when_seeds_correlate():
    rng = np.random.default_rng(0)
    common = rng.normal(300, 40, 20)
    base = {i: common[i] for i in range(20)}
    sch = {i: common[i] - 10 + rng.normal(0, 3) for i in range(20)}
    d = metrics.paired_diff(sch, base)
    assert d["hi"] < 0  # a 10 s gain is detected despite 40 s between-seed spread
    assert metrics.ci_excludes_zero(d)


def test_ci_excludes_zero():
    assert metrics.ci_excludes_zero({"n": 5, "lo": 0.1, "hi": 2.0})
    assert metrics.ci_excludes_zero({"n": 5, "lo": -3.0, "hi": -0.5})
    assert not metrics.ci_excludes_zero({"n": 5, "lo": -0.1, "hi": 2.0})
    assert not metrics.ci_excludes_zero({"n": 1, "lo": float("nan"), "hi": float("nan")})


def test_person_delay_and_break_even():
    assert metrics.person_delay_h(2.0, 10.0, 40, 1.3) == pytest.approx(2.0 * 40 + 10.0 * 1.3)
    # buses gain 2 veh-h, cars lose 5 veh-h at 1.3 persons per car: break-even at 3.25 passengers per bus
    assert metrics.break_even_bus_occupancy(-2.0, 5.0, 1.3) == pytest.approx(3.25)
    assert metrics.break_even_bus_occupancy(-2.0, -1.0, 1.3) is None  # both gain: no trade-off
    assert metrics.break_even_bus_occupancy(1.0, 2.0, 1.3) is None
    assert metrics.break_even_bus_occupancy(0.0, 2.0, 1.3) is None
    assert metrics.break_even_bus_occupancy(-1.0, 0.0, 1.3) is None


def test_calibration_errors():
    sim = [30.0, 40.0, float("nan"), 25.0]
    obs = [32.0, 35.0, 30.0, 25.0]
    e = metrics.calibration_errors(sim, obs, lo=[31, 30, 0, 26], hi=[33, 36, 99, 30])
    errs = np.array([-2.0, 5.0, 0.0])
    assert e["n"] == 3
    assert e["rmse"] == pytest.approx(math.sqrt(np.mean(errs ** 2)))
    assert e["mae"] == pytest.approx(np.mean(np.abs(errs)))
    assert e["bias"] == pytest.approx(errs.mean())
    # 30 not in [31,33]; 40 not in [30,36]; 25 not in [26,30]
    assert e["share_in_daily_range"] == 0.0
    e2 = metrics.calibration_errors([32.0], [32.0], lo=[32.0], hi=[32.0])
    assert e2["share_in_daily_range"] == 1.0 and e2["rmse"] == 0.0


def test_pct():
    assert metrics.pct(90.0, 100.0) == pytest.approx(-10.0)
    assert math.isnan(metrics.pct(1.0, 0.0))
