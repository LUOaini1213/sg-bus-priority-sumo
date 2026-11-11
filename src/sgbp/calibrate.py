"""Step 2d: calibrate the two demand rates to the observed AM-peak speed bands.

Targets: every screened monitor link (stop to stop) whose two stops are in the model, with its multi-morning AM
speed (median of the six daily medians, LTA speed bands) and its range over the six mornings. The simulated speed
of a link is the space-mean car speed over the same stop-to-stop path in 07:45-08:45 (edge data), averaged over
the calibration seeds. The grid point with the lowest RMSE over all target links is kept.

Speeds do not identify the origin-destination pattern: other demand patterns could fit as well. The fit is
reported, not tuned link by link.

    python -m sgbp.calibrate [--workers 6]
"""
import argparse

import numpy as np
import pandas as pd

from . import metrics, runner, sim
from .paths import BUILD, CONFIG, OUT, load_json, write_json


def grid_jobs(cfg, seeds):
    jobs = []
    for qa in cfg["q_major"]:
        for qi in cfg["q_minor"]:
            for qf in cfg["q_feed"]:
                for s in seeds:
                    jobs.append({"scheme": "baseline", "seed": s, "q_major": float(qa), "q_minor": float(qi),
                                 "q_feed": float(qf),
                                 "run_dir": str(BUILD / "runs" / "calib" / f"{qa:g}_{qi:g}_{qf:g}_s{s}")})
    return jobs


def link_table(summaries, links):
    """Per grid point and link: simulated speed averaged over seeds (and its spread)."""
    rows = []
    for s in summaries:
        for c in s["calibration"]:
            rows.append({"q_major": s["q_major"], "q_minor": s["q_minor"], "q_feed": s["q_feed"], "seed": s["seed"],
                         "from_stop": c["from_stop"], "to_stop": c["to_stop"], "sim_kmh": c["sim_kmh"]})
    df = pd.DataFrame(rows)
    g = df.groupby(["q_major", "q_minor", "q_feed", "from_stop", "to_stop"]).sim_kmh.agg(
        ["mean", "std", "count"]).reset_index()
    obs = pd.DataFrame(links)[["from_stop", "to_stop", "v_peak", "v_peak_min", "v_peak_max", "v_ref", "corridor",
                               "screen_rank", "match_ratio", "model_m"]]
    return g.merge(obs, on=["from_stop", "to_stop"], how="left")


def score(table):
    out = []
    for (qa, qi, qf), g in table.groupby(["q_major", "q_minor", "q_feed"]):
        allm = metrics.calibration_errors(g["mean"], g.v_peak, g.v_peak_min, g.v_peak_max)
        cor = g[g.corridor]
        corm = metrics.calibration_errors(cor["mean"], cor.v_peak, cor.v_peak_min, cor.v_peak_max)
        out.append({"q_major": qa, "q_minor": qi, "q_feed": qf, **{f"all_{k}": v for k, v in allm.items()},
                    **{f"corridor_{k}": v for k, v in corm.items()}})
    return pd.DataFrame(out).sort_values(["all_rmse", "q_major", "q_minor", "q_feed"]).reset_index(drop=True)


def choose(scores):
    return scores.iloc[0]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_json(CONFIG / "calibration.json")
    seeds = load_json(CONFIG / "assumptions.json")["seeds"]["calibration"]
    info = sim.corridor_info()
    res = runner.run_many(grid_jobs(cfg, seeds), workers=a.workers, force=a.force)
    table = link_table(res, info["calibration_links"])
    scores = score(table)
    best = choose(scores)
    out = OUT / "calibration"
    out.mkdir(parents=True, exist_ok=True)
    scores.to_csv(out / "grid_scores.csv", index=False, float_format="%.4f")
    bt = table[(table.q_major == best.q_major) & (table.q_minor == best.q_minor) & (table.q_feed == best.q_feed)].copy()
    bt = bt.rename(columns={"mean": "sim_kmh_mean", "std": "sim_kmh_sd_over_seeds", "count": "seeds"})
    bt["error_kmh"] = bt.sim_kmh_mean - bt.v_peak
    bt["in_daily_range"] = (bt.sim_kmh_mean >= bt.v_peak_min) & (bt.sim_kmh_mean <= bt.v_peak_max)
    bt.sort_values("screen_rank").to_csv(out / "links_at_chosen.csv", index=False, float_format="%.3f")
    edge_q = (scores.q_major == scores.q_major.min()) | (scores.q_major == scores.q_major.max()) | \
             (scores.q_minor == scores.q_minor.min()) | (scores.q_minor == scores.q_minor.max()) | \
             (scores.q_feed == scores.q_feed.min()) | (scores.q_feed == scores.q_feed.max())
    on_edge = bool(edge_q.iloc[0])
    runs_at_best = [s for s in res if s["q_major"] == best.q_major and s["q_minor"] == best.q_minor
                    and s["q_feed"] == best.q_feed]
    write_json(out / "calibration.json", {
        "q_major_veh_per_h_per_lane": float(best.q_major),
        "q_minor_veh_per_h_per_lane": float(best.q_minor),
        "q_feed_veh_per_h": float(best.q_feed),
        "grid": cfg,
        "seeds": seeds,
        "chosen_on_grid_boundary": on_edge,
        "targets": int(best.all_n),
        "corridor_targets": int(best.corridor_n),
        "rmse_kmh": float(best.all_rmse), "mae_kmh": float(best.all_mae), "bias_kmh": float(best.all_bias),
        "share_in_daily_range": float(best.all_share_in_daily_range),
        "corridor_rmse_kmh": float(best.corridor_rmse), "corridor_mae_kmh": float(best.corridor_mae),
        "corridor_bias_kmh": float(best.corridor_bias),
        "corridor_share_in_daily_range": float(best.corridor_share_in_daily_range),
        "observed_mean_kmh": float(bt.v_peak.mean()),
        "simulated_mean_kmh": float(bt.sim_kmh_mean.mean()),
        "corr_sim_obs": float(np.corrcoef(bt.sim_kmh_mean, bt.v_peak)[0, 1]),
        "car_trips_per_run_mean": float(np.mean([s["n_car_trips"] for s in runs_at_best])),
        "runner_up": scores.iloc[1][["q_major", "q_minor", "q_feed", "all_rmse"]].to_dict() if len(scores) > 1 else None,
        "teleports_per_run_mean": float(np.mean([(s.get("teleports") or {}).get("total", 0) for s in runs_at_best])),
        "cars_not_inserted_per_run_mean": float(np.mean([s["trips"]["car_not_inserted"][0] for s in runs_at_best])),
        "note": "Observed: multi-morning AM speed per link (median over 16-23 Oct 2026, LTA speed bands, from the "
                "monitor screen). Simulated: car space-mean speed over the stop-to-stop path, 07:45-08:45, mean of "
                "the calibration seeds.",
    })
    print(scores.head(8).to_string(index=False))
    return best


if __name__ == "__main__":
    main()
