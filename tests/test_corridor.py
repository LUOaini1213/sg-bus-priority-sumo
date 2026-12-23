"""Corridor choice rule: chaining links into corridors, scoring, morning-by-morning ranks, stability, choice."""
import json

import pandas as pd
import pytest

from sgbp import corridor
from sgbp.paths import CONFIG, OUT


def links_df(rows):
    cols = ["from_stop", "to_stop", "from_RoadName", "AM_Peak_bph", "link_km", "bus_h_lost_per_h"]
    return pd.DataFrame(rows, columns=cols)


def test_successor_follows_same_road_with_most_buses():
    df = links_df([
        ("A", "B", "R1", 50, 0.5, 0.3),
        ("B", "C", "R1", 20, 0.5, 0.2),   # same road, fewer buses
        ("B", "D", "R1", 60, 0.5, 0.1),   # same road, most buses -> successor
        ("B", "E", "R2", 99, 0.5, 0.9),   # other road: ignored
    ])
    succ = corridor.successors(df)
    assert succ[0] == 2
    assert 3 not in succ.values()


def test_best_chain_respects_length_and_takes_best_prefix():
    km = [0.6, 0.6, 0.6, 0.6]
    score = [0.5, 0.4, -0.3, 0.9]
    succ = {0: 1, 1: 2, 2: 3}
    s, p = corridor.best_chain(0, succ, km, score, max_km=1.8)
    assert p == [0, 1] and s == pytest.approx(0.9)       # adding the negative link does not pay at 1.8 km
    s, p = corridor.best_chain(0, succ, km, score, max_km=2.4)
    assert p == [0, 1, 2, 3] and s == pytest.approx(1.5)  # the long chain pays once the last link fits
    s, p = corridor.best_chain(0, succ, km, score, max_km=0.5)
    assert p == [0]                                        # a single link longer than max_km still starts


def test_best_chain_stops_on_loops():
    s, p = corridor.best_chain(0, {0: 1, 1: 0}, [0.3, 0.3], [0.2, 0.2], max_km=5)
    assert p == [0, 1]


def test_top_corridors_do_not_share_links():
    df = links_df([
        ("A", "B", "R1", 50, 0.5, 0.6),
        ("B", "C", "R1", 50, 0.5, 0.5),
        ("C", "D", "R1", 50, 0.5, 0.4),
        ("X", "Y", "R2", 50, 0.5, 0.45),
    ])
    picked = corridor.top_corridors(df, max_km=1.0, top_k=3)
    used = [i for _, p in picked for i in p]
    assert len(used) == len(set(used))
    assert picked[0][1] == [0, 1] and picked[0][0] == pytest.approx(1.1)
    assert [p for _, p in picked][1:] == [[3], [2]]


def test_ranks_desc_ties_share_best_rank():
    assert corridor.ranks_desc([3.0, 5.0, 5.0, 1.0]) == [3, 1, 1, 4]


def test_stable_rule():
    assert corridor.stable([1, 2, 3, 1, 9, 2], stable_rank=3, min_mornings=5)
    assert not corridor.stable([1, 4, 3, 1, 9, 2], stable_rank=3, min_mornings=5)


def test_choose_needs_stability_and_match():
    t = pd.DataFrame({"corridor_rank": [1, 2, 3], "score": [3.0, 2.0, 1.0], "stable": [True, True, True],
                      "match_ratio_km_weighted": [0.6, 0.8, 0.9]})
    rule = {"min_match": 0.75}
    assert corridor.choose(t, rule).corridor_rank == 2
    t.loc[1, "stable"] = False
    assert corridor.choose(t, rule).corridor_rank == 3
    t["stable"] = False
    assert corridor.choose(t, rule) is None


def test_committed_choice_reproduces_from_committed_monitor_data():
    """Re-run the rule on the committed monitor extract and compare with outputs/corridor/choice.json."""
    rule = json.load(open(CONFIG / "corridor_rule.json", encoding="utf-8"))
    links, picked, table, mornings, taus, chosen = corridor.build(rule)
    saved = json.load(open(OUT / "corridor" / "choice.json", encoding="utf-8"))
    assert saved["chosen"]["stops"] == chosen.stops.split()
    assert saved["chosen"]["score_bus_h_lost_per_h"] == pytest.approx(float(chosen.score))
    assert saved["chosen"]["daily_ranks"] == [int(chosen[f"rank_{m}"]) for m in mornings]
    assert saved["mornings"] == mornings and len(mornings) == 6
    assert saved["rule"] == rule
    ranking = pd.read_csv(OUT / "corridor" / "corridor_ranking.csv")
    assert list(ranking.road) == list(table.road)
    # the chosen corridor passes the rule it was chosen by
    assert saved["chosen"]["match_ratio_km_weighted"] >= rule["min_match"]
    assert saved["chosen"]["mornings_in_top_stable_rank"] >= rule["stable_min_mornings"]
    better = table[table.score > chosen.score]
    assert all((~better.stable) | (better.match_ratio_km_weighted < rule["min_match"]))
