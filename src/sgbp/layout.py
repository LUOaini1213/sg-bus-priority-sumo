"""Corridor layout facts for the design notes: where each stop sits relative to the next signal stop line.

    python -m sgbp.layout          # after sgbp.sim prepare; writes outputs/network/corridor_stops_signals.csv
"""
import json

import pandas as pd

from . import corridor_net, network
from .paths import BUILD, OUT


def stops_and_signals(net, info, stops):
    pos, run = {}, 0.0
    for e in info["corridor_edges"]:
        pos[e] = run
        run += net.getEdge(e).getLength()
    ends = sorted((pos[s["edge"]] + net.getEdge(s["edge"]).getLength(), s["name"], s["kind"]) for s in info["signals"])
    rows = []
    for st in info["corridor_stops"]:
        at = pos[stops[st]["edge"]] + stops[st]["pos"]
        nxt = next(((p, n, k) for p, n, k in ends if p >= at), None)
        rows.append({"stop": st, "name": stops[st]["desc"], "chainage_m": round(at, 1),
                     "next_signal": nxt[1] if nxt else "", "next_signal_kind": nxt[2] if nxt else "",
                     "distance_to_next_stop_line_m": round(nxt[0] - at, 1) if nxt else None})
    return pd.DataFrame(rows)


def main():
    net = network.load(corridor_net.STUDY_NET)
    info = json.load(open(BUILD / "common" / "corridor_info.json", encoding="utf-8"))
    stops = json.load(open(BUILD / "net" / "stops.json", encoding="utf-8"))["stops"]
    df = stops_and_signals(net, info, stops)
    (OUT / "network").mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "network" / "corridor_stops_signals.csv", index=False)
    return df


if __name__ == "__main__":
    print(main().to_string(index=False))
