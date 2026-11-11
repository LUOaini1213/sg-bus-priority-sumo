"""Rebuild the networks from the committed OpenStreetMap extract with the pinned SUMO, compare them with the
committed outputs, check the scheme invariants, and run short simulations (baseline and TSP)."""
import json
import subprocess

import pandas as pd
import pytest

from sgbp import buses, corridor_net, network, sim, signals
from sgbp.paths import BUILD, CONFIG, OUT, load_json

pytestmark = pytest.mark.sumo


@pytest.fixture(scope="module")
def built():
    net, mids = network.build_base(write_outputs=False)
    table, rows = corridor_net.build(write_outputs=False)
    buses.build(corridor_net.STUDY_NET, write_outputs=False)
    info = sim.prepare()
    return {"net": net, "mids": mids, "table": table, "rows": rows, "info": info}


def test_network_matches_committed_summary(built):
    s = json.load(open(OUT / "network" / "network_summary.json", encoding="utf-8"))
    now = network.summary(built["net"])
    for k in ("edges", "lanes", "traffic_lights", "nodes"):
        assert now[k] == s[k], k
    assert now["lane_km"] == pytest.approx(s["lane_km"], abs=0.01)
    assert len(built["mids"]) == s["midblock_crossings_retagged"]


def test_left_hand_network_and_kerb_lane(built):
    root_line = open(network.BASE_NET, encoding="utf-8").read(4000)
    assert 'lefthand="true"' in root_line
    net = built["net"]
    e = net.getEdge(built["table"].raw_edge.iloc[5])
    # lane 0 is the kerb lane: on a left-hand network it lies to the left of the edge's direction of travel
    (x0, y0), (x1, y1) = e.getShape()[0], e.getShape()[-1]
    lx, ly = e.getLanes()[0].getShape()[0]
    assert (x1 - x0) * (ly - y0) - (y1 - y0) * (lx - x0) > 0


def test_corridor_table_matches_committed(built):
    committed = pd.read_csv(OUT / "network" / "corridor_edges.csv")
    now = built["table"]
    assert list(now.edge) == list(committed.edge)
    assert (now.length_m.to_numpy() == pytest.approx(committed.length_m.to_numpy(), abs=0.05))
    assert list(now.existing_bus_lane) == list(committed.existing_bus_lane)
    assert list(now.extended_bus_lane) == list(committed.extended_bus_lane)


def test_corridor_runs_through_all_six_stops(built):
    stops = json.load(open(BUILD / "net" / "stops.json", encoding="utf-8"))["stops"]
    edges = set(built["table"].edge)
    for s in built["info"]["corridor_stops"]:
        assert stops[s]["edge"] in edges, s


@pytest.mark.parametrize("scheme", ["no_bus_lane", "baseline", "bus_lane_extended"])
def test_scheme_kerb_lane_permissions(built, scheme):
    net = network.load(corridor_net.scheme_net(scheme))
    t = built["table"]
    col = {"no_bus_lane": None, "baseline": "existing_bus_lane", "bus_lane_extended": "extended_bus_lane"}[scheme]
    corridor = set(t.edge)
    for r in t.itertuples():
        lane0 = net.getEdge(r.edge).getLanes()[0]
        bus_only = col is not None and getattr(r, col)
        assert (not lane0.allows("passenger")) == bool(bus_only), (scheme, r.edge)
        if bus_only:
            assert lane0.allows("bus")
            # a bus-only kerb lane never ends in a left turn: left-turning traffic gets a dashed break first
            assert all(c.getTo().getID() in corridor for c in lane0.getOutgoing()), r.edge
        # general lanes stay open on every corridor edge
        assert any(ln.allows("passenger") for ln in net.getEdge(r.edge).getLanes())


def test_midblock_signals_get_fixed_plans(built):
    text = (BUILD / "common" / "midblock.add.xml").read_text(encoding="utf-8")
    a = load_json(CONFIG / "assumptions.json")["midblock_crossing"]
    assert text.count("<tlLogic") == len(built["info"]["midblock_tls"])
    assert f'duration="{a["vehicle_red_s"]}" state="r' in text
    kinds = [s["kind"] for s in built["info"]["signals"]]
    assert kinds.count("junction") == 2 and "midblock" in kinds


def test_webster_plans_are_fixed_time_with_the_assumed_cycle(built):
    cal = load_json(OUT / "calibration" / "calibration.json")
    p = sim.signal_plans(cal["q_major_veh_per_h_per_lane"], cal["q_minor_veh_per_h_per_lane"], cal["q_feed_veh_per_h"])
    text = p.read_text(encoding="utf-8")
    assert 'type="actuated"' not in text and "C:\\" not in text
    cyc = load_json(CONFIG / "assumptions.json")["signals"]["max_cycle_s"]
    import xml.etree.ElementTree as ET
    for tl in ET.parse(p).getroot().iter("tlLogic"):
        if tl.get("id") in {s["tls"] for s in built["info"]["signals"] if s["kind"] == "junction"}:
            assert sum(float(ph.get("duration")) for ph in tl.iter("phase")) == pytest.approx(cyc, abs=1)


def short_run(tmp_path, scheme, use_tsp):
    cal = load_json(OUT / "calibration" / "calibration.json")
    qa, qi, qf = cal["q_major_veh_per_h_per_lane"], cal["q_minor_veh_per_h_per_lane"], cal["q_feed_veh_per_h"]
    from sgbp import demand
    trips = demand.car_trips(sim.od_cached(qa, qi, qf), 1, 600)
    bus_v = demand.bus_vehicles(1, 600)
    demand.write_routes(tmp_path / "routes.rou.xml", trips, bus_v)
    sim.write_meandata(tmp_path, sim.corridor_info()["detectors"])
    args = sim.sumo_args(scheme, tmp_path, 1, (), sim.signal_plans(qa, qi, qf))
    args[args.index("--end") + 1] = "900"
    if use_tsp:
        from sgbp import tsp
        return tsp.run_with_tsp(args, sim.corridor_info(), load_json(CONFIG / "schemes.json")["tsp"], "test_tsp")
    r = subprocess.run(args, cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return None


def test_short_baseline_simulation_runs(built, tmp_path):
    short_run(tmp_path, "baseline", False)
    stops = (tmp_path / "stops.xml").read_text(encoding="utf-8")
    assert stops.count("<stopinfo") > 20
    assert 'busStop="60179"' in stops


def test_short_tsp_simulation_runs_and_acts(built, tmp_path):
    stats = short_run(tmp_path, "tsp", True)
    assert stats["extensions"] + stats["early_greens"] > 0
