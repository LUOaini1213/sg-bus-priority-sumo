"""Signal control assumptions (no LTA timing plans are public).

* Junction signals: fixed-time plans on the phases netconvert builds from OSM turn lanes, with cycle length and
  green splits from Webster's method for the modelled demand (SUMO's tlsCycleAdaptation.py; parameters in
  config/assumptions.json). LTA's GLIDE system adjusts green time to demand and coordinates corridors; this is a
  demand-responsive stand-in, not GLIDE's algorithm, and offsets are not coordinated.
* Signalised mid-block pedestrian crossings: fixed time, assumed to be called every cycle in the AM peak
  (config/assumptions.json: cycle, vehicle red).
"""
import re

import pandas as pd

from .paths import BUILD, CONFIG, OUT, load_json

BUSSTOPS = BUILD / "common" / "busstops.add.xml"


def midblock_osm_ids():
    p = OUT / "network" / "midblock_crossings.csv"
    return set(pd.read_csv(p, dtype={"osm_node": str}).osm_node)


def tls_node_tokens(tls_id):
    return set(re.split(r"[_#]", tls_id))


def midblock_tls(net, osm_ids=None):
    """Traffic lights that control only signalised mid-block crossings (no junction)."""
    osm_ids = midblock_osm_ids() if osm_ids is None else osm_ids
    out = []
    for tl in net.getTrafficLights():
        toks = tls_node_tokens(tl.getID())
        nodes = {c[0].getEdge().getToNode().getID() for c in tl.getConnections()}
        node_toks = set().union(*(tls_node_tokens(n) for n in nodes)) if nodes else set()
        ids = (toks | node_toks) & osm_ids
        # a mid-block light passes traffic straight on: every controlled link keeps the road name
        straight = all(c[0].getEdge().getName() == c[1].getEdge().getName() for c in tl.getConnections())
        if ids and straight:
            out.append(tl.getID())
    return sorted(out)


def n_links(tl):
    return 1 + max(c[2] for c in tl.getConnections())


def midblock_program_xml(tl_id, links, cycle, red, yellow):
    green = cycle - red - yellow
    return (f'  <tlLogic id="{tl_id}" type="static" programID="midblock" offset="0">\n'
            f'    <phase duration="{green}" state="{"G" * links}"/>\n'
            f'    <phase duration="{yellow}" state="{"y" * links}"/>\n'
            f'    <phase duration="{red}" state="{"r" * links}"/>\n'
            f'  </tlLogic>\n')


def write_midblock_programs(net, path):
    a = load_json(CONFIG / "assumptions.json")["midblock_crossing"]
    ids = midblock_tls(net)
    body = "".join(midblock_program_xml(t, n_links(net.getTLS(t)), a["cycle_s"], a["vehicle_red_s"],
                                        a["yellow_s"]) for t in ids)
    path.write_text("<additional>\n" + body + "</additional>\n", encoding="utf-8")
    return ids


def cross_street(net, tls_id, corridor_name="Bendemeer Road"):
    """Names of the roads a junction signal controls, other than the corridor road."""
    names = sorted({c[0].getEdge().getName() for c in net.getTLS(tls_id).getConnections()} - {corridor_name, ""})
    return " / ".join(names) if names else "signal"


def corridor_signals(net, corridor_edges):
    """Signals met by the southbound corridor, in order, with the link indices of its through movements."""
    out = []
    ids = list(corridor_edges)
    pos = 0.0
    for i, eid in enumerate(ids):
        e = net.getEdge(eid)
        pos += e.getLength()
        nxt = ids[i + 1] if i + 1 < len(ids) else None
        if nxt is None:
            break
        tls_links = {}
        for lane in e.getLanes():
            for c in lane.getOutgoing():
                if c.getTo().getID() == nxt and c.getTLSID():
                    tls_links.setdefault(c.getTLSID(), []).append((lane.getIndex(), c.getTLLinkIndex()))
        for tl_id, links in tls_links.items():
            out.append({"tls": tl_id, "edge": eid, "stop_line_m": round(pos, 2),
                        "through_links": sorted(li for _, li in links),
                        "kerb_through_links": sorted(li for ln, li in links if ln == 0)})
    return out


def webster_programs(net_path, ods, out_path, workdir, seed=0):
    """Fixed-time plans for every junction signal from Webster's method (SUMO tools/tlsCycleAdaptation.py),
    using one seed's demand routed by duarouter and the hour from the end of the warm-up. Mid-block crossings are
    skipped (their plans come from write_midblock_programs)."""
    import subprocess
    import sys

    from . import demand, network as network_mod
    from .paths import sumo_bin, sumo_home

    a = load_json(CONFIG / "assumptions.json")
    sig = a["signals"]
    workdir.mkdir(parents=True, exist_ok=True)
    t_end = a["simulation"]["demand_end_s"]
    trips = demand.car_trips(ods, seed, t_end)
    buses = demand.bus_vehicles(seed, t_end)
    demand.write_routes(workdir / "trips.rou.xml", trips, buses)
    r = subprocess.run([sumo_bin("duarouter"), "-n", str(net_path), "-r", str(workdir / "trips.rou.xml"),
                        "-a", str(BUSSTOPS), "-o", str(workdir / "routed.rou.xml"), "--ignore-errors", "true",
                        "--no-warnings", "true", "--no-step-log", "true"], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-2000:])
    net = network_mod.load(net_path)
    skip = ",".join(midblock_tls(net))
    tool = sumo_home() / "tools" / "tlsCycleAdaptation.py"
    env = {**__import__("os").environ, "SUMO_HOME": str(sumo_home())}
    cmd = [sys.executable, str(tool), "-n", str(net_path), "-r", str(workdir / "routed.rou.xml"),
           "-o", str(out_path), "-b", str(a["simulation"]["warmup_s"]), "-p", "webster", "--skip", skip,
           "-y", str(sig["yellow_s"]), "-a", str(sig["all_red_s"]), "-l", str(sig["lost_time_s"]),
           "-g", str(sig["min_green_s"]), "--min-cycle", str(sig["min_cycle_s"]),
           "--max-cycle", str(sig["max_cycle_s"]), "-R", "-H", str(sig["saturation_headway_s"]), "--sorted"]
    raw = workdir / "webster_raw.add.xml"
    cmd[cmd.index("-o") + 1] = str(raw)
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-2000:])
    import sumolib
    full = sumolib.net.readNet(str(net_path), withPrograms=True, withInternal=False)
    main = {tl.getID(): main_phases(tl) for tl in full.getTrafficLights()}
    out_path.write_text(fixed_time(raw.read_text(encoding="utf-8"), main, sig["min_main_green_s"]), encoding="utf-8")
    return out_path


MAIN_PHASE_S = 15.0  # a phase netconvert built at 15 s or more is a main phase; shorter ones are protected turns


def main_phases(tl):
    """Indices of the main green phases in netconvert's program for a traffic light."""
    prog = next(iter(tl.getPrograms().values()))
    return [i for i, ph in enumerate(prog.getPhases())
            if ph.duration >= MAIN_PHASE_S and ("G" in ph.state or "g" in ph.state)]


def enforce_min_green(durations, main, min_green):
    """Raise every main phase to at least min_green, taking the time from the other main phases in proportion to
    their surplus over min_green, so the cycle length is unchanged (when there is enough surplus)."""
    d = [float(x) for x in durations]
    short = [i for i in main if d[i] < min_green]
    if not short:
        return d
    deficit = sum(min_green - d[i] for i in short)
    donors = [i for i in main if d[i] > min_green]
    surplus = sum(d[i] - min_green for i in donors)
    take = min(deficit, surplus)
    for i in donors:
        d[i] -= take * (d[i] - min_green) / surplus
    for i in short:
        d[i] = float(min_green)
    return [round(x, 1) for x in d]


def fixed_time(xml_text, main=None, min_green=0.0):
    """Mark the computed plans as fixed-time programs (the tool copies the network's program type), apply the
    minimum green on main phases, and drop the tool's header comment, which records local file paths."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text.encode("utf-8"))
    out = ["<additional>"]
    for tl in root.iter("tlLogic"):
        phases = [(float(ph.get("duration")), ph.get("state")) for ph in tl.iter("phase")]
        durs = enforce_min_green([p[0] for p in phases], (main or {}).get(tl.get("id"), []), min_green)
        out.append(f'  <tlLogic id="{tl.get("id")}" type="static" programID="{tl.get("programID")}" '
                   f'offset="{tl.get("offset", "0")}">')
        for d, (_, st) in zip(durs, phases):
            out.append(f'    <phase duration="{d:g}" state="{st}"/>')
        out.append("  </tlLogic>")
    out.append("</additional>")
    return "\n".join(out) + "\n"
