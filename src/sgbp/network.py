"""Step 2a: SUMO network for the study area, from the committed OpenStreetMap extract.

* Signalised mid-block pedestrian crossings (OSM ``crossing=traffic_signals`` more than ``MIDBLOCK_MIN_M`` from a
  junction signal) are re-tagged as signals before netconvert, so that they become traffic lights. Their timing is
  set in sgbp.signals.
* Expressway main carriageways are dropped (their ramps stay as entry/exit roads). Driving is on the left.
* Lane 0 is the kerb lane.

    python -m sgbp.network          # build/net/base.net.xml and outputs/network/*
"""
import gzip
import json
import math
import subprocess
import xml.etree.ElementTree as ET

import pandas as pd

from . import geo
from .paths import BUILD, CONFIG, OSM, OUT, load_json, sumo_bin, write_json

NET_DIR = BUILD / "net"
BASE_NET = NET_DIR / "base.net.xml"
MIDBLOCK_MIN_M = 30.0
MAJOR_HW = {"primary", "secondary", "tertiary", "trunk", "primary_link", "secondary_link", "tertiary_link"}

NETCONVERT_OPTIONS = [
    "--lefthand", "true",
    "--geometry.remove", "true",
    "--roundabouts.guess", "true",
    "--ramps.guess", "true",
    "--junctions.join", "true",
    "--tls.guess-signals", "true",
    "--tls.join", "true",
    "--tls.default-type", "actuated",
    "--tls.cycle.time", "120",
    "--keep-edges.by-vclass", "passenger",
    "--remove-edges.by-type", "highway.motorway",
    "--remove-edges.isolated", "true",
    "--keep-edges.components", "1",
    "--osm.turn-lanes", "true",
    "--no-turnarounds", "true",
    "--output.street-names", "true",
    "--output.original-names", "true",
    "--no-warnings", "true",
]


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def midblock_crossings(root, min_dist=MIDBLOCK_MIN_M):
    """Ids of signalised crossings on major roads that are at least ``min_dist`` metres from any junction signal."""
    nodes = {n.get("id"): n for n in root.iter("node")}
    tags = {nid: {t.get("k"): t.get("v") for t in n.findall("tag")} for nid, n in nodes.items()}
    junction_sig = [(float(nodes[i].get("lat")), float(nodes[i].get("lon")))
                    for i, t in tags.items() if t.get("highway") == "traffic_signals"]
    on_major = set()
    for w in root.iter("way"):
        wt = {t.get("k"): t.get("v") for t in w.findall("tag")}
        if wt.get("highway") in MAJOR_HW:
            on_major.update(nd.get("ref") for nd in w.findall("nd"))
    out = []
    for nid, t in tags.items():
        if t.get("crossing") != "traffic_signals" or t.get("highway") == "traffic_signals" or nid not in on_major:
            continue
        lat, lon = float(nodes[nid].get("lat")), float(nodes[nid].get("lon"))
        d = min((haversine_m(lat, lon, a, b) for a, b in junction_sig), default=float("inf"))
        if d >= min_dist:
            out.append((nid, lat, lon, d))
    return sorted(out)


def prepare_osm(dst):
    with gzip.open(OSM / "study_area.osm.xml.gz") as f:
        tree = ET.parse(f)
    root = tree.getroot()
    mids = midblock_crossings(root)
    ids = {m[0] for m in mids}
    for n in root.iter("node"):
        if n.get("id") in ids:
            ET.SubElement(n, "tag", {"k": "highway", "v": "traffic_signals"}) if not any(
                t.get("k") == "highway" for t in n.findall("tag")) else [
                t.set("v", "traffic_signals") for t in n.findall("tag") if t.get("k") == "highway"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    tree.write(dst, encoding="utf-8", xml_declaration=True)
    return mids


def netconvert(args, cwd=None):
    cmd = [sumo_bin("netconvert")] + list(args)
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"netconvert failed: {r.stderr[-2000:]}")
    return r


def load(path=BASE_NET):
    import sumolib
    return sumolib.net.readNet(str(path), withInternal=False, withPedestrianConnections=False)


def edge_bearing_at(edge, offset):
    shape = edge.getShape()
    run = 0.0
    for a, b in zip(shape, shape[1:]):
        seg = math.hypot(b[0] - a[0], b[1] - a[1])
        if run + seg >= offset:
            return geo.bearing(a, b)
        run += seg
    return geo.bearing(shape[-2], shape[-1])


def map_stop(net, lat, lon, heading, radius=45.0, max_angle=50.0):
    """Edge and position for a bus stop: nearest bus-permitted edge whose direction matches ``heading``."""
    x, y = net.convertLonLat2XY(lon, lat)
    best = None
    for edge, dist in net.getNeighboringEdges(x, y, radius):
        if not edge.allows("bus") or edge.getFunction() == "internal":
            continue
        off, d, brg, _ = geo.project((x, y), edge.getShape())
        if heading is not None and geo.angle_diff(brg, heading) > max_angle:
            continue
        if best is None or d < best[2]:
            best = (edge, off, d)
    if best is None:
        return None
    edge, off, d = best
    scale = edge.getLength() / max(geo.polyline_length(edge.getShape()), 1e-9)
    return {"edge": edge.getID(), "pos": min(max(off * scale, 0.0), edge.getLength()), "dist_m": d,
            "edge_len": edge.getLength(), "name": edge.getName()}


def path_through(net, edge_ids, vclass="bus"):
    """Shortest path visiting the given edges in order."""
    out = []
    for a, b in zip(edge_ids, edge_ids[1:]):
        if a == b:
            continue
        p, _ = net.getShortestPath(net.getEdge(a), net.getEdge(b), vClass=vclass)
        if p is None:
            raise ValueError(f"no path {a} -> {b}")
        ids = [e.getID() for e in p]
        if out and out[-1] == ids[0]:
            ids = ids[1:]
        out.extend(ids)
    if not out:
        out = [edge_ids[0]]
    return out


def summary(net):
    edges = net.getEdges()
    return {
        "edges": len(edges),
        "lanes": sum(e.getLaneNumber() for e in edges),
        "lane_km": round(sum(e.getLength() * e.getLaneNumber() for e in edges) / 1000.0, 3),
        "traffic_lights": len(net.getTrafficLights()),
        "nodes": len(net.getNodes()),
    }


def build_base(write_outputs=True):
    NET_DIR.mkdir(parents=True, exist_ok=True)
    prepared = NET_DIR / "prepared.osm.xml"
    mids = prepare_osm(prepared)
    s, w, n, e = load_json(CONFIG / "study_area.json")["network_boundary_swne"]
    netconvert(["--osm-files", prepared.name, "-o", BASE_NET.name] + NETCONVERT_OPTIONS
               + ["--keep-edges.in-geo-boundary", f"{w},{s},{e},{n}"], cwd=NET_DIR)
    net = load()
    if not write_outputs:
        return net, mids
    out = OUT / "network"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(mids, columns=["osm_node", "lat", "lon", "dist_to_junction_signal_m"]).to_csv(
        out / "midblock_crossings.csv", index=False, float_format="%.6f")
    s = summary(net)
    s["midblock_crossings_retagged"] = len(mids)
    s["netconvert_options"] = NETCONVERT_OPTIONS
    write_json(out / "network_summary.json", s)
    return net, mids


if __name__ == "__main__":
    n, _ = build_base()
    print(json.dumps(summary(n)))
