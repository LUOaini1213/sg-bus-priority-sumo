"""The whole study, offline, from the committed inputs.

    python -m sgbp                         # all steps
    python -m sgbp --from calibrate        # from a step onwards
    python -m sgbp --only report           # one step

Networked refresh of the inputs (not part of the pipeline): python -m sgbp.monitor fetch,
python -m sgbp.fetch_osm, python -m sgbp.lane_markings.
"""
import argparse
import time

STEPS = ["verify", "corridor", "network", "corridor_net", "buses", "prepare", "calibrate", "evaluate", "figures",
         "report"]


def run_step(name, workers=None):
    if name == "verify":
        from . import monitor
        bad = monitor.verify()
        if bad:
            raise SystemExit(f"monitor inputs do not match the manifest: {bad}")
    elif name == "corridor":
        from . import corridor
        corridor.main()
    elif name == "network":
        from . import network
        network.build_base()
    elif name == "corridor_net":
        from . import corridor_net
        corridor_net.build()
    elif name == "buses":
        from . import buses
        from .paths import BUILD
        buses.build(BUILD / "net" / "study.net.xml")
    elif name == "prepare":
        from . import layout, sim
        sim.prepare()
        layout.main()
    elif name == "calibrate":
        from . import calibrate
        calibrate.main(["--workers", str(workers)] if workers else [])
    elif name == "evaluate":
        from . import evaluate
        evaluate.main(["--workers", str(workers)] if workers else [])
    elif name == "figures":
        from . import figures
        figures.main()
    elif name == "report":
        from . import report
        report.main()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", choices=STEPS)
    ap.add_argument("--only", choices=STEPS)
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args(argv)
    steps = [a.only] if a.only else STEPS[STEPS.index(a.start):] if a.start else STEPS
    for s in steps:
        t = time.time()
        print(f"== {s}", flush=True)
        run_step(s, a.workers)
        print(f"   {s}: {time.time() - t:.0f} s", flush=True)


if __name__ == "__main__":
    main()
