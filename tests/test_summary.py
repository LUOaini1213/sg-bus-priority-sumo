"""Reduction of SUMO outputs to the run summary, on a hand-written run directory."""
import gzip

import pytest

from sgbp import summary

INFO = {
    "corridor_stops": ["A", "B", "C"],
    "corridor_edges": ["e1", "e2", "e3"],
    "approaches": [{"id": "X", "name": "Side Rd", "group": "side_road", "tls": "t", "edges": ["s1", "s0"],
                    "length_m": 100.0}],
    "detectors": [{"id": "e2_s1_0", "lane": "s1_0", "edge": "s1", "len": 50.0},
                  {"id": "e2_s1_1", "lane": "s1_1", "edge": "s1", "len": 50.0},
                  {"id": "e2_s0_0", "lane": "s0_0", "edge": "s0", "len": 50.0}],
    "approach_groups": {"side_road": ["s1", "s0"]},
    "calibration_links": [{"from_stop": "A", "to_stop": "B", "pieces": [["e1", 100.0], ["e2", 50.0]]},
                          {"from_stop": "B", "to_stop": "C", "pieces": [["e3", 80.0]]}],
    "edge_speeds": {"e1": 10.0, "e2": 10.0, "e3": 16.0},
}
A = {"simulation": {"warmup_s": 100, "measure_s": 1000, "sim_end_s": 2000}}
META = {"bus_corridor_stops": {"bus_1_1_000": ["A", "B", "C"], "bus_2_1_000": ["A", "B", "C"],
                               "bus_3_1_000": ["A", "B", "C"]},
        "window_first_car_index": 0, "planned_car_departs_in_window": [150.0, 200.0, 250.0]}

FILES = {
    "stops.xml": """<stops>
  <stopinfo id="bus_1_1_000" busStop="A" started="150" ended="160"/>
  <stopinfo id="bus_1_1_000" busStop="B" started="300" ended="320"/>
  <stopinfo id="bus_1_1_000" busStop="C" started="500" ended="510"/>
  <stopinfo id="bus_2_1_000" busStop="A" started="400" ended="410"/>
  <stopinfo id="bus_9_1_000" busStop="A" started="1200" ended="1210"/>
  <stopinfo id="bus_9_1_000" busStop="B" started="1300" ended="1310"/>
</stops>""",
    "vehroutes.xml": """<routes>
  <vehicle id="bus_1_1_000" depart="140"><route edges="x e1 e2 e3" exitTimes="145 200 350 520"/></vehicle>
  <vehicle id="car0" depart="150"><route edges="e1 e2 e3" exitTimes="300 400 500"/></vehicle>
  <vehicle id="car1" depart="200"><route edges="e1 e2" exitTimes="320 420"/></vehicle>
</routes>""",
    "tripinfo.xml": """<tripinfos>
  <tripinfo id="bus_1_1_000" depart="140" departDelay="0" arrival="600" duration="460" timeLoss="100" vType="bus"/>
  <tripinfo id="bus_2_1_000" depart="395" departDelay="5" arrival="-1" duration="1600" timeLoss="900" vType="bus"/>
  <tripinfo id="bus_9_1_000" depart="1190" departDelay="0" arrival="1400" duration="210" timeLoss="20" vType="bus"/>
  <tripinfo id="car0" depart="150" departDelay="0" arrival="600" duration="450" timeLoss="60" vType="car"/>
  <tripinfo id="car1" depart="230" departDelay="30" arrival="700" duration="470" timeLoss="40" vType="car"/>
  <tripinfo id="car5" depart="1110" departDelay="20" arrival="1300" duration="190" timeLoss="15" vType="car"/>
  <tripinfo id="car6" depart="1150" departDelay="0" arrival="1300" duration="150" timeLoss="9" vType="car"/>
</tripinfos>""",
    "edge_cars.xml": """<meandata><interval begin="100" end="1100">
  <edge id="e1" speed="5" timeLoss="10" sampledSeconds="50"/>
  <edge id="e2" speed="10" timeLoss="20" sampledSeconds="50"/>
  <edge id="s1" speed="2" timeLoss="300" sampledSeconds="50"/>
</interval></meandata>""",
    "edge_buses.xml": """<meandata><interval begin="100" end="1100">
  <edge id="e1" speed="4" timeLoss="7" sampledSeconds="20"/>
</interval></meandata>""",
    "e2.xml": """<detector>
  <interval begin="100" end="160" id="e2_s1_0" maxJamLengthInMeters="50"/>
  <interval begin="100" end="160" id="e2_s1_1" maxJamLengthInMeters="20"/>
  <interval begin="100" end="160" id="e2_s0_0" maxJamLengthInMeters="45"/>
  <interval begin="160" end="220" id="e2_s1_0" maxJamLengthInMeters="10"/>
  <interval begin="160" end="220" id="e2_s1_1" maxJamLengthInMeters="0"/>
  <interval begin="160" end="220" id="e2_s0_0" maxJamLengthInMeters="0"/>
  <interval begin="40" end="100" id="e2_s1_0" maxJamLengthInMeters="50"/>
</detector>""",
    "stats.xml": """<statistics><teleports total="3" jam="1" yield="1" wrongLane="1"/></statistics>""",
}


@pytest.fixture()
def run_dir(tmp_path):
    for name, text in FILES.items():
        if name == "tripinfo.xml":  # one file compressed, as the runner stores them
            with gzip.open(tmp_path / (name + ".gz"), "wt", encoding="utf-8") as f:
                f.write(text)
        else:
            (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_corridor_bus_time_and_window(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    assert [b["id"] for b in s["buses"]] == ["bus_1_1_000"]
    b = s["buses"][0]
    assert b["depart_first"] == 160 and b["arrive_last"] == 500
    assert b["arrive_last"] - b["depart_first"] == 340
    assert b["dwell_inner"] == 20
    assert b["edge_exit"] == {"e1": 200.0, "e2": 350.0, "e3": 520.0}


def test_incomplete_bus_is_counted_not_dropped(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    # bus 2 stopped only at A; bus 3 never reached the corridor: both planned in the window
    assert s["buses_incomplete"] == 2


def test_trip_delay_uses_planned_departure(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    n, loss, dd, dur = s["trips"]["car"]
    # car5 was planned at 1090 (inside the window) and entered at 1110; car6 is planned after the window
    assert (n, loss, dd, dur) == (3, 115.0, 50.0, 1110.0)
    bn, bloss, bdd, _ = s["trips"]["bus"]
    # bus 9 departs at 1190, outside the 100-1100 window
    assert (bn, bloss, bdd) == (2, 1000.0, 5.0)
    assert s["unfinished"] == 1


def test_cars_never_inserted_get_lower_bound_delay(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    assert s["trips"]["car_not_inserted"] == [1, 2000.0 - 250.0]


def test_corridor_car_time(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    # no corridor table for these edges: the whole corridor, from entering e1 (departure at 150) to leaving e3
    assert s["car_corridor_tt"] == [350.0]


def test_car_segment_is_the_four_lane_section_on_the_corridor_road():
    table = [{"edge": "e1", "lanes": "2", "name": "Main Rd"}, {"edge": "e2", "lanes": "4", "name": "Main Rd"},
             {"edge": "e3", "lanes": "4", "name": "Main Rd"}, {"edge": "e4", "lanes": "3", "name": "Other St"}]
    info = {**INFO, "corridor_edges": ["e1", "e2", "e3", "e4"]}
    import sgbp.summary as sm
    assert sm.car_segment(info, table) == ("e2", "e3")
    assert sm.car_segment(INFO, [{"edge": "zz", "lanes": "4", "name": "Main Rd"}]) == ("e1", "e3")


def test_link_speed_space_mean(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    sp = {(c["from_stop"], c["to_stop"]): c["sim_kmh"] for c in s["calibration"]}
    assert sp[("A", "B")] == pytest.approx(3.6 * 150.0 / (100.0 / 5 + 50.0 / 10))
    # no car on e3: falls back to its speed limit
    assert sp[("B", "C")] == pytest.approx(3.6 * 16.0)


def test_edge_groups_and_teleports(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    assert s["edge_timeloss_cars"]["corridor_southbound"] == 30.0
    assert s["edge_timeloss_cars"]["side_road"] == 300.0
    assert s["edge_timeloss_cars"]["all_edges"] == 330.0
    assert s["teleports"] == {"total": 3, "jam": 1, "yield": 1, "wrongLane": 1}
    assert s["bus_edge_timeloss"]["e1"] == 7.0 and s["bus_edge_timeloss"]["e2"] == 0.0


def test_approach_queue_and_spillback(run_dir):
    s = summary.summarise(run_dir, INFO, A, META)
    q = s["e2"]["X"]
    # minute 1: max over s1 lanes 50 + s0 45 = 95 (>= 90% of 100 m); minute 2: 10; the 40-100 s interval is warm-up
    assert q["mean_queue_m"] == pytest.approx((95 + 10) / 2)
    assert q["spillback_share"] == pytest.approx(0.5)
    assert q["p95_queue_m"] == pytest.approx(10 + 0.95 * 85)
