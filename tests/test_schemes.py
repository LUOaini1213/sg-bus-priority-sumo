"""Scheme configuration invariants and the pure parts of the scheme builders."""
import json

import pandas as pd
import pytest

from sgbp import corridor_net, queue_jump
from sgbp.paths import CONFIG, OUT


def test_scheme_config():
    cfg = json.load(open(CONFIG / "schemes.json", encoding="utf-8"))
    s = cfg["schemes"]
    assert s["baseline"]["role"] == "baseline"
    assert {v["bus_lane"] for v in s.values()} <= {"none", "existing", "extended"}
    assert sum(v["role"] == "baseline" for v in s.values()) == 1
    # every scheme differs from the baseline in exactly what its label says
    assert s["bus_lane_extended"] == {**s["baseline"], "bus_lane": "extended", "label": s["bus_lane_extended"]["label"],
                                      "role": "scheme"}
    assert s["tsp"]["tsp"] and not s["baseline"]["tsp"] and s["tsp"]["bus_lane"] == "existing"
    assert s["queue_jump"]["queue_jump"] and not s["queue_jump"]["tsp"]
    t = cfg["tsp"]
    assert t["max_extension_s"] > 0 and t["min_green_s"] > 0 and t["detect_m"] > 0
    assert cfg["queue_jump"]["head_start_s"] > 0
    assert cfg["extended_bus_lane"]["min_lanes"] >= 3  # at least two general lanes always remain


def test_merge_intervals():
    iv = corridor_net.merge_intervals([(0, 10), (12, 30), (50, 55), (60, 100), (200, 205)], gap=5, min_len=10)
    assert iv == [(0, 30), (50, 100)]  # gaps of 2 m and 5 m bridged; the lone 5 m stub dropped


def test_split_points_and_pieces():
    row = {"edge": "E", "length_m": 200.0, "existing": [(3.0, 80.0)], "extended": [(0.0, 170.0)]}
    pts = corridor_net.split_points(row, min_piece=5.0)
    assert pts == [80.0, 170.0]  # 3.0 is within 5 m of the start
    pcs = corridor_net.pieces(row)
    assert [p[0] for p in pcs] == ["E_s0", "E_s1", "E_s2"]
    assert pcs[0][1:] == (0.0, 80.0) and pcs[-1][1:] == (170.0, 200.0)
    assert corridor_net.split_points({**row, "existing": [(78.0, 81.0)], "extended": []}) == [78.0]


def test_bus_only_pieces_per_mode():
    rows = [{"edge": "E", "length_m": 200.0, "existing": [(0.0, 80.0)], "extended": [(0.0, 170.0)]},
            {"edge": "F", "length_m": 50.0, "existing": [], "extended": []}]
    assert corridor_net.bus_only_edges(rows, "none") == []
    assert corridor_net.bus_only_edges(rows, "existing") == ["E_s0"]
    assert corridor_net.bus_only_edges(rows, "extended") == ["E_s0", "E_s1"]


def test_committed_scheme_lengths_are_consistent():
    t = pd.read_csv(OUT / "network" / "corridor_edges.csv")
    s = json.load(open(OUT / "network" / "corridor_bus_lane.json", encoding="utf-8"))
    assert t.length_m[t.existing_bus_lane].sum() == pytest.approx(s["existing_bus_lane_m"], abs=0.1)
    assert t.length_m[t.extended_bus_lane].sum() == pytest.approx(s["extended_bus_lane_m"], abs=0.1)
    assert (t.extended_bus_lane | ~t.existing_bus_lane).all()  # the extension keeps every existing stretch
    assert (t.lanes[t.extended_bus_lane] >= 4).all()
    assert abs(t.end_m.max() - s["corridor_length_m"]) < 0.5
    assert (t.start_m.iloc[1:].to_numpy() == pytest.approx(t.end_m.iloc[:-1].to_numpy(), abs=0.05))


def test_insert_head_start_before_southbound_green():
    phases = [(30, "GGrrr", None, None), (3, "yyrrr", None, None), (40, "rrGGG", None, None),
              (3, "rryyy", None, None)]
    new, at = queue_jump.insert_head_start(phases, through=[3, 4], kerb=[2], head_start_s=6)
    assert at == 2
    assert new[2] == (6, "rrGrr", 6, 6)
    assert new[:2] == phases[:2] and new[3:] == phases[2:]
    assert sum(p[0] for p in new) == sum(p[0] for p in phases) + 6


def test_insert_head_start_needs_a_southbound_green():
    with pytest.raises(ValueError):
        queue_jump.insert_head_start([(30, "GGrr", None, None), (3, "yyrr", None, None)], [2, 3], [2], 6)


def test_evaluation_constants_match_the_code():
    from sgbp import evaluate, sim
    e = json.load(open(CONFIG / "evaluation.json", encoding="utf-8"))
    assert evaluate.APPROACH_WINDOW_M == e["approach_window_m"]
    assert sim.APPROACH_M == e["side_approach_m"]
    import inspect
    from sgbp import summary
    assert f'x >= {e["spillback_fill_share"]} * ap["length_m"]' in inspect.getsource(summary.approach_queues)


def test_remap_carries_states_and_new_bus_link_yields():
    old = {("a_0", "x_0"): 0, ("a_1", "y_0"): 1, ("b_0", "z_0"): 2}
    new = {("a_0", "x_0"): 0, ("a_0", "y_0"): 1, ("a_1", "y_0"): 2, ("b_0", "z_0"): 3}  # bus-only link inserted at 1
    phases = [(30.0, "GGr"), (3.0, "yyr"), (40.0, "rrG")]
    out = queue_jump.remap(phases, old, new, default_from=1)
    assert out == [(30.0, "GgGr"), (3.0, "yyyr"), (40.0, "rrrG")]


def test_enforce_min_green_keeps_the_cycle():
    from sgbp import signals
    d = signals.enforce_min_green([13, 3, 5, 3, 93, 3], main=[0, 4], min_green=20)
    assert d[0] == 20 and d[4] == 86 and sum(d) == 120
    assert d[1:4] == [3, 5, 3]  # yellow and the protected-turn phase untouched
    # nothing to do when every main phase already has the minimum
    assert signals.enforce_min_green([30, 3, 60, 3], main=[0, 2], min_green=20) == [30, 3, 60, 3]
    # not enough surplus: main phases get the minimum and the cycle grows
    d = signals.enforce_min_green([10, 3, 22, 3], main=[0, 2], min_green=20)
    assert d == [20, 3, 20, 3]


def test_enforce_min_green_takes_time_in_proportion_to_surplus():
    from sgbp import signals
    d = signals.enforce_min_green([10, 3, 50, 3, 70, 3], main=[0, 2, 4], min_green=20)
    assert d[0] == 20
    assert d[2] == pytest.approx(50 - 10 * 30 / 80, abs=0.06) and d[4] == pytest.approx(70 - 10 * 50 / 80, abs=0.06)
    assert sum(d) == pytest.approx(139.0, abs=0.1)


def test_enforce_min_green_raises_a_phase_just_below_the_minimum():
    from sgbp import signals
    d = signals.enforce_min_green([17, 3, 97, 3], main=[0, 2], min_green=20)
    assert d == [20, 3, 94, 3]
