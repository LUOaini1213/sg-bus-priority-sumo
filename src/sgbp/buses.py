"""Step 2b: bus services, frequencies and stops for the study area, from the monitor repository's committed data.

* Stop sequences: DataMall Bus Routes as committed upstream (pulled 2026-04-22).
* AM-peak buses per hour per service and direction are not committed upstream, only their sums per link
  (corridor_links.csv, built from the September 2026 network). They are recovered by non-negative least squares
  over all links nationally, and the fit is reported for the links inside the study area.
* AM-peak boardings per stop: tap-ins per weekday x the 07-09 h share (stop_profile_2026-08.csv).

    python -m sgbp.buses            # after sgbp.corridor_net; writes outputs/buses/* and build/net/stops.json
"""
import json
import math

import numpy as np
import pandas as pd
from scipy.optimize import lsq_linear
from scipy.sparse import csr_matrix

from . import geo, monitor, network
from .paths import BUILD, CONFIG, OUT, load_json, write_json

STOPS_JSON = BUILD / "net" / "stops.json"


def stop_table():
    """Latitude, longitude, road and description of every stop that appears in corridor_links."""
    c = monitor.corridor_links()
    a = c[["from_stop", "from_Latitude", "from_Longitude", "from_RoadName", "from_Description"]]
    a.columns = ["stop", "lat", "lon", "road", "desc"]
    b = c[["to_stop", "to_Latitude", "to_Longitude", "to_RoadName", "to_Description"]]
    b.columns = a.columns
    return pd.concat([a, b]).drop_duplicates("stop").set_index("stop")


def route_pairs(routes):
    r = routes.sort_values(["ServiceNo", "Direction", "StopSequence"]).copy()
    r["next_stop"] = r.groupby(["ServiceNo", "Direction"]).BusStopCode.shift(-1)
    return r.dropna(subset=["next_stop"])


def design_matrix(links, routes):
    """Rows: corridor links whose every listed service maps to exactly one direction in the route file."""
    pairs = route_pairs(routes)
    pmap = {}
    for s, d, a, b in zip(pairs.ServiceNo, pairs.Direction, pairs.BusStopCode, pairs.next_stop):
        pmap.setdefault((a, b), set()).add((s, int(d)))
    rows, keep = [], []
    for i, (a, b, lst) in enumerate(zip(links.from_stop, links.to_stop, links.service_list)):
        sd = pmap.get((a, b), set())
        cols = []
        for s in str(lst).split():
            dirs = sorted(d for (ss, d) in sd if ss == s)
            if len(dirs) != 1:
                cols = None
                break
            cols.append((s, dirs[0]))
        if cols:
            rows.append(cols)
            keep.append(i)
    keys = sorted({k for cols in rows for k in cols})
    ix = {k: j for j, k in enumerate(keys)}
    data, ri, ci = [], [], []
    for r, cols in enumerate(rows):
        for k in cols:
            data.append(1.0)
            ri.append(r)
            ci.append(ix[k])
    A = csr_matrix((data, (ri, ci)), shape=(len(rows), len(keys)))
    return A, keys, keep


def service_frequencies(links=None, routes=None):
    links = monitor.corridor_links() if links is None else links
    routes = monitor.bus_routes() if routes is None else routes
    A, keys, keep = design_matrix(links, routes)
    y = links.AM_Peak_bph.to_numpy()[keep]
    sol = lsq_linear(A, y, bounds=(0, np.inf), lsmr_tol="auto", max_iter=20000)
    freq = pd.DataFrame(keys, columns=["ServiceNo", "Direction"])
    freq["am_peak_bph"] = sol.x
    fitted = links.iloc[keep][["from_stop", "to_stop", "service_list", "AM_Peak_bph"]].copy()
    fitted["model_bph"] = A @ sol.x
    return freq, fitted


def area_runs(routes, stops, bbox):
    """For each service-direction, the longest run of consecutive stops inside the bbox (at least two stops)."""
    s, w, n, e = bbox
    inside = {k for k, r in stops.iterrows() if s <= r.lat <= n and w <= r.lon <= e}
    out = []
    for (svc, d), g in routes.sort_values("StopSequence").groupby(["ServiceNo", "Direction"]):
        seq = list(g.BusStopCode)
        best, cur = [], []
        for st in seq:
            if st in inside:
                cur.append(st)
                if len(cur) > len(best):
                    best = list(cur)
            else:
                cur = []
        if len(best) >= 2:
            out.append({"ServiceNo": svc, "Direction": int(d), "stops": best})
    return out


def stop_headings(runs, stops):
    """Direction of travel at each stop (bearing to the next stop, or from the previous one at the end)."""
    lat0 = stops.lat.mean()
    kx = 111320.0 * math.cos(math.radians(lat0))

    def xy(st):
        r = stops.loc[st]
        return ((r.lon - 103.86) * kx, (r.lat - lat0) * 110574.0)

    vec = {}
    for run in runs:
        st = run["stops"]
        for i, s in enumerate(st):
            a = st[i - 1] if i > 0 else s
            b = st[i + 1] if i + 1 < len(st) else s
            brg = math.radians(geo.bearing(xy(a), xy(b)))
            vx, vy = vec.get(s, (0.0, 0.0))
            vec[s] = (vx + math.sin(brg), vy + math.cos(brg))  # circular mean over all runs through the stop
    return {s: math.degrees(math.atan2(vx, vy)) % 360.0 for s, (vx, vy) in vec.items()}


def boardings_per_hour(profile, stops_used):
    p = profile.set_index("stop")
    out = {}
    for s in stops_used:
        if s in p.index:
            out[s] = float(p.loc[s, "weekday_tap_in_per_day"] * p.loc[s, "am_peak_share"] / 2.0)
    return out


def path_check(net, services, mapped, routes, tol_ratio=1.5, tol_m=100.0):
    """Compare the modelled path between consecutive stops with the DataMall route distance."""
    checked, flagged = 0, []
    for s in services:
        g = routes[(routes.ServiceNo == s["service"]) & (routes.Direction == s["direction"])]
        g = g.drop_duplicates("BusStopCode").set_index("BusStopCode")
        for a, b in zip(s["stops"], s["stops"][1:]):
            ea, eb = mapped[a]["edge"], mapped[b]["edge"]
            if ea == eb:
                length = mapped[b]["pos"] - mapped[a]["pos"]
            else:
                p, _ = net.getShortestPath(net.getEdge(ea), net.getEdge(eb), vClass="bus")
                length = sum(e.getLength() for e in p) - mapped[a]["pos"] - (net.getEdge(eb).getLength() - mapped[b]["pos"])
            if a not in g.index or b not in g.index:
                continue
            dm = (g.loc[b, "Distance"] - g.loc[a, "Distance"]) * 1000.0
            checked += 1
            if length > tol_ratio * dm + tol_m or length < dm / tol_ratio - tol_m:
                flagged.append({"service": s["service"], "from": a, "to": b, "model_m": round(length, 1),
                                "datamall_m": round(dm, 1)})
    return checked, flagged


def build(net_path=None, stops_json=None, write_outputs=True):
    study = load_json(CONFIG / "study_area.json")
    choice = load_json(OUT / "corridor" / "choice.json")
    net = network.load(net_path) if net_path else network.load()
    stops_json = stops_json or STOPS_JSON
    stops = stop_table()
    routes = monitor.bus_routes()
    freq, fitted = service_frequencies(routes=routes)
    runs = area_runs(routes, stops, study["bbox_swne"])
    heads = stop_headings(runs, stops)
    used = sorted({s for r in runs for s in r["stops"]})
    mapped = {}
    for s in used:
        r = stops.loc[s]
        m = network.map_stop(net, r.lat, r.lon, heads.get(s))
        if m:
            m.update({"lat": float(r.lat), "lon": float(r.lon), "desc": r.desc, "road": r.road,
                      "heading": heads.get(s)})
            mapped[s] = m
    fq = {(a, b): v for a, b, v in zip(freq.ServiceNo, freq.Direction, freq.am_peak_bph)}
    services = []
    for run in runs:
        st = [s for s in run["stops"] if s in mapped]
        bph = fq.get((run["ServiceNo"], run["Direction"]), 0.0)
        if len(st) < 2 or bph <= 0.05:
            continue
        try:
            edges = network.path_through(net, [mapped[s]["edge"] for s in st])
        except ValueError:
            continue
        services.append({"service": run["ServiceNo"], "direction": run["Direction"], "bph": float(bph),
                         "stops": st, "edges": edges})
    prof = monitor.stop_profile()
    board = boardings_per_hour(prof, used)
    corridor_stops = choice["chosen"]["stops"]
    stops_json.parent.mkdir(parents=True, exist_ok=True)
    with open(stops_json, "w", encoding="utf-8") as f:
        json.dump({"stops": mapped, "services": services, "boardings_per_hour": board}, f, indent=1)
    if not write_outputs:
        return services, mapped

    out = OUT / "buses"
    out.mkdir(parents=True, exist_ok=True)
    svc = pd.DataFrame([{k: v for k, v in s.items() if k != "edges"} for s in services])
    svc["stops"] = svc.stops.map(" ".join)
    svc["serves_corridor_stops"] = [sum(x in corridor_stops for x in s["stops"]) for s in services]
    svc.sort_values(["serves_corridor_stops", "bph"], ascending=False).to_csv(
        out / "services_modelled.csv", index=False, float_format="%.4f")
    # frequency fit on the corridor links and on every link inside the study area
    bbox = study["bbox_swne"]
    inside = set(s for s in stops.index if bbox[0] <= stops.loc[s, "lat"] <= bbox[2]
                 and bbox[1] <= stops.loc[s, "lon"] <= bbox[3])
    fa = fitted[fitted.from_stop.isin(inside) & fitted.to_stop.isin(inside)].copy()
    fa["abs_err_bph"] = (fa.model_bph - fa.AM_Peak_bph).abs()
    fa.to_csv(out / "frequency_fit_study_area.csv", index=False, float_format="%.4f")
    pairs = list(zip(corridor_stops, corridor_stops[1:]))
    model_on_corridor = []
    for a, b in pairs:
        tot = sum(s["bph"] for s in services
                  if a in s["stops"] and b in s["stops"] and s["stops"].index(b) == s["stops"].index(a) + 1)
        tgt = fitted[(fitted.from_stop == a) & (fitted.to_stop == b)]
        model_on_corridor.append({"from_stop": a, "to_stop": b, "modelled_bph": tot,
                                  "monitor_bph": float(monitor.corridor_links().set_index(
                                      ["from_stop", "to_stop"]).loc[(a, b), "AM_Peak_bph"]),
                                  "in_fit": bool(len(tgt))})
    unmapped = sorted(set(used) - set(mapped))
    checked, flagged = path_check(net, services, mapped, routes)
    write_json(out / "bus_summary.json", {
        "route_file": "data/reference/busroutes_20260422.csv.gz (monitor repo, pulled 2026-04-22)",
        "frequency_fit": {
            "links_in_fit_national": int(len(fitted)),
            "service_directions": int(len(freq)),
            "median_abs_err_bph_national": float((fitted.model_bph - fitted.AM_Peak_bph).abs().median()),
            "links_in_study_area": int(len(fa)),
            "max_abs_err_bph_study_area": float(fa.abs_err_bph.max()) if len(fa) else None,
            "median_abs_err_bph_study_area": float(fa.abs_err_bph.median()) if len(fa) else None,
        },
        "services_modelled": len(services),
        "stops_mapped": len(mapped),
        "stops_unmapped": unmapped,
        "corridor_bph": model_on_corridor,
        "path_segments_checked": checked,
        "path_segments_flagged": flagged,
        "median_stop_to_edge_m": float(np.median([m["dist_m"] for m in mapped.values()])),
        "max_stop_to_edge_m": float(np.max([m["dist_m"] for m in mapped.values()])),
    })
    return services, mapped


if __name__ == "__main__":
    sv, mp = build(BUILD / "net" / "study.net.xml")
    print(f"{len(sv)} services, {len(mp)} stops mapped")
    print(json.dumps(load_json(OUT / "buses" / "bus_summary.json"), indent=1)[:2500])
