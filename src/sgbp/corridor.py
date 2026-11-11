"""Step 1: choose one corridor from the link-level bus-priority screen.

The screen ranks single stop-to-stop links. A bus lane or signal scheme acts on a stretch of road, so links are
first joined into corridors and the corridors are ranked, morning by morning.

Rule (config/corridor_rule.json):

1. A corridor is a chain of consecutive screened links that leave stops on the same road (the link's road is
   the road of its first stop). Where a stop has several onward links on that road, the one with the most
   scheduled AM-peak buses is followed. A chain stops at a link that is not in the screen (no speed-band
   coverage) and is at most ``max_km`` long.
2. Score = sum of the links' scheduled bus-hours lost per hour on the combined (multi-morning) screen. From
   every start link the best-scoring chain is kept; corridors are then picked greedily without sharing links,
   giving the top ``top_k``.
3. The same corridors are scored on each morning separately and ranked among themselves.
4. A corridor is stable if it ranks in the top ``stable_rank`` on at least ``stable_min_mornings`` mornings.
   Its length-weighted speed-band match ratio must be at least ``min_match`` (calibration needs coverage).
5. The chosen corridor is the highest-scoring corridor that passes 4.

    python -m sgbp.corridor          # writes outputs/corridor/
"""
import itertools

import numpy as np
import pandas as pd
from scipy.stats import kendalltau

from . import monitor
from .paths import CONFIG, OUT, load_json, write_json


def link_table():
    s = monitor.screen()
    c = monitor.corridor_links()[["from_stop", "to_stop", "from_RoadName", "to_RoadName", "from_Description",
                                  "to_Description", "service_list"]]
    return s.merge(c, on=["from_stop", "to_stop"], how="left", validate="one_to_one")


def successors(links):
    """Index of the onward link on the same road with the most AM-peak buses, for every link that has one."""
    by_start = {}
    for i, (f, road, bph) in enumerate(zip(links.from_stop, links.from_RoadName, links.AM_Peak_bph)):
        by_start.setdefault((f, road), []).append((bph, -i, i))
    succ = {}
    for i, (t, road) in enumerate(zip(links.to_stop, links.from_RoadName)):
        cands = by_start.get((t, road))
        if cands:
            succ[i] = max(cands)[2]  # highest bph; ties go to the earlier (higher-ranked) link
    return succ


def best_chain(start, succ, km, score, max_km):
    """Best-scoring chain (list of positions) beginning at ``start`` with total length <= max_km."""
    path, total = [start], km[start]
    best_score, best_path = score[start], [start]
    j = start
    while j in succ:
        j = succ[j]
        if j in path or total + km[j] > max_km + 1e-9:
            break
        path.append(j)
        total += km[j]
        s = sum(score[p] for p in path)
        if s > best_score:
            best_score, best_path = s, list(path)
    return best_score, best_path


def top_corridors(links, max_km, top_k):
    succ = successors(links)
    km = links.link_km.to_numpy()
    score = links.bus_h_lost_per_h.to_numpy()
    chains = [best_chain(i, succ, km, score, max_km) for i in range(len(links))]
    chains.sort(key=lambda c: (-c[0], c[1][0]))
    used, picked = set(), []
    for sc, path in chains:
        if used.intersection(path):
            continue
        picked.append((sc, path))
        used.update(path)
        if len(picked) == top_k:
            break
    return picked


def daily_scores(links, picked, mornings_df):
    piv = mornings_df.pivot_table(index=["from_stop", "to_stop"], columns="morning", values="bus_h_lost_per_h")
    out = {}
    for m in piv.columns:
        out[m] = [float(sum(piv.loc[(links.from_stop.iat[p], links.to_stop.iat[p]), m] for p in path))
                  for _, path in picked]
    return out


def ranks_desc(values):
    """Rank 1 = largest; ties share the best rank."""
    v = np.asarray(values, dtype=float)
    return [int(1 + np.sum(v > x)) for x in v]


def stable(daily_ranks, stable_rank, min_mornings):
    return sum(r <= stable_rank for r in daily_ranks) >= min_mornings


def choose(table, rule):
    ok = table[(table.stable) & (table.match_ratio_km_weighted >= rule["min_match"])]
    if ok.empty:
        return None
    return ok.sort_values(["score", "corridor_rank"], ascending=[False, True]).iloc[0]


def build(rule=None):
    rule = rule or load_json(CONFIG / "corridor_rule.json")
    links = link_table()
    picked = top_corridors(links, rule["max_km"], rule["top_k"])
    daily = daily_scores(links, picked, monitor.by_morning())
    mornings = sorted(daily)
    rank_by_m = {m: ranks_desc(daily[m]) for m in mornings}
    rows = []
    for k, (sc, path) in enumerate(picked):
        L = links.iloc[path]
        km = float(L.link_km.sum())
        dr = [rank_by_m[m][k] for m in mornings]
        row = {
            "corridor_rank": k + 1,
            "road": L.from_RoadName.iat[0],
            "from_stop_desc": L.from_Description.iat[0],
            "to_stop_desc": L.to_Description.iat[-1],
            "stops": " ".join([L.from_stop.iat[0]] + list(L.to_stop)),
            "links": len(path),
            "km": round(km, 3),
            "score": float(sc),
            "match_ratio_km_weighted": float((L.match_ratio * L.link_km).sum() / km),
            "best_link_screen_rank": int(L.screen_rank.min()),
            "link_screen_ranks": " ".join(str(int(r)) for r in L.screen_rank),
        }
        for m in mornings:
            row[f"score_{m}"] = daily[m][k]
        for m, r in zip(mornings, dr):
            row[f"rank_{m}"] = r
        row["mornings_top_stable_rank"] = sum(r <= rule["stable_rank"] for r in dr)
        row["worst_daily_rank"] = max(dr)
        row["stable"] = stable(dr, rule["stable_rank"], rule["stable_min_mornings"])
        rows.append(row)
    table = pd.DataFrame(rows)
    taus = [kendalltau(table[f"score_{a}"], table[f"score_{b}"]).statistic
            for a, b in itertools.combinations(mornings, 2)]
    chosen = choose(table, rule)
    return links, picked, table, mornings, taus, chosen


def stable_links(links, n_mornings):
    """Link-level context: screen links that were in the daily top 20 on every morning."""
    s = links[links.mornings_in_daily_top20 == n_mornings]
    return s[["screen_rank", "from_stop", "to_stop", "from_RoadName", "from_Description", "to_Description",
              "link_km", "bus_h_lost_per_h", "match_ratio"]]


def main():
    rule = load_json(CONFIG / "corridor_rule.json")
    links, picked, table, mornings, taus, chosen = build(rule)
    out = OUT / "corridor"
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / "corridor_ranking.csv", index=False, float_format="%.6g")
    path = picked[int(chosen.corridor_rank) - 1][1]
    L = links.iloc[path].copy()
    bm = monitor.by_morning()
    piv = bm.pivot_table(index=["from_stop", "to_stop"], columns="morning", values="v_peak").reset_index()
    piv.columns = [c if not str(c).startswith("2026") else f"v_peak_{c}" for c in piv.columns]
    L = L.merge(piv, on=["from_stop", "to_stop"], how="left")
    L.to_csv(out / "chosen_links.csv", index=False, float_format="%.6g")
    sl = stable_links(links, len(mornings))
    sl.to_csv(out / "stable_links_all_mornings.csv", index=False, float_format="%.6g")
    alt = table[table.corridor_rank != chosen.corridor_rank]
    write_json(out / "choice.json", {
        "monitor_repository": monitor.REPO,
        "monitor_commit": monitor.MONITOR_COMMIT,
        "rule": rule,
        "mornings": mornings,
        "n_screen_links": int(len(links)),
        "corridors_ranked": int(len(table)),
        "median_pairwise_kendall_tau_corridor_scores": float(np.median(taus)),
        "min_pairwise_kendall_tau_corridor_scores": float(np.min(taus)),
        "chosen": {
            "corridor_rank": int(chosen.corridor_rank),
            "road": chosen.road,
            "from_stop_desc": chosen.from_stop_desc,
            "to_stop_desc": chosen.to_stop_desc,
            "stops": chosen.stops.split(),
            "links": int(chosen.links),
            "km": float(chosen.km),
            "score_bus_h_lost_per_h": float(chosen.score),
            "match_ratio_km_weighted": float(chosen.match_ratio_km_weighted),
            "daily_ranks": [int(chosen[f"rank_{m}"]) for m in mornings],
            "mornings_in_top_stable_rank": int(chosen.mornings_top_stable_rank),
            "link_screen_ranks": [int(x) for x in chosen.link_screen_ranks.split()],
            "best_link_screen_rank": int(chosen.best_link_screen_rank),
        },
        "alternatives": [
            {"corridor_rank": int(r.corridor_rank), "road": r.road, "from": r.from_stop_desc, "to": r.to_stop_desc,
             "km": float(r.km), "score": float(r.score), "worst_daily_rank": int(r.worst_daily_rank),
             "stable": bool(r.stable), "match_ratio_km_weighted": float(r.match_ratio_km_weighted)}
            for r in alt.itertuples()],
        "link_level_stable_seeds": sl.to_dict(orient="records"),
    })
    print(table[["corridor_rank", "road", "from_stop_desc", "to_stop_desc", "km", "score", "worst_daily_rank",
                 "stable", "match_ratio_km_weighted"]].to_string(index=False))
    print("chosen:", chosen.road, chosen.from_stop_desc, "->", chosen.to_stop_desc)


if __name__ == "__main__":
    main()
