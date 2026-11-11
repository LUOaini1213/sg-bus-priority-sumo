"""Step 2c: general-traffic and bus demand for one seed.

No traffic counts are public for these roads, so general traffic is a synthetic origin-destination pattern between
the network's boundary roads, scaled by two rates (veh/h per lane) that are calibrated to the observed AM speed
bands (sgbp.calibrate). The same seed gives exactly the same vehicles, departure times, speed factors, bus
departures and dwell times in every scheme (common random numbers).
"""
import json
import math
from xml.sax.saxutils import quoteattr

import numpy as np

from .paths import BUILD, CONFIG, load_json

STOPS_JSON = BUILD / "net" / "stops.json"


def edge_class(edge, classes):
    t = edge.getType()
    for k, types in classes.items():
        if t in types:
            return k
    return "local"


def fringe_edges(net):
    """Entry edges (no upstream road except the opposite direction) and exit edges (no onward road)."""
    entries, exits = [], []
    for e in net.getEdges():
        if not e.allows("passenger"):
            continue
        fn, tn = e.getFromNode(), e.getToNode()
        inc = [x for x in fn.getIncoming() if x.allows("passenger") and x.getFromNode() is not tn]
        out = [x for x in tn.getOutgoing() if x.allows("passenger") and x.getToNode() is not fn]
        if not inc:
            entries.append(e)
        if not out:
            exits.append(e)
    return entries, exits


def class_rate(cls, q_major, q_minor, local_factor):
    return {"major": q_major, "minor": q_minor, "local": local_factor * q_minor}[cls]


def reachable(edge, vclass="passenger"):
    """Edges reachable from ``edge`` through connections that allow ``vclass`` (breadth-first)."""
    seen, todo = {edge.getID()}, [edge]
    while todo:
        cur = todo.pop()
        for nxt, conns in cur.getOutgoing().items():
            if nxt.getID() in seen or not nxt.allows(vclass):
                continue
            if not any(c.getFromLane().allows(vclass) and c.getToLane().allows(vclass) for c in conns):
                continue
            seen.add(nxt.getID())
            todo.append(nxt)
    return seen


def od_matrix(net, q_major, q_minor, q_feed=None, cfg=None):
    """Hourly OD flows between fringe edges: entry flow = lanes x rate; destinations by exit lanes x rate.

    The corridor's main upstream feed (the entries named cfg["corridor_feed"]["name"]) gets q_feed veh/h in total,
    split by lanes, instead of the per-lane rate, when q_feed is given."""
    cfg = cfg or load_json(CONFIG / "assumptions.json")["demand"]
    classes, lf, dmin = cfg["class_of_entry"], cfg["local_factor_of_minor"], cfg["min_od_distance_m"]
    entries, exits = fringe_edges(net)
    feed_name = cfg.get("corridor_feed", {}).get("name")
    feed = [i for i in entries if feed_name and i.getName() == feed_name]
    feed_lanes = sum(i.getLaneNumber() for i in feed)
    ods = []
    for i in entries:
        if q_feed is not None and i in feed:
            fi = q_feed * i.getLaneNumber() / feed_lanes
        else:
            fi = i.getLaneNumber() * class_rate(edge_class(i, classes), q_major, q_minor, lf)
        xi, yi = i.getFromNode().getCoord()
        reach = reachable(i)
        cands = []
        for j in exits:
            if j.getToNode() is i.getFromNode():
                continue
            xj, yj = j.getToNode().getCoord()
            if math.hypot(xj - xi, yj - yi) < dmin:
                continue
            if j.getID() not in reach:
                continue
            cands.append((j, j.getLaneNumber() * class_rate(edge_class(j, classes), q_major, q_minor, lf)))
        tot = sum(w for _, w in cands)
        for j, w in cands:
            if tot > 0 and fi * w / tot > 0:
                ods.append((i.getID(), j.getID(), fi * w / tot))
    return ods


def car_trips(ods, seed, t_end, cfg=None):
    a = cfg or load_json(CONFIG / "assumptions.json")["car"]
    rng = np.random.default_rng(seed)
    trips = []
    for k, (o, d, q) in enumerate(ods):
        n = rng.poisson(q * t_end / 3600.0)
        for t in rng.uniform(0, t_end, n):
            sf = max(0.6, rng.normal(a["speed_factor_mean"], a["speed_factor_sd"]))
            trips.append((float(t), o, d, float(sf)))
    trips.sort()
    return trips


def bus_departures(bph, rng, t_end, jitter_sd_frac):
    h = 3600.0 / bph
    phase = rng.uniform(0, h)
    k_max = int(math.ceil(t_end / h)) + 1
    times = phase + h * np.arange(k_max) + rng.normal(0, jitter_sd_frac * h, k_max)
    return sorted(float(t) for t in times if 0 <= t < t_end)


def bus_vehicles(seed, t_end, stops_data=None, cfg=None):
    """Bus vehicles with departure times and per-stop dwell times for one seed."""
    a = cfg or load_json(CONFIG / "assumptions.json")["bus"]
    d = stops_data or json.load(open(STOPS_JSON, encoding="utf-8"))
    rng = np.random.default_rng(10_000 + seed)
    served_bph = {}
    for s in d["services"]:
        for st in s["stops"]:
            served_bph[st] = served_bph.get(st, 0.0) + s["bph"]
    per_bus = {st: d["boardings_per_hour"][st] / served_bph[st]
               for st in served_bph if st in d["boardings_per_hour"] and served_bph[st] > 0}
    fallback = float(np.median(list(per_bus.values()))) if per_bus else 3.0
    vehicles = []
    for s in sorted(d["services"], key=lambda s: (s["service"], s["direction"])):
        for k, t in enumerate(bus_departures(s["bph"], rng, t_end, a["headway_jitter_sd_frac"])):
            dwell = [a["dwell_dead_time_s"] + a["dwell_per_boarding_s"] * rng.poisson(per_bus.get(st, fallback))
                     for st in s["stops"]]
            vehicles.append({"id": f'bus_{s["service"]}_{s["direction"]}_{k:03d}', "service": s["service"],
                             "direction": s["direction"], "depart": t, "route": f'r_{s["service"]}_{s["direction"]}',
                             "stops": s["stops"], "dwell": [round(x, 1) for x in dwell]})
    vehicles.sort(key=lambda v: (v["depart"], v["id"]))
    return vehicles


def write_routes(path, trips, buses, stops_data=None, cfg=None):
    a = cfg or load_json(CONFIG / "assumptions.json")
    d = stops_data or json.load(open(STOPS_JSON, encoding="utf-8"))
    bv, cv = a["bus"]["vtype"], a["car"]["vtype"]
    out = ['<routes>',
           f'  <vType id="bus" vClass="bus" length="{bv["length"]}" accel="{bv["accel"]}" decel="{bv["decel"]}" '
           f'maxSpeed="{bv["maxSpeed"]}" speedDev="0"/>',
           f'  <vType id="car" vClass="passenger" length="{cv["length"]}" accel="{cv["accel"]}" '
           f'decel="{cv["decel"]}" sigma="{cv["sigma"]}" speedDev="0"/>']
    for s in d["services"]:
        out.append(f'  <route id="r_{s["service"]}_{s["direction"]}" edges="{" ".join(s["edges"])}"/>')
    items = [(t, "c", (t, o, dd, sf, n)) for n, (t, o, dd, sf) in enumerate(trips)]
    items += [(b["depart"], "b", b) for b in buses]
    items.sort(key=lambda x: (x[0], x[1]))
    for t, kind, obj in items:
        if kind == "c":
            t, o, dd, sf, n = obj
            out.append(f'  <trip id="car{n}" type="car" depart="{t:.2f}" from="{o}" to="{dd}" departLane="best" '
                       f'departSpeed="max" speedFactor="{sf:.3f}"/>')
        else:
            b = obj
            out.append(f'  <vehicle id="{b["id"]}" type="bus" depart="{b["depart"]:.2f}" route="{b["route"]}" '
                       f'departLane="best">')
            for st, dw in zip(b["stops"], b["dwell"]):
                out.append(f'    <stop busStop="{st}" duration="{dw}"/>')
            out.append('  </vehicle>')
    out.append('</routes>')
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def write_bus_stops(path, stops_data=None, length=30.0):
    d = stops_data or json.load(open(STOPS_JSON, encoding="utf-8"))
    out = ["<additional>"]
    for sid, m in sorted(d["stops"].items()):
        end = min(m["edge_len"], max(m["pos"] + length / 2, min(length, m["edge_len"])))
        start = max(0.0, end - length)
        out.append(f'  <busStop id="{sid}" lane="{m["edge"]}_0" startPos="{start:.2f}" endPos="{end:.2f}" '
                   f'friendlyPos="true" name={quoteattr(m["desc"])}/>')
    out.append("</additional>")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
