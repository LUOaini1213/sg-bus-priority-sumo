"""Run one scheme for one seed and reduce SUMO's outputs to a small JSON summary.

    python -m sgbp.sim baseline 1 --q-major 300 --q-minor 120
"""
import argparse
import gzip
import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd

from . import corridor_net, demand, geo, network, signals, summary
from .paths import BUILD, CONFIG, OUT, load_json, stable_bytes, sumo_bin

COMMON = BUILD / "common"
RUNS = BUILD / "runs"


# ----------------------------------------------------------------------------------------------- preparation
def corridor_info():
    p = COMMON / "corridor_info.json"
    return json.load(open(p, encoding="utf-8"))


def prepare():
    """Files shared by every run: bus stops, mid-block signal plans, detectors and corridor geometry."""
    COMMON.mkdir(parents=True, exist_ok=True)
    net = network.load(corridor_net.STUDY_NET)
    d = json.load(open(demand.STOPS_JSON, encoding="utf-8"))
    demand.write_bus_stops(COMMON / "busstops.add.xml", d)
    mids = signals.write_midblock_programs(net, COMMON / "midblock.add.xml")
    choice = load_json(OUT / "corridor" / "choice.json")
    cstops = choice["chosen"]["stops"]
    ce = pd.read_csv(OUT / "network" / "corridor_edges.csv")
    cedges = list(ce.edge)
    sig = signals.corridor_signals(net, cedges)
    for s in sig:
        s["kind"] = "midblock" if s["tls"] in mids else "junction"
        s["name"] = (signals.cross_street(net, s["tls"]) if s["kind"] == "junction"
                     else f"signalised crossing at {round(s['stop_line_m'], -1):.0f} m")
    # Approaches to the corridor's junction signals other than the corridor itself: the stop-line edge plus the
    # upstream edges of the same road, up to APPROACH_M. Every lane of every chain edge gets a detector.
    det, groups, approaches = [], {}, []
    for s in sig:
        if s["kind"] != "junction":
            continue
        tl = net.getTLS(s["tls"])
        incoming = sorted({c[0].getEdge().getID() for c in tl.getConnections()} - set(cedges))
        chains = {eid: approach_chain(net, eid, set(cedges)) for eid in incoming}
        # a joined signal also lists edges inside the junction: keep only chains that start at a stop line that
        # is not part of another approach
        heads = [eid for eid in incoming if not any(eid in c[1:] for c in chains.values())]
        for eid in heads:
            chain, e = chains[eid], net.getEdge(eid)
            grp = "corridor_northbound" if e.getName() == "Bendemeer Road" else "side_road"
            groups.setdefault(grp, []).extend(x for x in chain if x not in groups.get(grp, []))
            heading = geo.compass(geo.bearing(e.getShape()[-2], e.getShape()[-1]))
            approaches.append({"id": f"{e.getName()} ({heading}-bound)", "name": e.getName(), "group": grp,
                               "tls": s["tls"], "junction": s["name"], "edges": chain,
                               "length_m": round(sum(net.getEdge(x).getLength() for x in chain), 1)})
            for x in chain:
                for lane in net.getEdge(x).getLanes():
                    if lane.allows("passenger") and f"e2_{lane.getID()}" not in {d["id"] for d in det}:
                        det.append({"id": f"e2_{lane.getID()}", "lane": lane.getID(), "edge": x,
                                    "len": lane.getLength()})
    if len({a["id"] for a in approaches}) != len(approaches):
        raise RuntimeError("approach labels are not unique")
    # calibration links: screened monitor links with both stops mapped in the network
    from . import monitor
    scr = monitor.screen()
    bm = monitor.by_morning()
    rng = bm.groupby(["from_stop", "to_stop"]).v_peak.agg(["min", "max"]).reset_index()
    scr = scr.merge(rng, on=["from_stop", "to_stop"], how="left")
    stops = d["stops"]
    calib = []
    for r in scr.itertuples():
        if r.from_stop in stops and r.to_stop in stops:
            a, b = stops[r.from_stop], stops[r.to_stop]
            try:
                path = network.path_through(net, [a["edge"], b["edge"]])
            except ValueError:
                continue
            pieces = path_pieces(net, path, a["pos"], b["pos"])
            length = sum(p[1] for p in pieces)
            if length < 50 or length > 2.0 * 1000 * r.link_km + 200:
                continue
            calib.append({"from_stop": r.from_stop, "to_stop": r.to_stop, "screen_rank": int(r.screen_rank),
                          "v_peak": float(r.v_peak), "v_ref": float(r.v_ref), "v_peak_min": float(r.min),
                          "v_peak_max": float(r.max), "match_ratio": float(r.match_ratio),
                          "link_km": float(r.link_km), "model_m": length, "pieces": pieces,
                          "corridor": r.from_stop in cstops and r.to_stop in cstops and
                          cstops.index(r.to_stop) == cstops.index(r.from_stop) + 1})
    info = {"corridor_stops": cstops, "corridor_edges": cedges, "signals": sig, "detectors": det,
            "approaches": approaches, "approach_groups": groups, "midblock_tls": mids, "calibration_links": calib,
            "corridor_edge_lengths": {e: net.getEdge(e).getLength() for e in cedges},
            "corridor_edge_speeds": {e: net.getEdge(e).getSpeed() for e in cedges},
            "edge_speeds": {e.getID(): e.getSpeed() for e in net.getEdges()}}
    with open(COMMON / "corridor_info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    return info


APPROACH_M = 300.0


def approach_chain(net, edge_id, exclude, max_m=APPROACH_M):
    """The approach edge and its upstream edges on the same road (the busiest one at each step), up to max_m."""
    chain, total = [edge_id], net.getEdge(edge_id).getLength()
    cur = net.getEdge(edge_id)
    while total < max_m:
        ups = [u for u in cur.getIncoming() if u.getName() == cur.getName() and u.getID() not in exclude
               and u.getID() not in chain and u.allows("passenger")]
        if not ups:
            break
        cur = max(ups, key=lambda u: (u.getLaneNumber(), u.getLength()))
        chain.append(cur.getID())
        total += cur.getLength()
    return chain


def path_pieces(net, path, pos_a, pos_b):
    """(edge, metres) pieces of the path from pos_a on its first edge to pos_b on its last edge."""
    if len(path) == 1:
        return [(path[0], max(0.0, pos_b - pos_a))]
    out = [(path[0], max(0.0, net.getEdge(path[0]).getLength() - pos_a))]
    out += [(e, net.getEdge(e).getLength()) for e in path[1:-1]]
    out.append((path[-1], pos_b))
    return [p for p in out if p[1] > 0]


# ------------------------------------------------------------------------------------------------ running
def sumo_args(scheme, run_dir, seed, extra_add=(), plans=None):
    """Additional files in load order: stops, junction plans, mid-block plans, outputs, scheme extras (the last
    program loaded for a signal is the one that runs)."""
    a = load_json(CONFIG / "assumptions.json")["simulation"]
    adds = [str(COMMON / "busstops.add.xml")] + ([str(plans)] if plans else []) + [
        str(COMMON / "midblock.add.xml"), str(run_dir / "meandata.add.xml")] + list(extra_add)
    return [sumo_bin("sumo"), "-n", str(corridor_net.scheme_net(scheme)), "-r", str(run_dir / "routes.rou.xml"),
            "-a", ",".join(adds), "--begin", "0", "--end", str(a["sim_end_s"]), "--step-length",
            str(a["step_length_s"]), "--seed", str(seed), "--time-to-teleport", "300",
            "--tripinfo-output", str(run_dir / "tripinfo.xml"), "--tripinfo-output.write-unfinished", "true",
            "--stop-output", str(run_dir / "stops.xml"),
            "--vehroute-output", str(run_dir / "vehroutes.xml"), "--vehroute-output.exit-times", "true",
            "--statistic-output", str(run_dir / "stats.xml"),
            "--no-step-log", "true", "--no-warnings", "true", "--duration-log.disable", "true"]


def write_meandata(run_dir, detectors):
    """Per-run outputs (paths relative to the run directory): edge data and the side-road queue detectors."""
    a = load_json(CONFIG / "assumptions.json")["simulation"]
    b, e = a["warmup_s"], a["warmup_s"] + a["measure_s"]
    lines = ["<additional>",
             f'  <edgeData id="cars" file="edge_cars.xml" begin="{b}" end="{e}" vTypes="car" excludeEmpty="true"/>',
             f'  <edgeData id="buses" file="edge_buses.xml" begin="{b}" end="{e}" vTypes="bus" excludeEmpty="true"/>']
    for x in detectors:
        lines.append(f'  <laneAreaDetector id="{x["id"]}" lane="{x["lane"]}" pos="0" '
                     f'endPos="{max(0.1, x["len"] - 0.1):.2f}" friendlyPos="true" period="60" file="e2.xml"/>')
    lines.append("</additional>")
    (run_dir / "meandata.add.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")


_OD = {}


def od_cached(q_major, q_minor, q_feed=None):
    """OD flows are computed once on the study network (identical for every scheme)."""
    key = (round(q_major, 6), round(q_minor, 6), None if q_feed is None else round(q_feed, 6))
    if key not in _OD:
        if "net" not in _OD:
            _OD["net"] = network.load(corridor_net.STUDY_NET)
        _OD[key] = demand.od_matrix(_OD["net"], q_major, q_minor, q_feed)
    return _OD[key]


def level_tag(q_major, q_minor, q_feed):
    feed = "rate" if q_feed is None else format(q_feed, "g")
    return f"{q_major:g}_{q_minor:g}_{feed}"


def plans_key():
    """Inputs of the signal plans other than the demand level: code, signal assumptions, network, bus data."""
    import hashlib
    h = hashlib.sha256()
    for p in (Path(signals.__file__), Path(demand.__file__), CONFIG / "assumptions.json",
              corridor_net.scheme_net("baseline"), demand.STOPS_JSON):
        h.update(stable_bytes(p))
    return h.hexdigest()[:10]


def signal_plans(q_major, q_minor, q_feed):
    """Webster plans for this demand level (built once, on the baseline network)."""
    out = BUILD / "signals" / f"{level_tag(q_major, q_minor, q_feed)}_{plans_key()}" / "webster.add.xml"
    if not out.exists():
        signals.webster_programs(corridor_net.scheme_net("baseline"), od_cached(q_major, q_minor, q_feed), out,
                                 out.parent)
    return out


def run(scheme, seed, q_major, q_minor, q_feed=None, run_dir=None, tsp=None, summarise=True):
    sc = load_json(CONFIG / "schemes.json")["schemes"][scheme]
    tsp = sc["tsp"] if tsp is None else tsp
    a = load_json(CONFIG / "assumptions.json")
    run_dir = Path(run_dir or RUNS / f"{scheme}_s{seed}")
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    t_end = a["simulation"]["demand_end_s"]
    ods = od_cached(q_major, q_minor, q_feed)
    plans = signal_plans(q_major, q_minor, q_feed)
    trips = demand.car_trips(ods, seed, t_end)
    buses = demand.bus_vehicles(seed, t_end)
    demand.write_routes(run_dir / "routes.rou.xml", trips, buses)
    write_meandata(run_dir, corridor_info()["detectors"])
    extra = []
    if sc.get("queue_jump"):
        # the queue-jump network has one more signal link at its junction, so it runs its own copy of the plans
        plans = BUILD / "net" / "queue_jump.add.xml"
    args = sumo_args(scheme, run_dir, seed, extra, plans)
    if tsp:
        from . import tsp as tsp_mod
        stats = tsp_mod.run_with_tsp(args, corridor_info(), load_json(CONFIG / "schemes.json")["tsp"],
                                     label=f"{scheme}_{seed}")
    else:
        r = subprocess.run(args, cwd=run_dir, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"sumo failed ({scheme}, seed {seed}): {r.stderr[-3000:]}")
        stats = None
    w0 = a["simulation"]["warmup_s"]
    w1 = w0 + a["simulation"]["measure_s"]
    meta = {"scheme": scheme, "seed": seed, "q_major": q_major, "q_minor": q_minor, "q_feed": q_feed,
            "n_car_trips": len(trips), "n_buses": len(buses), "tsp_stats": stats,
            "window_first_car_index": next((k for k, tr in enumerate(trips) if tr[0] >= w0), len(trips)),
            "bus_corridor_stops": {b["id"]: [x for x in corridor_info()["corridor_stops"] if x in b["stops"]]
                                   for b in buses if w0 <= b["depart"] < w1},
            "planned_car_departs_in_window": [round(t, 2) for t, *_ in trips if w0 <= t < w1]}
    with open(run_dir / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f)
    (run_dir / "routes.rou.xml").unlink(missing_ok=True)
    for name in summary.RAW:  # keep the raw outputs, compressed, so summaries can be recomputed
        p = run_dir / name
        if p.exists():
            with open(p, "rb") as src, gzip.open(p.with_name(name + ".gz"), "wb", compresslevel=6) as dst:
                shutil.copyfileobj(src, dst)
            p.unlink()
    return resummarise(run_dir) if summarise else meta


def resummarise(run_dir):
    run_dir = Path(run_dir)
    meta = json.load(open(run_dir / "meta.json", encoding="utf-8"))
    s = summary.summarise(run_dir, corridor_info(), load_json(CONFIG / "assumptions.json"), meta)
    s.update({k: v for k, v in meta.items() if k not in ("planned_car_departs_in_window", "bus_corridor_stops")})
    with open(run_dir / "summary.json", "w", encoding="utf-8") as f:
        json.dump(s, f)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("scheme")
    ap.add_argument("seed", type=int)
    ap.add_argument("--q-major", type=float, required=True)
    ap.add_argument("--q-minor", type=float, required=True)
    ap.add_argument("--q-feed", type=float, default=None)
    ap.add_argument("--prepare", action="store_true")
    a = ap.parse_args(argv)
    if a.prepare or not (COMMON / "corridor_info.json").exists():
        prepare()
    s = run(a.scheme, a.seed, a.q_major, a.q_minor, a.q_feed)
    print(json.dumps({k: v for k, v in s.items() if k not in ("buses", "calibration", "e2", "car_corridor_tt")},
                     indent=1))
    print("buses on corridor:", len(s["buses"]))


if __name__ == "__main__":
    main()
