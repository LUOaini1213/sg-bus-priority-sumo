"""Metric arithmetic, kept free of SUMO so it can be tested directly."""
import math

import numpy as np
from scipy import stats


def p90(values):
    """90th percentile with linear interpolation between order statistics (numpy's default)."""
    v = np.asarray(values, dtype=float)
    if v.size == 0:
        return float("nan")
    return float(np.percentile(v, 90))


def describe(values):
    """Mean, P90 and sample standard deviation (ddof=1) of a set of travel times."""
    v = np.asarray(values, dtype=float)
    if v.size == 0:
        return {"n": 0, "mean": float("nan"), "p90": float("nan"), "sd": float("nan")}
    return {"n": int(v.size), "mean": float(v.mean()), "p90": p90(v),
            "sd": float(v.std(ddof=1)) if v.size > 1 else 0.0}


def paired_diff(a_by_seed, b_by_seed, conf=0.95):
    """Scheme minus baseline over the seeds both have: mean difference, t-based CI, n and the share of seeds in
    which the scheme is lower. Inputs are dicts {seed: value}."""
    seeds = sorted(set(a_by_seed) & set(b_by_seed))
    d = np.array([a_by_seed[s] - b_by_seed[s] for s in seeds], dtype=float)
    d = d[~np.isnan(d)]
    n = d.size
    if n == 0:
        return {"n": 0, "mean": float("nan"), "lo": float("nan"), "hi": float("nan"), "share_lower": float("nan")}
    m = float(d.mean())
    if n == 1:
        return {"n": 1, "mean": m, "lo": float("nan"), "hi": float("nan"), "share_lower": float(np.mean(d < 0))}
    se = float(d.std(ddof=1)) / math.sqrt(n)
    t = float(stats.t.ppf(0.5 + conf / 2, n - 1))
    return {"n": int(n), "mean": m, "lo": m - t * se, "hi": m + t * se, "share_lower": float(np.mean(d < 0))}


def ci_excludes_zero(d):
    return bool(d["n"] > 1 and (d["lo"] > 0 or d["hi"] < 0))


def person_delay_h(bus_delay_veh_h, car_delay_veh_h, bus_occ, car_occ):
    """Person-hours of delay = bus vehicle-hours x passengers per bus + car vehicle-hours x persons per car."""
    return bus_delay_veh_h * bus_occ + car_delay_veh_h * car_occ


def break_even_bus_occupancy(d_bus_veh_h, d_car_veh_h, car_occ):
    """Passengers per bus at which a scheme's change in person-delay is zero.

    Only defined when buses gain and cars lose (or the reverse); returns None otherwise.
    """
    if d_bus_veh_h == 0 or (d_bus_veh_h < 0) == (d_car_veh_h * car_occ < 0) or d_car_veh_h == 0:
        return None
    return -d_car_veh_h * car_occ / d_bus_veh_h


def calibration_errors(sim, obs, lo=None, hi=None):
    """Errors of simulated against observed speeds (km/h): RMSE, MAE, mean bias (sim - obs), and the share of
    links whose simulated speed lies inside the observed day-to-day range [lo, hi]."""
    s = np.asarray(sim, dtype=float)
    o = np.asarray(obs, dtype=float)
    ok = ~(np.isnan(s) | np.isnan(o))
    s, o = s[ok], o[ok]
    e = s - o
    out = {"n": int(e.size), "rmse": float(np.sqrt(np.mean(e ** 2))) if e.size else float("nan"),
           "mae": float(np.mean(np.abs(e))) if e.size else float("nan"),
           "bias": float(np.mean(e)) if e.size else float("nan")}
    if lo is not None and hi is not None:
        lo = np.asarray(lo, dtype=float)[ok]
        hi = np.asarray(hi, dtype=float)[ok]
        out["share_in_daily_range"] = float(np.mean((s >= lo) & (s <= hi))) if e.size else float("nan")
    return out


def pct(new, old):
    return 100.0 * (new - old) / old if old else float("nan")
