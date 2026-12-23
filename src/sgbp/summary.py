"""Reduce one run's SUMO outputs (gzip-compressed in the run directory) to a small JSON summary.

Kept apart from sgbp.sim so that the summary can be recomputed from stored outputs without re-simulating.
"""
import gzip
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

RAW = ("vehroutes.xml", "tripinfo.xml", "stops.xml", "edge_cars.xml", "edge_buses.xml", "e2.xml", "stats.xml")


def _open(path):
    path = Path(path)
    gz = path.with_name(path.name + ".gz")
    if gz.exists():
        return gzip.open(gz, "rb")
    return open(path, "rb")


def exists(path):
    path = Path(path)
    return path.exists() or path.with_name(path.name + ".gz").exists()


def _iter(path, tag):
    with _open(path) as f:
        for _, el in ET.iterparse(f, events=("end",)):
            if el.tag == tag:
                yield el
                el.clear()


def edge_data(path):
    out = {}
    if not exists(path):
        return out
    for el in _iter(path, "edge"):
        out[el.get("id")] = {k: float(el.get(k)) for k in ("speed", "timeLoss", "sampledSeconds", "entered", "left",
                                                              "traveltime") if el.get(k) is not None}
    return out


def link_speed_kmh(pieces, edges, speeds_free):
    """Space-mean speed over the pieces: total length / sum of length/speed (free speed where no car was seen)."""
    tt, L = 0.0, 0.0
    for eid, m in pieces:
        v = edges.get(eid, {}).get("speed")
        if not v or v <= 0:
            v = speeds_free.get(eid)
        if not v:
            return None
        tt += m / v
        L += m
    return 3.6 * L / tt if tt > 0 else None


def teleports(path):
    if not exists(path):
        return None
    for el in _iter(path, "teleports"):
        return {k: int(float(v)) for k, v in el.attrib.items()}
    return None


def car_segment(info, table=None):
    """First corridor edge with four or more lanes, and the last corridor edge on Bendemeer Road
    (outputs/network/corridor_edges.csv); the whole corridor if the table is missing."""
    import csv
    from .paths import OUT
    path = OUT / "network" / "corridor_edges.csv"
    if table is None and path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            table = list(csv.DictReader(f))
    table = [r for r in (table or []) if r["edge"] in set(info["corridor_edges"])]
    if not table or not any(int(r["lanes"]) >= 4 for r in table):
        return info["corridor_edges"][0], info["corridor_edges"][-1]
    start = next(r["edge"] for r in table if int(r["lanes"]) >= 4)
    road = table[0]["name"]  # the corridor's own road (Bendemeer Road)
    end = [r["edge"] for r in table if r["name"] == road][-1]
    return start, end


def summarise(run_dir, info, a, meta=None):
    meta = meta or {}
    route_corridor_stops = {}
    for vid, stops in meta.get("bus_corridor_stops", {}).items():
        route_corridor_stops[vid] = stops
    sim = a["simulation"]
    w0, w1 = sim["warmup_s"], sim["warmup_s"] + sim["measure_s"]
    cstops = info["corridor_stops"]
    cset = set(info["corridor_edges"])
    # stops: arrival/departure of every bus at every corridor stop
    stop_ev = {}
    for el in _iter(run_dir / "stops.xml", "stopinfo"):
        if el.get("busStop") in cstops:
            stop_ev.setdefault(el.get("id"), {})[el.get("busStop")] = (float(el.get("started")),
                                                                          float(el.get("ended")))
    # exit times per edge for buses, and car times over the corridor's four-lane section (from its first edge to
    # the last Bendemeer Road edge before Lavender Street), which through traffic from the flyover also uses
    exits = {}
    car_corr = []
    first_e, last_e = car_segment(info)
    for el in _iter(run_dir / "vehroutes.xml", "vehicle"):
        r = el.find("route")
        if r is None or r.get("exitTimes") is None:
            continue
        eds, ts = r.get("edges").split(), [float(x) for x in r.get("exitTimes").split()]
        vid = el.get("id")
        if vid.startswith("bus_"):
            exits[vid] = {e: t for e, t in zip(eds, ts) if e in cset}
        elif first_e in eds and last_e in eds:
            i, j = eds.index(first_e), eds.index(last_e)
            entry = ts[i - 1] if i > 0 else float(el.get("depart"))
            if j >= i and w0 <= entry < w1:
                car_corr.append(ts[j] - entry)
    # trip-level delay for cars and buses that depart in the measurement window
    trip = {"car": [0, 0.0, 0.0, 0.0], "bus": [0, 0.0, 0.0, 0.0]}
    unfinished = 0
    seen, bus_planned = set(), {}
    for el in _iter(run_dir / "tripinfo.xml", "tripinfo"):
        seen.add(el.get("id"))
        dep = float(el.get("depart")) - float(el.get("departDelay"))  # planned departure time
        if el.get("vType") == "bus":
            bus_planned[el.get("id")] = dep
        if not (w0 <= dep < w1):
            continue
        k = "bus" if el.get("vType") == "bus" else "car"
        t = trip[k]
        t[0] += 1
        t[1] += float(el.get("timeLoss"))
        t[2] += float(el.get("departDelay"))
        t[3] += float(el.get("duration"))
        if float(el.get("arrival", -1)) < 0:
            unfinished += 1
    # corridor buses: every bus whose planned departure lies in the window and that serves >= 2 corridor stops;
    # a bus that missed any planned corridor stop is counted as incomplete and has no row here, even if it reached
    # its last stop (outputs/results/buses_missing_a_stop.csv lists these buses)
    bus_rows, incomplete = [], 0
    for vid in sorted(route_corridor_stops or stop_ev):
        ev = stop_ev.get(vid, {})
        if route_corridor_stops == {} and not (w0 <= bus_planned.get(vid, -1.0) < w1):
            continue
        served = [s for s in cstops if s in ev]
        planned = route_corridor_stops.get(vid, served)
        if len(planned) < 2:
            continue
        if served != planned:
            incomplete += 1
            continue
        t0 = ev[served[0]][1]
        row = {"id": vid, "service": vid.split("_")[1], "first": served[0], "last": served[-1],
               "depart_first": t0, "arrive_last": ev[served[-1]][0],
               "dwell_inner": sum(ev[s][1] - ev[s][0] for s in served[1:-1]),
               "stops": {s: [round(ev[s][0], 1), round(ev[s][1], 1)] for s in served},
               "edge_exit": {e: round(t, 1) for e, t in exits.get(vid, {}).items()}}
        bus_rows.append(row)
    # cars planned in the window that never entered the network (queued at the boundary until the end):
    # each is charged the time from its planned departure to the end of the run, a lower bound on its delay
    i0 = meta.get("window_first_car_index")
    departs = meta.get("planned_car_departs_in_window", [])
    missing = [t for k, t in enumerate(departs) if f"car{i0 + k}" not in seen] if i0 is not None else []
    trip["car_not_inserted"] = [len(missing), float(sum(sim["sim_end_s"] - t for t in missing))]
    cars = edge_data(run_dir / "edge_cars.xml")
    bus_e = edge_data(run_dir / "edge_buses.xml")
    groups = {"corridor_southbound": set(info["corridor_edges"])}
    groups.update({k: set(v) for k, v in info["approach_groups"].items()})
    edge_loss = {g: sum(cars.get(e, {}).get("timeLoss", 0.0) for e in es) for g, es in groups.items()}
    edge_loss["all_edges"] = sum(v.get("timeLoss", 0.0) for v in cars.values())
    free = info["edge_speeds"]
    calib = []
    for c in info["calibration_links"]:
        calib.append({"from_stop": c["from_stop"], "to_stop": c["to_stop"],
                      "sim_kmh": link_speed_kmh(c["pieces"], cars, free)})
    # side-road queues from the detectors
    e2 = approach_queues(run_dir / "e2.xml", info, w0, w1)
    return {"buses": bus_rows, "buses_incomplete": incomplete, "car_corridor_tt": car_corr, "trips": trip,
            "unfinished": unfinished,
            "teleports": teleports(run_dir / "stats.xml"),
            "edge_timeloss_cars": edge_loss, "calibration": calib, "e2": e2,
            "bus_edge_timeloss": {e: bus_e.get(e, {}).get("timeLoss", 0.0) for e in info["corridor_edges"]}}


def approach_queues(path, info, w0, w1):
    """Queue on each side approach per minute: for each chain edge, the longest jam over its lanes, summed along
    the chain. Spillback share = minutes in which the queue fills at least 90% of the chain."""
    if not exists(path):
        return {}
    jam = {}
    for el in _iter(path, "interval"):
        b = float(el.get("begin"))
        if w0 <= b < w1:
            jam.setdefault(el.get("id"), {})[b] = float(el.get("maxJamLengthInMeters"))
    lane_edge = {d["id"]: d["edge"] for d in info["detectors"]}
    per_edge = {}
    for did, series in jam.items():
        e = lane_edge.get(did)
        for b, v in series.items():
            k = (e, b)
            per_edge[k] = max(per_edge.get(k, 0.0), v)
    out = {}
    for ap in info["approaches"]:
        times = sorted({b for (e, b) in per_edge if e in ap["edges"]})
        q = [sum(per_edge.get((e, b), 0.0) for e in ap["edges"]) for b in times]
        if not q:
            continue
        out[ap["id"]] = {"name": ap["name"], "group": ap["group"], "length_m": ap["length_m"],
                         "mean_queue_m": float(np.mean(q)), "p95_queue_m": float(np.percentile(q, 95)),
                         "spillback_share": float(np.mean([x >= 0.9 * ap["length_m"] for x in q]))}
    return out
