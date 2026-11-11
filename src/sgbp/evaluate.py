"""Step 4: run every scheme on the same seeds and compare each with the baseline, seed by seed.

    python -m sgbp.evaluate [--workers 6] [--seeds 20]

Writes outputs/results/: per_seed.csv (one row per scheme and seed), summary.json (means, paired differences with
95% t intervals), side_roads.csv, junction_bus_delay.csv and bus_edge_delay.csv.
"""
import argparse
import json

import numpy as np
import pandas as pd

from . import metrics, queue_jump, runner, sim
from .paths import BUILD, CONFIG, OUT, load_json, write_json

RES = OUT / "results"
APPROACH_WINDOW_M = float(load_json(CONFIG / "evaluation.json")["approach_window_m"])


def jobs_for(schemes, seeds, qa, qi, qf):
    return [{"scheme": sc, "seed": s, "q_major": qa, "q_minor": qi, "q_feed": qf,
             "run_dir": str(BUILD / "runs" / "eval" / f"{sc}_s{s}")} for sc in schemes for s in seeds]


def corridor_positions(info):
    """Cumulative end position (m) of every corridor edge."""
    pos, out = 0.0, {}
    for e in info["corridor_edges"]:
        pos += info["corridor_edge_lengths"][e]
        out[e] = pos
    return out


def stop_edge(info, stops_data):
    return {s: stops_data["stops"][s]["edge"] for s in info["corridor_stops"]}


def bus_edge_delays(bus, info, stop_edges):
    """Per corridor edge traversed by the bus: time minus free-flow time minus dwell at a stop on that edge.

    Only edges whose corridor predecessor the bus also used count. A bus whose exit times do not increase along the
    corridor (a loop service that passes some corridor edges twice keeps only its last pass) is left out."""
    ex = bus["edge_exit"]
    order = info["corridor_edges"]
    times = [ex[e] for e in order if e in ex]
    if any(b < a for a, b in zip(times, times[1:])):
        return {}
    dwell_on = {}
    for s, (a, d) in bus["stops"].items():
        dwell_on[stop_edges[s]] = dwell_on.get(stop_edges[s], 0.0) + (d - a)
    out = {}
    for prev, e in zip(order, order[1:]):
        if prev in ex and e in ex:
            free = info["corridor_edge_lengths"][e] / info["corridor_edge_speeds"][e]
            out[e] = ex[e] - ex[prev] - free - dwell_on.get(e, 0.0)
    return out


def signal_windows(info):
    """For each corridor signal: the corridor edges that end in the last APPROACH_WINDOW_M before its stop line,
    without reaching back past the previous signal's stop line."""
    pos = corridor_positions(info)
    lines = sorted(pos[s["edge"]] for s in info["signals"])
    out = {}
    for s in info["signals"]:
        P = pos[s["edge"]]
        prev = max((x for x in lines if x < P - 1e-6), default=0.0)
        lo = max(P - APPROACH_WINDOW_M, prev)
        out[s["tls"]] = [e for e in info["corridor_edges"] if lo + 1e-6 < pos[e] <= P + 1e-6]
    return out


def per_seed(summary, info, stops_data, occ):
    stop_edges = stop_edge(info, stops_data)
    first, last = info["corridor_stops"][0], info["corridor_stops"][-1]
    through = [b for b in summary["buses"] if b["first"] == first and b["last"] == last]
    tt = [b["arrive_last"] - b["depart_first"] for b in through]
    run_t = [b["arrive_last"] - b["depart_first"] - b["dwell_inner"] for b in through]
    d = metrics.describe(tt)
    car_n, car_loss, car_dd, _ = summary["trips"]["car"]
    bus_n, bus_loss, bus_dd, _ = summary["trips"]["bus"]
    not_ins, not_ins_s = summary["trips"].get("car_not_inserted", [0, 0.0])
    car_delay = (car_loss + car_dd + not_ins_s) / 3600.0
    bus_delay = (bus_loss + bus_dd) / 3600.0
    el = summary["edge_timeloss_cars"]
    e2 = summary["e2"]
    row = {"scheme": summary["scheme"], "seed": summary["seed"],
           "bus_n": d["n"], "bus_tt_mean_s": d["mean"], "bus_tt_p90_s": d["p90"], "bus_tt_sd_s": d["sd"],
           "bus_running_time_mean_s": float(np.mean(run_t)) if run_t else float("nan"),
           "car_corridor_n": len(summary["car_corridor_tt"]),
           "car_corridor_tt_mean_s": float(np.mean(summary["car_corridor_tt"])) if summary["car_corridor_tt"] else float("nan"),
           "car_trips": car_n, "car_delay_veh_h": car_delay, "bus_trips": bus_n, "bus_delay_veh_h": bus_delay,
           "car_delay_corridor_sb_veh_h": el.get("corridor_southbound", 0.0) / 3600.0,
           "car_delay_side_roads_veh_h": el.get("side_road", 0.0) / 3600.0,
           "car_delay_all_edges_veh_h": el.get("all_edges", 0.0) / 3600.0,
           "side_road_spillback_share_max": max((v["spillback_share"] for v in e2.values()), default=float("nan")),
           "side_road_p95_queue_m_max": max((v["p95_queue_m"] for v in e2.values()), default=float("nan")),
           "unfinished": summary["unfinished"], "cars_not_inserted": not_ins,
           "car_delay_not_inserted_veh_h": not_ins_s / 3600.0,
           "teleports": (summary.get("teleports") or {}).get("total", 0),
           "buses_incomplete": summary.get("buses_incomplete", 0)}
    row["person_delay_h"] = metrics.person_delay_h(bus_delay, car_delay, occ["bus_central"], occ["car_central"])
    return row


METRICS = ["bus_tt_mean_s", "bus_tt_p90_s", "bus_tt_sd_s", "bus_running_time_mean_s", "car_corridor_tt_mean_s",
           "car_delay_veh_h", "bus_delay_veh_h", "car_delay_corridor_sb_veh_h", "car_delay_side_roads_veh_h",
           "car_delay_all_edges_veh_h", "person_delay_h", "side_road_spillback_share_max",
           "side_road_p95_queue_m_max"]


def compare(df, schemes, base="baseline"):
    out = {}
    b = df[df.scheme == base].set_index("seed")
    for sc in schemes:
        s = df[df.scheme == sc].set_index("seed")
        m = {"n_seeds": int(len(s))}
        for k in METRICS:
            m[k] = {"mean": float(s[k].mean()), "sd_over_seeds": float(s[k].std(ddof=1)) if len(s) > 1 else 0.0}
            if sc != base:
                d = metrics.paired_diff(s[k].dropna().to_dict(), b[k].dropna().to_dict())
                d["ci_excludes_zero"] = metrics.ci_excludes_zero(d)
                d["pct_of_baseline"] = metrics.pct(float(s[k].mean()), float(b[k].mean()))
                m[k]["vs_baseline"] = d
        out[sc] = m
    return out


def person_delay_table(df, schemes, occ, base="baseline"):
    rows = []
    b = df[df.scheme == base].set_index("seed")
    for sc in schemes:
        if sc == base:
            continue
        s = df[df.scheme == sc].set_index("seed")
        d_bus = float((s.bus_delay_veh_h - b.bus_delay_veh_h).mean())
        d_car = float((s.car_delay_veh_h - b.car_delay_veh_h).mean())
        for co in occ["car_persons_per_vehicle"]:
            for bo in occ["bus_passengers_per_bus"]:
                ps = {k: metrics.person_delay_h(s.bus_delay_veh_h[k], s.car_delay_veh_h[k], bo, co) for k in s.index}
                pb = {k: metrics.person_delay_h(b.bus_delay_veh_h[k], b.car_delay_veh_h[k], bo, co) for k in b.index}
                d = metrics.paired_diff(ps, pb)
                rows.append({"scheme": sc, "car_occupancy": co, "bus_passengers": bo, "d_person_h_mean": d["mean"],
                             "d_person_h_lo": d["lo"], "d_person_h_hi": d["hi"],
                             "break_even_bus_passengers": metrics.break_even_bus_occupancy(d_bus, d_car, co)})
    return pd.DataFrame(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--seeds", type=int, default=None)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    asm = load_json(CONFIG / "assumptions.json")
    n = a.seeds or asm["seeds"]["evaluation_n"]
    seeds = list(range(asm["seeds"]["evaluation_first"], asm["seeds"]["evaluation_first"] + n))
    cal = load_json(OUT / "calibration" / "calibration.json")
    qa, qi, qf = cal["q_major_veh_per_h_per_lane"], cal["q_minor_veh_per_h_per_lane"], cal["q_feed_veh_per_h"]
    schemes_cfg = load_json(CONFIG / "schemes.json")["schemes"]
    # TraCI (TSP) runs are the slowest: start them first so the worker pool does not end on a tail of them
    first = sorted((s for s in schemes_cfg if s != "queue_jump"), key=lambda s: not schemes_cfg[s]["tsp"])
    info = sim.corridor_info()
    stops_data = json.load(open(BUILD / "net" / "stops.json", encoding="utf-8"))
    res = runner.run_many(jobs_for(first, seeds, qa, qi, qf), workers=a.workers, force=a.force)
    # the queue jump goes to the junction where baseline buses lose most time
    jd = junction_delay(res, info, stops_data)
    worst = jd[jd.kind == "junction"].sort_values("bus_delay_mean_s", ascending=False).iloc[0]
    qj = queue_jump.build(worst.tls, info, sim.signal_plans(qa, qi, qf))
    res += runner.run_many(jobs_for(["queue_jump"], seeds, qa, qi, qf), workers=a.workers, force=a.force)
    schemes = list(schemes_cfg)
    occ = asm["occupancy"]
    df = pd.DataFrame([per_seed(s, info, stops_data, occ) for s in res if s["scheme"] in schemes])
    df = df.sort_values(["scheme", "seed"]).reset_index(drop=True)
    RES.mkdir(parents=True, exist_ok=True)
    df.to_csv(RES / "per_seed.csv", index=False, float_format="%.4f")
    jd.to_csv(RES / "junction_bus_delay.csv", index=False, float_format="%.3f")
    bed = bus_edge_delay_table(res, info, stops_data, schemes)
    bed.to_csv(RES / "bus_edge_delay.csv", index=False, float_format="%.3f")
    sr = side_road_table(res, schemes)
    sr.to_csv(RES / "side_roads.csv", index=False, float_format="%.4f")
    pdt = person_delay_table(df, schemes, occ)
    pdt.to_csv(RES / "person_delay_sensitivity.csv", index=False, float_format="%.4f")
    comp = compare(df, schemes)
    write_json(RES / "summary.json", {
        "seeds": seeds, "q_major": qa, "q_minor": qi, "q_feed": qf,
        "queue_jump_junction": {"tls": worst.tls, "name": worst["name"], "bus_delay_mean_s": float(worst.bus_delay_mean_s),
                                "stop_line_m": float(worst.stop_line_m), **qj},
        "runs": {"teleports_total": int(df.teleports.sum()), "cars_not_inserted_total": int(df.cars_not_inserted.sum()),
                 "buses_incomplete_total": int(df.buses_incomplete.sum())},
        "occupancy_central": {"bus": occ["bus_central"], "car": occ["car_central"]},
        "schemes": {k: {"label": v["label"], "role": v["role"]} for k, v in schemes_cfg.items()},
        "results": comp,
    })
    return df, comp


def junction_delay(results, info, stops_data, scheme="baseline"):
    """Mean bus delay in the last 150 m before each corridor signal (baseline runs)."""
    stop_edges = stop_edge(info, stops_data)
    win = signal_windows(info)
    pos = corridor_positions(info)
    rows = []
    for sig in info["signals"]:
        vals = []
        for s in results:
            if s["scheme"] != scheme:
                continue
            for b in s["buses"]:
                ed = bus_edge_delays(b, info, stop_edges)
                es = [e for e in win[sig["tls"]] if e in ed]
                if es and len(es) == len(win[sig["tls"]]):
                    vals.append(sum(ed[e] for e in es))
        rows.append({"tls": sig["tls"], "name": sig.get("name", sig["tls"]), "kind": sig["kind"],
                     "stop_line_m": pos[sig["edge"]],
                     "buses": len(vals), "bus_delay_mean_s": float(np.mean(vals)) if vals else float("nan"),
                     "bus_delay_p90_s": metrics.p90(vals) if vals else float("nan")})
    return pd.DataFrame(rows)


def bus_edge_delay_table(results, info, stops_data, schemes):
    stop_edges = stop_edge(info, stops_data)
    pos = corridor_positions(info)
    acc = {}
    for s in results:
        if s["scheme"] not in schemes:
            continue
        for b in s["buses"]:
            for e, v in bus_edge_delays(b, info, stop_edges).items():
                acc.setdefault((s["scheme"], e), []).append(v)
    rows = [{"scheme": sc, "edge": e, "end_m": pos[e], "length_m": info["corridor_edge_lengths"][e],
             "bus_delay_mean_s": float(np.mean(v)), "n": len(v)} for (sc, e), v in acc.items()]
    return pd.DataFrame(rows).sort_values(["scheme", "end_m"])


def side_road_table(results, schemes):
    rows = []
    for s in results:
        if s["scheme"] not in schemes:
            continue
        for k, v in s["e2"].items():
            rows.append({"scheme": s["scheme"], "seed": s["seed"], "approach": k, **v})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.groupby(["scheme", "approach", "name", "group", "length_m"]).agg(
        mean_queue_m=("mean_queue_m", "mean"), p95_queue_m=("p95_queue_m", "mean"),
        spillback_share=("spillback_share", "mean"), seeds=("seed", "nunique")).reset_index()


if __name__ == "__main__":
    main()
