"""Mutation test of the test suite: break one thing at a time and check that a test fails.

    python scripts/mutate.py [file]     # writes outputs/qa/mutation.json (or outputs/qa/<file>)

First the unmodified suite must pass. Each mutant must still compile (py_compile); a mutant that does not compile
is reported as invalid, not as killed. The fast suite (pytest -m "not sumo") is run against each mutant.
"""
import json
import py_compile
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "sgbp"

MUTANTS = [
    # metrics
    ("metrics.py", "np.percentile(v, 90)", "np.percentile(v, 80)", "P90 computed as P80"),
    ("metrics.py", '"sd": float(v.std(ddof=1)) if v.size > 1 else 0.0', '"sd": float(v.std(ddof=0)) if v.size > 1 else 0.0',
     "population instead of sample SD"),
    ("metrics.py", "a_by_seed[s] - b_by_seed[s]", "b_by_seed[s] - a_by_seed[s]", "paired difference sign flipped"),
    ("metrics.py", "float(stats.t.ppf(0.5 + conf / 2, n - 1))", "1.96", "normal instead of t quantile"),
    ("metrics.py", "seeds = sorted(set(a_by_seed) & set(b_by_seed))", "seeds = sorted(set(a_by_seed))",
     "pairs seeds the baseline does not have"),
    ("metrics.py", '"hi": m + t * se, "share_lower": float(np.mean(d < 0))}',
     '"hi": m + t * se, "share_lower": float(np.mean(d <= 0))}', "ties counted as gains"),
    ("metrics.py", 'd["lo"] > 0 or d["hi"] < 0', 'd["lo"] > 0 and d["hi"] < 0', "CI-excludes-zero logic"),
    ("metrics.py", "return bus_delay_veh_h * bus_occ + car_delay_veh_h * car_occ",
     "return bus_delay_veh_h * car_occ + car_delay_veh_h * bus_occ", "occupancies swapped"),
    ("metrics.py", "return -d_car_veh_h * car_occ / d_bus_veh_h", "return d_car_veh_h * car_occ / d_bus_veh_h",
     "break-even sign"),
    ("metrics.py", '"bias": float(np.mean(e)) if e.size else float("nan")}',
     '"bias": float(np.mean(np.abs(e))) if e.size else float("nan")}', "bias as MAE"),
    ("metrics.py", "np.mean((s >= lo) & (s <= hi))", "np.mean((s >= lo) | (s <= hi))", "daily-range test"),
    # corridor rule
    ("corridor.py", "succ[i] = max(cands)[2]", "succ[i] = min(cands)[2]", "successor with fewest buses"),
    ("corridor.py", "total + km[j] > max_km + 1e-9", "total + km[j] > max_km + 1.0", "corridor length cap"),
    ("corridor.py", "if used.intersection(path):", "if False:", "overlapping corridors allowed"),
    ("corridor.py", "return [int(1 + np.sum(v > x)) for x in v]", "return [int(np.sum(v >= x)) for x in v]",
     "rank ties"),
    ("corridor.py", "return sum(r <= stable_rank for r in daily_ranks) >= min_mornings",
     "return sum(r < stable_rank for r in daily_ranks) >= min_mornings", "stability threshold"),
    ("corridor.py", 'table.match_ratio_km_weighted >= rule["min_match"]', "table.match_ratio_km_weighted >= 0",
     "speed-band coverage gate dropped"),
    # run summary
    ("summary.py", 'dep = float(el.get("depart")) - float(el.get("departDelay"))', 'dep = float(el.get("depart"))',
     "window by actual instead of planned departure"),
    ("summary.py", "            incomplete += 1\n            continue", "            incomplete += 1",
     "incomplete buses kept"),
    ("summary.py", 'for s in served[1:-1])', 'for s in served[:-1])', "first-stop dwell counted"),
    ("summary.py", "tt += m / v", "tt += m * v", "link speed arithmetic"),
    ("summary.py", "per_edge[k] = max(per_edge.get(k, 0.0), v)", "per_edge[k] = per_edge.get(k, 0.0) + v",
     "queue summed over lanes"),
    ("summary.py", 'x >= 0.9 * ap["length_m"]', 'x >= ap["length_m"]', "spillback threshold"),
    ("summary.py", 'float(sum(sim["sim_end_s"] - t for t in missing))', 'float(sum(0.0 for t in missing))',
     "never-inserted cars charged nothing"),
    # evaluation
    ("evaluate.py", "car_delay = (car_loss + car_dd + not_ins_s) / 3600.0", "car_delay = (car_loss + car_dd) / 3600.0",
     "never-inserted cars left out of car delay"),
    ("evaluate.py", '- free - dwell_on.get(e, 0.0)', '- free', "dwell not subtracted from bus delay"),
    ("evaluate.py", "d = metrics.paired_diff(s[k].dropna().to_dict(), b[k].dropna().to_dict())",
     "d = metrics.paired_diff(b[k].dropna().to_dict(), s[k].dropna().to_dict())", "scheme and baseline swapped"),
    ("evaluate.py", "lo = max(P - APPROACH_WINDOW_M, prev)", "lo = P - APPROACH_WINDOW_M",
     "delay window reaches past the previous signal"),
    ("evaluate.py", 'def junction_delay(results, info, stops_data, scheme="baseline"):',
     'def junction_delay(results, info, stops_data, scheme="tsp"):', "junction delay from the wrong scheme"),
    ("evaluate.py", "if any(b < a for a, b in zip(times, times[1:])):", "if False:", "loop buses kept in edge delays"),
    # demand
    ("demand.py", "rng = np.random.default_rng(seed)", "rng = np.random.default_rng()", "car demand not seeded"),
    ("demand.py", 'a["dwell_per_boarding_s"] * rng.poisson(per_bus.get(st, fallback))',
     'a["dwell_per_boarding_s"] * per_bus.get(st, fallback)', "dwell without Poisson boardings"),
    ("demand.py", "times = phase + h * np.arange(k_max)", "times = h * np.arange(k_max)", "bus departures not phased"),
    ("demand.py", "served_bph[st] = served_bph.get(st, 0.0) + s[\"bph\"]", "served_bph[st] = s[\"bph\"]",
     "boardings not shared between services"),
    # buses
    ("buses.py", "if len(dirs) != 1:", "if len(dirs) < 1:", "ambiguous directions used"),
    ("buses.py", "vec[s] = (vx + math.sin(brg), vy + math.cos(brg))", "vec[s] = (math.sin(brg), math.cos(brg))",
     "heading from the last run only"),
    # monitor inputs
    ("monitor.py", 'b"blob %d\\0" % len(content)', 'b"blob %d " % len(content)', "git blob header"),
    ("monitor.py", 'if meta["csv_sha256"] != screen_sha:', "if False:", "screen metadata hash not checked"),
    # scheme builders
    ("corridor_net.py", "if merged and a - merged[-1][1] <= gap:", "if merged and a - merged[-1][1] < gap:",
     "marking gap merge"),
    ("corridor_net.py", "if pts and p - pts[-1] < min_piece:", "if pts and p - pts[-1] < 0:", "tiny split pieces"),
    ("corridor_net.py", "return any(lo - 1e-6 <= mid <= hi + 1e-6 for lo, hi in intervals)",
     "return any(lo - 1e-6 <= a <= hi + 1e-6 for lo, hi in intervals)", "coverage by piece start"),
    ("queue_jump.py", 'hs = "".join("G" if k in kerb else "r" for k in range(len(st)))',
     'hs = "".join("G" if k in kerb else "y" for k in range(len(st)))', "head start not all-red for others"),
    ("queue_jump.py", "return phases[:i] + [(head_start_s, hs, head_start_s, head_start_s)] + phases[i:], i",
     "return phases[:i + 1] + [(head_start_s, hs, head_start_s, head_start_s)] + phases[i + 1:], i",
     "head start after the green"),
    ("signals.py", "d[i] -= take * (d[i] - min_green) / surplus", "d[i] -= take / len(donors)",
     "minimum green taken equally, not by surplus"),
    ("signals.py", "short = [i for i in main if d[i] < min_green]", "short = [i for i in main if d[i] < min_green - 5]",
     "minimum green not enforced near the limit"),
    ("geo.py", "best = (run + t * seg, dist, bearing(a, b), 1 if cross > 0 else -1)",
     "best = (run + t * seg, dist, bearing(a, b), -1 if cross > 0 else 1)", "kerb side flipped"),
    ("corridor_net.py", "if max(pa[1], pb[1]) > lateral_m:", "if min(pa[1], pb[1]) > lateral_m * 10:",
     "marking distance tolerance"),
    ("summary.py", 'start = next(r["edge"] for r in table if int(r["lanes"]) >= 4)',
     'start = next(r["edge"] for r in table if int(r["lanes"]) >= 2)', "car section starts before the four-lane part"),
    ("paths.py", 'data = data[data.index(b"-->") + 3:]', 'data = data[:data.index(b"-->") + 3]',
     "fingerprint keeps only the dated header"),
    # calibration and report
    ("calibrate.py", 'sort_values(["all_rmse", "q_major", "q_minor", "q_feed"])',
     'sort_values(["all_bias", "q_major", "q_minor", "q_feed"])', "calibration by bias"),
    ("report.py", 'return f"{100 * value:.1f}%"', 'return f"{value:.1f}%"', "percent format"),
    ("report.py", '3.6 * out["stop_to_stop_m"] / base', '3.6 * d["lane"]["corridor_length_m"] / base',
     "bus speed over the road sections instead of stop to stop"),
    ("report.py", 'lambda x: x["hi"] < 0', 'lambda x: x["mean"] < 0', "a gain claimed although the interval spans zero"),
    ("report.py", "+ sum(extra)) / (n + len(extra))", "+ sum(extra)) / n", "buses put back without counting them"),
    ("report.py", '["vs_baseline"]["lo"] > 0]', '["vs_baseline"]["mean"] > 0]', "a cost listed although the interval spans zero"),
    ("report.py", '    text = re.sub(r"`[^`]*`", "", text)\n', "", "code spans not stripped in the digit check"),
]


def run_tests():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-m", "not sumo", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, text=True)
    return r.returncode, r.stdout[-400:]


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "mutation.json"
    t0 = time.time()
    code, out = run_tests()
    if code != 0:
        raise SystemExit("the unmodified suite fails; fix it before mutation testing\n" + out)
    results = []
    for fname, old, new, desc in MUTANTS:
        path = SRC / fname
        orig = path.read_text(encoding="utf-8")
        if orig.count(old) != 1:
            results.append({"file": fname, "mutant": desc, "status": "not applied (pattern not found once)"})
            continue
        path.write_text(orig.replace(old, new), encoding="utf-8", newline="\n")
        try:
            try:
                py_compile.compile(str(path), doraise=True)
            except py_compile.PyCompileError:
                results.append({"file": fname, "mutant": desc, "status": "invalid (does not compile)"})
                continue
            code, out = run_tests()
            status = "killed" if code != 0 else "survived"
            results.append({"file": fname, "mutant": desc, "status": status})
            print(f"{status:9s} {fname}: {desc}", flush=True)
        finally:
            path.write_text(orig, encoding="utf-8", newline="\n")
    code, _ = run_tests()
    if code != 0:
        raise SystemExit("suite fails after restoring the sources")
    valid = [r for r in results if r["status"] in ("killed", "survived")]
    summary = {"mutants": len(MUTANTS), "valid": len(valid), "killed": sum(r["status"] == "killed" for r in valid),
               "survived": [r for r in valid if r["status"] == "survived"],
               "not_applied_or_invalid": [r for r in results if r["status"] not in ("killed", "survived")],
               "suite": "pytest -m 'not sumo'", "minutes": round((time.time() - t0) / 60, 1), "results": results}
    out = ROOT / "outputs" / "qa"
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"killed {summary['killed']}/{summary['valid']}")


if __name__ == "__main__":
    main()
