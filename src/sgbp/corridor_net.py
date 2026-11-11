"""Step 3a: the corridor in the network, its existing bus lane, and the scheme networks.

1. The southbound corridor is the bus path through the six corridor stops on the base network.
2. LTA's lane markings are projected onto each corridor edge. Continuous yellow bus-lane lines (code L) give the
   stretches that are bus-only in the AM peak; dashed breaks (A1) stay open to all traffic.
3. Corridor edges are split wherever any scheme changes the kerb lane, so that every scheme shares one set of
   edge ids (build/net/study.net.xml). Scheme networks then differ only in kerb-lane permissions.

    python -m sgbp.corridor_net
"""
import json
import math

import pandas as pd

from . import buses, geo, network
from .paths import BUILD, CONFIG, DATA, OUT, load_json, write_json

NET_DIR = BUILD / "net"
STUDY_NET = NET_DIR / "study.net.xml"
SPLIT_SEP = "_s"


def scheme_net(name):
    return NET_DIR / f"{name}.net.xml"


def load_markings(net):
    feats = json.load(open(DATA / "lta" / "bus_lane_markings.geojson", encoding="utf-8"))["features"]
    out = []
    for f in feats:
        g = f["geometry"]
        lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        for line in lines:
            out.append((f["properties"]["TYP_CD"], [net.convertLonLat2XY(p[0], p[1]) for p in line]))
    return out


def marking_intervals(shape, markings, codes, lateral_m, angle_deg, kerb_side=1):
    """Intervals (offsets along ``shape``) covered by markings of ``codes`` on the kerb side of the edge."""
    out = []
    for code, line in markings:
        if code not in codes:
            continue
        for a, b in zip(line, line[1:]):
            pa, pb = geo.project(a, shape), geo.project(b, shape)
            if max(pa[1], pb[1]) > lateral_m:
                continue
            if pa[3] != kerb_side and pb[3] != kerb_side:
                continue
            seg = geo.bearing(a, b)
            if min(geo.angle_diff(seg, pa[2]), geo.angle_diff((seg + 180) % 360, pa[2])) > angle_deg:
                continue
            lo, hi = sorted((pa[0], pb[0]))
            if hi > lo:
                out.append((lo, hi))
    return out


def merge_intervals(intervals, gap, min_len):
    merged = []
    for a, b in sorted(intervals):
        if merged and a - merged[-1][1] <= gap:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged if b - a >= min_len]


def corridor_edges(net, stops, corridor_stops):
    return network.path_through(net, [stops[s]["edge"] for s in corridor_stops])


def left_turn_at_end(edge, corridor_next):
    """True if the kerb lane of ``edge`` connects to an edge other than the next corridor edge."""
    lane0 = edge.getLanes()[0]
    return any(c.getTo().getID() != corridor_next for c in lane0.getOutgoing())


def plan(net, path, markings, cfg):
    """Per raw corridor edge: length, lanes, existing bus-lane intervals and extended-scheme intervals."""
    mk, ext = cfg["markings"], cfg["extended_bus_lane"]
    rows, cum = [], 0.0
    started = False
    for i, eid in enumerate(path):
        e = net.getEdge(eid)
        shape = e.getShape()
        scale = e.getLength() / max(geo.polyline_length(shape), 1e-9)
        L = e.getLength()
        lanes = e.getLaneNumber()
        raw = marking_intervals(shape, markings, {"L"}, mk["lateral_tolerance_m"], mk["angle_tolerance_deg"])
        existing = merge_intervals([(a * scale, b * scale) for a, b in raw], mk["merge_gap_m"], mk["min_interval_m"])
        brk_raw = marking_intervals(shape, markings, {"A1"}, mk["lateral_tolerance_m"], mk["angle_tolerance_deg"])
        if lanes >= ext["min_lanes"]:
            started = True
        nxt = path[i + 1] if i + 1 < len(path) else None
        is_last_before_end = e.getToNode().getType().startswith("traffic_light") and nxt is not None and \
            net.getEdge(nxt).getName() != e.getName()
        extended = []
        if started and lanes >= ext["min_lanes"] and not _past_end(rows):
            end = L
            if nxt is not None and left_turn_at_end(e, nxt):
                end = max(0.0, L - ext["break_before_left_turn_m"])
            if end > mk["min_interval_m"] or (end > 0 and end == L):
                extended = [(0.0, end)]
        rows.append({"edge": eid, "name": e.getName(), "lanes": lanes, "length_m": L, "cum_start_m": cum,
                     "existing": existing, "breaks_A1_m": geo.interval_overlap(
                         [(a * scale, b * scale) for a, b in brk_raw], 0, L),
                     "extended": extended, "ends_corridor_bus_lane": is_last_before_end})
        cum += L
    return rows


def _past_end(rows):
    return any(r["ends_corridor_bus_lane"] for r in rows)


def split_points(row, min_piece=5.0):
    """Split positions for an edge: interval ends, dropping any within ``min_piece`` m of an edge end or of
    the previous split (so no sub-edge is shorter than ``min_piece``)."""
    cand = sorted({round(p, 1) for a, b in row["existing"] + row["extended"] for p in (a, b)})
    pts = []
    for p in cand:
        if p <= min_piece or p >= row["length_m"] - min_piece:
            continue
        if pts and p - pts[-1] < min_piece:
            continue
        pts.append(p)
    return pts


def write_split_patch(rows, path):
    lines = ["<edges>"]
    for r in rows:
        pts = split_points(r)
        if not pts:
            continue
        lines.append(f'  <edge id="{r["edge"]}">')
        for k, p in enumerate(pts):
            lines.append(f'    <split pos="{p}" id="{r["edge"]}_n{k}" idBefore="{r["edge"]}{SPLIT_SEP}{k}" '
                         f'idAfter="{r["edge"]}{SPLIT_SEP}{k + 1}"/>')
        lines.append("  </edge>")
    lines.append("</edges>")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def pieces(row):
    """Sub-edges after splitting: (id, start, end) in the raw edge's length coordinates."""
    pts = split_points(row)
    bounds = [0.0] + pts + [row["length_m"]]
    if not pts:
        return [(row["edge"], 0.0, row["length_m"])]
    return [(f'{row["edge"]}{SPLIT_SEP}{k}', bounds[k], bounds[k + 1]) for k in range(len(bounds) - 1)]


def covered(intervals, a, b):
    mid = 0.5 * (a + b)
    return any(lo - 1e-6 <= mid <= hi + 1e-6 for lo, hi in intervals)


def bus_only_edges(rows, mode):
    if mode == "none":
        return []
    out = []
    for r in rows:
        ivs = r["existing"] if mode == "existing" else r["existing"] + r["extended"]
        for pid, a, b in pieces(r):
            if covered(ivs, a, b):
                out.append(pid)
    return out


def write_permission_patch(edge_ids, path):
    lines = ["<edges>"]
    for eid in edge_ids:
        lines.append(f'  <edge id="{eid}"><lane index="0" allow="bus"/></edge>')
    lines.append("</edges>")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def corridor_table(rows):
    out = []
    for r in rows:
        for pid, a, b in pieces(r):
            out.append({"edge": pid, "raw_edge": r["edge"], "name": r["name"], "lanes": r["lanes"],
                        "start_m": round(r["cum_start_m"] + a, 2), "end_m": round(r["cum_start_m"] + b, 2),
                        "length_m": round(b - a, 2),
                        "existing_bus_lane": covered(r["existing"], a, b),
                        "extended_bus_lane": covered(r["existing"] + r["extended"], a, b)})
    return pd.DataFrame(out)


def build(write_outputs=True):
    """Build the study network and the scheme networks under build/net; write outputs/network/* unless asked not
    to (the tests rebuild the networks and compare them with the committed outputs)."""
    cfg = load_json(CONFIG / "schemes.json")
    choice = load_json(OUT / "corridor" / "choice.json")
    cstops = choice["chosen"]["stops"]
    base = network.load()
    pre_stops = NET_DIR / "stops_base.json"
    buses.build(network.BASE_NET, pre_stops, write_outputs=False)
    stops = json.load(open(pre_stops, encoding="utf-8"))["stops"]
    path = corridor_edges(base, stops, cstops)
    rows = plan(base, path, load_markings(base), cfg)
    patch = NET_DIR / "corridor_splits.edg.xml"
    write_split_patch(rows, patch)
    network.netconvert(["-s", network.BASE_NET.name, "-e", patch.name, "-o", STUDY_NET.name,
                        "--no-warnings", "true"], cwd=NET_DIR)
    table = corridor_table(rows)
    study = network.load(STUDY_NET)
    missing = [e for e in table.edge if not study.hasEdge(e)]
    if missing:
        raise RuntimeError(f"split edges missing in study net: {missing}")
    for name, spec in cfg["schemes"].items():
        ids = bus_only_edges(rows, spec["bus_lane"])
        p = NET_DIR / f"{name}.perm.edg.xml"
        write_permission_patch(ids, p)
        network.netconvert(["-s", STUDY_NET.name, "-e", p.name, "-o", scheme_net(name).name,
                            "--no-warnings", "true"], cwd=NET_DIR)
    if not write_outputs:
        return table, rows
    out = OUT / "network"
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / "corridor_edges.csv", index=False)
    ex = table[table.existing_bus_lane]
    xt = table[table.extended_bus_lane]
    write_json(out / "corridor_bus_lane.json", {
        "corridor_length_m": round(float(table.end_m.max()), 1),
        "corridor_edges": int(len(table)),
        "existing_bus_lane_m": round(float(ex.length_m.sum()), 1),
        "existing_bus_lane_stretches": _stretches(table, "existing_bus_lane"),
        "existing_dashed_breaks_A1_m": round(sum(r["breaks_A1_m"] for r in rows), 1),
        "extended_bus_lane_m": round(float(xt.length_m.sum()), 1),
        "extended_bus_lane_stretches": _stretches(table, "extended_bus_lane"),
        "markings_source": "data/lta/bus_lane_markings.geojson (LTA Lane Marking, data.gov.sg)",
    })
    return table, rows


def _stretches(table, col):
    out, cur = [], None
    for r in table.itertuples():
        if getattr(r, col):
            if cur and abs(cur[1] - r.start_m) < 0.5:
                cur[1] = r.end_m
            else:
                if cur:
                    out.append(cur)
                cur = [r.start_m, r.end_m]
    if cur:
        out.append(cur)
    return [[round(a, 1), round(b, 1)] for a, b in out]


if __name__ == "__main__":
    t, _ = build()
    print(t.to_string(index=False))
    print(json.dumps(load_json(OUT / "network" / "corridor_bus_lane.json"), indent=1))
