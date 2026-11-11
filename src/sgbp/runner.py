"""Run many (scheme, seed, demand) jobs in parallel worker processes, reusing finished runs whose inputs have not
changed (fingerprint of the scheme network, configuration, stop data and model code)."""
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .paths import BUILD, CONFIG, ROOT, stable_bytes

SRC = ROOT / "src" / "sgbp"


def fingerprint(scheme):
    h = hashlib.sha256()
    files = [BUILD / "net" / f"{scheme}.net.xml", BUILD / "net" / "baseline.net.xml", BUILD / "net" / "stops.json",
             BUILD / "common" / "corridor_info.json",
             BUILD / "common" / "midblock.add.xml", BUILD / "common" / "busstops.add.xml",
             CONFIG / "assumptions.json", CONFIG / "schemes.json"]
    if scheme == "queue_jump":
        files.append(BUILD / "net" / "queue_jump.add.xml")
    code = {"sim.py", "demand.py", "signals.py"}
    if json.load(open(CONFIG / "schemes.json", encoding="utf-8"))["schemes"][scheme]["tsp"]:
        code.add("tsp.py")
    files += sorted(p for p in SRC.glob("*.py") if p.name in code)
    for p in files:
        h.update(p.name.encode())
        h.update(stable_bytes(p))
    return h.hexdigest()[:16]


def summary_fingerprint():
    h = hashlib.sha256((SRC / "summary.py").read_bytes())
    h.update((BUILD / "common" / "corridor_info.json").read_bytes())
    h.update((CONFIG / "assumptions.json").read_bytes())
    return h.hexdigest()[:16]


def _job(job):
    from . import sim
    sim.run(job["scheme"], job["seed"], job["q_major"], job["q_minor"], job.get("q_feed"), run_dir=job["run_dir"],
            summarise=False)
    _stamp(job)
    return _finish(job)


def _stamp(job):
    p = Path(job["run_dir"]) / "meta.json"
    m = json.load(open(p, encoding="utf-8"))
    m["fingerprint"] = job["fingerprint"]
    with open(p, "w", encoding="utf-8") as f:
        json.dump(m, f)


def _finish(job):
    """Summary for a finished run, recomputed from its stored outputs if the summary code has changed."""
    from . import sim
    p = Path(job["run_dir"]) / "summary.json"
    sfp = summary_fingerprint()
    s = json.load(open(p, encoding="utf-8")) if p.exists() else {}
    if s.get("summary_fingerprint") != sfp or s.get("fingerprint") != job["fingerprint"]:
        s = sim.resummarise(job["run_dir"])
        s["summary_fingerprint"] = sfp
        with open(p, "w", encoding="utf-8") as f:
            json.dump(s, f)
    return s


def cached(job):
    """True if the run exists with the same simulation inputs (network, demand, code and parameters)."""
    p = Path(job["run_dir"]) / "meta.json"
    if not p.exists():
        return False
    try:
        m = json.load(open(p, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (m.get("fingerprint") == job["fingerprint"] and m.get("seed") == job["seed"]
            and abs(m.get("q_major", -1) - job["q_major"]) < 1e-9 and abs(m.get("q_minor", -1) - job["q_minor"]) < 1e-9
            and m.get("q_feed") == job.get("q_feed"))


def run_many(jobs, workers=None, force=False, log=None):
    log = log or (lambda m: print(m, flush=True))
    workers = workers or max(1, min(6, (os.cpu_count() or 2) - 2))
    fps = {}
    for j in jobs:
        if j["scheme"] not in fps:
            fps[j["scheme"]] = fingerprint(j["scheme"])
        j["fingerprint"] = fps[j["scheme"]]
    from . import sim
    for level in {(j["q_major"], j["q_minor"], j.get("q_feed")) for j in jobs}:
        sim.signal_plans(*level)  # built here, once, before the workers start
    results, todo = [], []
    for j in jobs:
        if not force and cached(j):
            results.append(_finish(j))
        else:
            todo.append(j)
    log(f"{len(results)} cached, {len(todo)} to run on {workers} workers")
    if todo:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_job, j): j for j in todo}
            for k, f in enumerate(as_completed(futs), 1):
                j = futs[f]
                results.append(f.result())
                msg = f"  [{k}/{len(todo)}] {j['scheme']} seed {j['seed']} q=({j['q_major']}, {j['q_minor']}, {j.get('q_feed')})"
                log(msg)
    return results
