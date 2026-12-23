"""List the corridor buses that per_seed.csv counts in buses_incomplete, and which of their planned stops they missed.

    python scripts/missed_stops.py

Re-runs only the evaluation runs that have such buses (runs already under build/runs/eval are reused) and writes
outputs/results/buses_missing_a_stop.csv. Needs the networks: python -m sgbp --only network, corridor_net, buses, prepare.
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sgbp import evaluate, queue_jump, runner, sim, summary  # noqa: E402
from sgbp.paths import BUILD, OUT, load_json  # noqa: E402

FIELDS = ["scheme", "seed", "bus", "end_to_end", "missed_stops", "reached_last_stop", "first_to_last_s"]


def rows_for(run_dir, cstops):
    ev = {}
    for el in summary._iter(run_dir / "stops.xml", "stopinfo"):
        if el.get("busStop") in cstops:
            ev.setdefault(el.get("id"), {})[el.get("busStop")] = (float(el.get("started")), float(el.get("ended")))
    for bus, planned in sorted(load_json(run_dir / "meta.json")["bus_corridor_stops"].items()):
        e = ev.get(bus, {})
        missed = [s for s in planned if s not in e]
        if len(planned) < 2 or not missed:
            continue
        ends = planned[0] in e and planned[-1] in e
        yield [bus, planned[0] == cstops[0] and planned[-1] == cstops[-1], " ".join(missed), planned[-1] in e,
               f"{e[planned[-1]][0] - e[planned[0]][1]:.1f}" if ends else ""]


def main():
    with open(OUT / "results" / "per_seed.csv", encoding="utf-8", newline="") as f:
        todo = [(r["scheme"], int(r["seed"])) for r in csv.DictReader(f) if int(r["buses_incomplete"])]
    cal = load_json(OUT / "calibration" / "calibration.json")
    q = cal["q_major_veh_per_h_per_lane"], cal["q_minor_veh_per_h_per_lane"], cal["q_feed_veh_per_h"]
    info = sim.corridor_info()
    if not (BUILD / "net" / "queue_jump.add.xml").exists():
        tls = load_json(OUT / "results" / "summary.json")["queue_jump_junction"]["tls"]
        queue_jump.build(tls, info, sim.signal_plans(*q))
    jobs = [j for s, n in todo for j in evaluate.jobs_for([s], [n], *q)]
    runner.run_many(jobs)
    with open(OUT / "results" / "buses_missing_a_stop.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for (s, n), j in zip(todo, jobs):
            w.writerows([s, n, *r] for r in rows_for(Path(j["run_dir"]), info["corridor_stops"]))


if __name__ == "__main__":
    main()
