"""Write README.md and docs/sources.md from docs/templates/*.md and the committed result files.

Every number in the README comes from a placeholder ``{{ path | format }}`` that is filled from a file under
outputs/, config/ or data/*/manifest.json, or from a table built from those files here. tests/test_readme.py
re-renders the README and checks that the template itself contains no digits outside placeholders, code and links.

    python -m sgbp.report
"""
import csv
import gzip
import json
import re

from . import metrics
from .paths import CONFIG, DATA, DOCS, OUT, ROOT

TEMPLATES = DOCS / "templates"
PLACEHOLDER = re.compile(r"\{\{\s*([^{}|]+?)\s*(?:\|\s*([^{}]+?)\s*)?\}\}")


def _json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _gz_json(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def load_data():
    d = {
        "choice": _json(OUT / "corridor" / "choice.json"),
        "monitor": _json(DATA / "monitor" / "manifest.json"),
        "screen_meta": _gz_json(DATA / "monitor" / "priority_screen_metadata.json.gz"),
        "stability": _gz_json(DATA / "monitor" / "priority_stability.json.gz")["summary"],
        "net": _json(OUT / "network" / "network_summary.json"),
        "lane": _json(OUT / "network" / "corridor_bus_lane.json"),
        "bus": _json(OUT / "buses" / "bus_summary.json"),
        "cal": _json(OUT / "calibration" / "calibration.json"),
        "res": _json(OUT / "results" / "summary.json"),
        "rules": _json(CONFIG / "rules.json"),
        "asm": _json(CONFIG / "assumptions.json"),
        "sch": _json(CONFIG / "schemes.json"),
        "rule": _json(CONFIG / "corridor_rule.json"),
        "evalcfg": _json(CONFIG / "evaluation.json"),
        "first_design": sorted(_csv(OUT / "calibration" / "first_design_actuated.csv"),
                               key=lambda r: float(r["all_rmse"]))[0],
        "osm": _json(DATA / "osm" / "manifest.json"),
        "lta": _json(DATA / "lta" / "manifest.json"),
    }
    lay = _csv(OUT / "network" / "corridor_stops_signals.csv")
    lay = [r for r in lay if r["distance_to_next_stop_line_m"]]
    d["layout"] = {
        "near_crossing": min((r for r in lay if r["next_signal_kind"] == "midblock"),
                             key=lambda r: float(r["distance_to_next_stop_line_m"])),
        "near_junction": min((r for r in lay if r["next_signal_kind"] == "junction"),
                             key=lambda r: float(r["distance_to_next_stop_line_m"])),
    }
    for k in ("near_crossing", "near_junction"):
        d["layout"][k]["distance_to_next_stop_line_m"] = float(d["layout"][k]["distance_to_next_stop_line_m"])
    qa = OUT / "qa"
    d["qa"] = {p.stem: _json(p) for p in sorted(qa.glob("*.json"))} if qa.exists() else {}
    d["derived"] = derived(d)
    d["findings"] = findings(d)
    d["summary_line"] = summary_line(d)
    d["limitation_screen"] = limitation_screen(d)
    d["cal_boundary"] = cal_boundary(d)
    d["mutation_survivors"] = mutation_survivors(d)
    return d


def cal_boundary(d):
    cal = d["cal"]
    ru = cal["runner_up"]
    tail = (f" The runner-up ({ru['q_major']:.0f} / {ru['q_minor']:.0f} / {ru['q_feed']:,.0f}) has an RMSE of "
            f"{ru['all_rmse']:.1f} km/h, so the fit is flat around the optimum and the rates are weakly identified.")
    if cal["chosen_on_grid_boundary"]:
        return ("The chosen point lies on the edge of the grid, so a better fit may exist outside it; the grid was "
                "not extended." + tail)
    return "The chosen point is inside the grid." + tail


def mutation_survivors(d):
    m = d["qa"].get("mutation", {})
    surv = m.get("survived", [])
    if not surv:
        return "No mutant survives the final run."
    return "Surviving mutants: " + "; ".join(f"{x['file']} ({x['mutant']})" for x in surv) + "."


ORDER = ["bus_lane_extended", "tsp", "bus_lane_extended_tsp", "queue_jump", "no_bus_lane"]


def findings(d):
    """The opening bullet list, written from the result files."""
    lane, dv, res = d["lane"], d["derived"], d["res"]
    out = [f"- **The screen's top corridor already has a bus lane for part of its length.** LTA's lane markings show a "
           f"part-day bus lane on the southbound kerb lane for {lane['existing_bus_lane_m']:.0f} m of the "
           f"{lane['corridor_length_m']:.0f} m corridor ({100 * dv['existing_share']:.0f}%), plus "
           f"{lane['existing_dashed_breaks_A1_m']:.0f} m of dashed sections that other traffic may enter. OpenStreetMap "
           f"does not map it, and a screen built on general-traffic speeds cannot see it."]
    for k in ORDER:
        if k not in res["schemes"]:
            continue
        lab = res["schemes"][k]["label"]
        sy = dv["say"][k]
        d = res["results"][k]["bus_tt_mean_s"]["vs_baseline"]
        out.append(f"- **{lab}.** Mean bus corridor time: {sy['bus_tt_mean_s']}; shorter in "
                   f"{round(d['share_lower'] * d['n'])} of {d['n']} seeds. P90: {sy['bus_tt_p90_s']}. "
                   f"General-traffic delay: {sy['car_delay_veh_h']}. Person delay at the central occupancy: "
                   f"{sy['person_delay_h']}.")
    hidden = hidden_costs(res, dv)
    if hidden:
        out.append(hidden)
    out.append(boundary_queue(d=res["results"], dv=dv))
    return "\n".join(out)


def summary_line(d):
    """The answer in two sentences, from the signs of the intervals of mean bus time."""
    res, labels = d["res"]["results"], d["res"]["schemes"]
    iv = {k: v["bus_tt_mean_s"]["vs_baseline"] for k, v in res.items() if k != "baseline"}
    schemes = [k for k in ORDER if k in iv and labels[k]["role"] == "scheme"]
    names = {w: " and ".join(labels[k]["label"] for k in schemes if test(iv[k]))
             for w, test in (("faster", lambda x: x["hi"] < 0), ("slower", lambda x: x["lo"] > 0))}
    text = (f"Measurably faster buses on average than on the road as it is: {names['faster']}." if names["faster"] else
            "**No scheme tested made buses measurably faster on average than the road as it is.**")
    if names["slower"]:
        text += f" Measurably slower: {names['slower']}."
    cf = iv.get("no_bus_lane")
    if cf and cf["lo"] > 0:
        text += f" Removing the existing bus lane costs buses {cf['mean']:.1f} s."
    return text


def hidden_costs(res, dv):
    """Measurable costs of schemes (b), (c) and (b)+(c) in rows of the results table that the bullets above leave out."""
    rows = [("car_corridor_tt_mean_s", "car time through the four-lane section"),
            ("car_delay_all_edges_veh_h", "car delay on the modelled roads"),
            ("bus_tt_sd_s", "spread (SD) of bus corridor time")]
    parts = []
    for k in ("bus_lane_extended", "tsp", "bus_lane_extended_tsp"):
        hit = [f"{name} {dv['say'][k][m]}" for m, name in rows
               if k in res["results"] and res["results"][k][m]["vs_baseline"]["lo"] > 0]
        if hit:
            parts.append(f"{res['schemes'][k]['label']}: " + "; ".join(hit) + ".")
    return "- **Costs that those four measures do not show.** " + " ".join(parts) if parts else ""


def missed_stop_buses(rows, allps, d):
    """End-to-end buses left out of the bus corridor times because they missed a stop, and the paired differences
    with their measured first-to-last times put back into each seed's mean."""
    out = {}
    means = {}
    for r in allps:
        extra = [float(x["first_to_last_s"]) for x in rows if x["scheme"] == r["scheme"] and x["seed"] == r["seed"]
                 and x["end_to_end"] == "True"]
        n = int(r["bus_n"])
        means.setdefault(r["scheme"], {})[int(r["seed"])] = (n * float(r["bus_tt_mean_s"]) + sum(extra)) / (n + len(extra))
        out[r["scheme"]] = out.get(r["scheme"], 0) + len(extra)
    labels = {k: v["label"] for k, v in d["res"]["schemes"].items()}
    diffs = {k: metrics.paired_diff(means[k], means["baseline"]) for k in labels if k != "baseline"}
    return {"n": sum(out.values()), "by_scheme": "; ".join(f"{labels[k]}: {out[k]}" for k in labels),
            "diffs": diffs, "text": "; ".join(f"{labels[k]}: {_ci(v)}" for k, v in diffs.items())}


def boundary_queue(d, dv):
    """Where the general-traffic delay sits: on the modelled roads in the measured hour, or outside them."""
    cf = d["no_bus_lane"]
    return (f"- **Most of the general-traffic delay is a queue outside the modelled roads.** In the baseline only "
            f"{dv['base_on_road_delay']:.0f} of {dv['base_car_delay']:,.0f} veh-h is lost on the network's roads in the "
            f"measured hour; most of the rest is cars waiting to enter, because the calibrated Woodsville Tunnel inflow "
            f"is more than its entries can take. On the roads alone, removing the bus lane changes general-traffic "
            f"delay by {_ci(cf['car_delay_all_edges_veh_h']['vs_baseline'])} veh-h, against "
            f"{_ci(cf['car_delay_veh_h']['vs_baseline'])} veh-h with the queue: the person-hours it appears to save are "
            f"almost all in that queue, whose size follows from the assumed inflow.")


def limitation_screen(d):
    cf = d["res"]["results"].get("no_bus_lane", {}).get("bus_tt_mean_s", {}).get("vs_baseline")
    if cf and cf["n"] > 1 and cf["lo"] > 0:
        return (f"The screen ranks corridors by general-traffic speed. In this model the existing lane saves buses "
                f"{cf['mean']:.1f} s on average (removing it costs {cf['lo']:.1f} to {cf['hi']:.1f} s), so on corridors "
                f"with bus lanes the screen's bus-hours may overstate what buses lose.")
    return ("The screen ranks corridors by general-traffic speed and cannot see bus lanes; in this model removing the "
            "existing lane made no detectable difference to bus times, so the screen's ranking is not contradicted here.")


def derived(d):
    """Values computed from the result files (kept here so the README never holds a hand-typed result)."""
    res = d["res"]["results"]
    base = res["baseline"]
    out = {"scheme": {}}
    for k, v in res.items():
        if k == "baseline":
            continue
        dv = v["bus_tt_mean_s"]["vs_baseline"]
        out["scheme"][k] = {
            "bus_tt_pct": dv["pct_of_baseline"],
            "bus_p90_pct": v["bus_tt_p90_s"]["vs_baseline"]["pct_of_baseline"],
            "car_delay_pct": v["car_delay_veh_h"]["vs_baseline"]["pct_of_baseline"],
            "person_pct": v["person_delay_h"]["vs_baseline"]["pct_of_baseline"],
        }
    # bus time runs from leaving the first stop to arriving at the last, so the speed uses that distance, not the
    # length of the corridor's road sections, which start before the first stop and end after the last one
    ch = {r["stop"]: float(r["chainage_m"]) for r in _csv(OUT / "network" / "corridor_stops_signals.csv")}
    stops = d["choice"]["chosen"]["stops"]
    out["stop_to_stop_m"] = ch[stops[-1]] - ch[stops[0]]
    out["baseline_bus_kmh"] = 3.6 * out["stop_to_stop_m"] / base["bus_tt_mean_s"]["mean"]
    out["existing_share"] = d["lane"]["existing_bus_lane_m"] / d["lane"]["corridor_length_m"]
    out["extended_share"] = d["lane"]["extended_bus_lane_m"] / d["lane"]["corridor_length_m"]
    out["n_alternatives_stable"] = sum(1 for a in d["choice"]["alternatives"] if a["stable"])
    allps = _csv(OUT / "results" / "per_seed.csv")
    missed = _csv(OUT / "results" / "buses_missing_a_stop.csv")
    out["missed"] = missed_stop_buses(missed, allps, d)
    out["missed_stop_ids"] = " ".join(sorted({s for r in missed for s in r["missed_stops"].split()}))
    ps = [r for r in allps if r["scheme"] == "baseline"]
    out["base_bus_n"] = sum(int(r["bus_n"]) for r in ps)
    out["base_on_road_delay"] = sum(float(r["car_delay_all_edges_veh_h"]) for r in ps) / len(ps)
    out["base_on_road_share"] = out["base_on_road_delay"] / (sum(float(r["car_delay_veh_h"]) for r in ps) / len(ps))
    out["base_car_delay"] = sum(float(r["car_delay_veh_h"]) for r in ps) / len(ps)
    out["base_not_inserted_delay"] = sum(float(r["car_delay_not_inserted_veh_h"]) for r in ps) / len(ps)
    out["base_not_inserted_cars"] = sum(float(r["cars_not_inserted"]) for r in ps) / len(ps)
    out["base_not_inserted_share"] = out["base_not_inserted_delay"] / out["base_car_delay"]
    sig = _csv(OUT / "results" / "junction_bus_delay.csv")
    junctions = [r["name"] for r in sig if r["kind"] == "junction"]
    out["n_junctions"] = len(junctions)
    out["n_crossings"] = sum(1 for r in sig if r["kind"] == "midblock")
    out["junction_names"] = " and ".join(junctions)
    out["last_junction"] = junctions[-1]
    edges = _csv(OUT / "network" / "corridor_edges.csv")
    by_lanes = {}
    for r in edges:
        by_lanes[int(r["lanes"])] = by_lanes.get(int(r["lanes"]), 0.0) + float(r["length_m"])
    out["typical_lanes"] = max(by_lanes, key=by_lanes.get)
    out["typical_lanes_share"] = by_lanes[out["typical_lanes"]] / sum(by_lanes.values())
    out["stable_alternatives"] = ", ".join(a["road"] for a in d["choice"]["alternatives"] if a["stable"]) or "none"
    out["max_corridor_bph"] = max(c["monitor_bph"] for c in d["bus"]["corridor_bph"])
    out["first_design_corridor_bias"] = float(d["first_design"]["corridor_bias"])
    qj = d["res"]["queue_jump_junction"]
    out["queue_jump_desc"] = (
        ("buses alone may go straight from the kerb lane, which is otherwise a left-turn lane, and " if
         qj.get("bus_only_through_connection_added") else "buses in the kerb lane ") +
        f"get a {qj['head_start_s']} s head start before the southbound green (cycle {qj['cycle_s']:.0f} s)")
    out["say"] = {k: {m: say(v[m]["vs_baseline"], UNITS[m]) for m in UNITS} for k, v in res.items() if k != "baseline"}
    return out


UNITS = {"bus_tt_mean_s": "s", "bus_tt_p90_s": "s", "bus_tt_sd_s": "s", "car_delay_veh_h": "veh-h",
         "car_delay_side_roads_veh_h": "veh-h", "car_corridor_tt_mean_s": "s", "person_delay_h": "person-h",
         "bus_delay_veh_h": "veh-h", "car_delay_all_edges_veh_h": "veh-h"}


def say(d, unit):
    """A paired difference in words, with its 95% interval; 'no detectable change' when the interval spans 0."""
    nd = 2 if unit == "veh-h" else 1
    rng = f"95% CI {d['lo']:+.{nd}f} to {d['hi']:+.{nd}f} {unit}"
    if d["n"] > 1 and d["hi"] < 0:
        return f"{abs(d['mean']):.{nd}f} {unit} less ({rng})"
    if d["n"] > 1 and d["lo"] > 0:
        return f"{d['mean']:.{nd}f} {unit} more ({rng})"
    return f"no detectable change ({d['mean']:+.{nd}f} {unit}, {rng})"


def lookup(data, path):
    cur = data
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        else:
            cur = cur[part]
    return cur


def fmt(value, spec):
    if spec is None:
        return str(value)
    spec = spec.strip()
    if spec == "pct0":
        return f"{100 * value:.0f}%"
    if spec == "pct1":
        return f"{100 * value:.1f}%"
    if spec == "date":
        return str(value)[:10]
    if spec == "abs0":
        return f"{abs(value):,.0f}"
    if spec == "abs1":
        return f"{abs(value):,.1f}"
    if spec == "join":
        return ", ".join(str(x) for x in value)
    if spec == "len":
        return str(len(value))
    if spec == "last":
        return str(value[-1])
    return format(value, spec)


# --------------------------------------------------------------------------------------------- tables
def _signed(x, nd=1):
    return f"{x:+,.{nd}f}"


def _ci(d, nd=1):
    return f"{_signed(d['mean'], nd)} [{_signed(d['lo'], nd)}, {_signed(d['hi'], nd)}]"


def table_corridors(data):
    rows = _csv(OUT / "corridor" / "corridor_ranking.csv")
    mornings = data["choice"]["mornings"]
    head = "| Rank | Road | From | To | km | Bus-h lost / h | Daily ranks (" + ", ".join(m[5:] for m in mornings) + \
           ") | Stable | Match |"
    out = [head, "|" + "---|" * 9]
    for r in rows:
        daily = " ".join(r[f"rank_{m}"] for m in mornings)
        out.append(f"| {r['corridor_rank']} | {r['road']} | {r['from_stop_desc']} | {r['to_stop_desc']} | "
                   f"{float(r['km']):.1f} | {float(r['score']):.2f} | {daily} | "
                   f"{'yes' if r['stable'] == 'True' else 'no'} | {float(r['match_ratio_km_weighted']):.2f} |")
    return "\n".join(out)


METRIC_ROWS = [
    ("bus_tt_mean_s", "Bus corridor time, mean (s)", 1),
    ("bus_tt_p90_s", "Bus corridor time, P90 (s)", 1),
    ("bus_tt_sd_s", "Bus corridor time, SD (s)", 1),
    ("car_corridor_tt_mean_s", "Car time through the four-lane section, mean (s)", 1),
    ("car_delay_veh_h", "General traffic delay, network (veh-h)", 1),
    ("car_delay_all_edges_veh_h", "Car delay on the network's roads in the measured hour, queue to enter left out (veh-h)", 1),
    ("car_delay_side_roads_veh_h", "Car delay on side-road approaches (veh-h)", 2),
    ("bus_delay_veh_h", "Bus delay, all modelled buses (veh-h)", 2),
    ("person_delay_h", "Person delay at central occupancy (person-h)", 0),
]


def table_results(data):
    res = data["res"]
    schemes = list(res["results"])
    labels = {k: v["label"] for k, v in res["schemes"].items()}
    out = ["| Metric | " + " | ".join(labels[s] for s in schemes) + " |", "|" + "---|" * (len(schemes) + 1)]
    for k, name, nd in METRIC_ROWS:
        cells = []
        for s in schemes:
            m = res["results"][s][k]
            if s == "baseline":
                cells.append(f"{m['mean']:,.{nd}f}")
            else:
                cells.append(f"{m['mean']:,.{nd}f}<br>{_ci(m['vs_baseline'], nd)}")
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def table_person(data):
    """One row per scheme: change in person-hours at the central car occupancy for each bus load, and the
    break-even bus load for each car occupancy."""
    rows = _csv(OUT / "results" / "person_delay_sensitivity.csv")
    occ = data["asm"]["occupancy"]
    labels = {k: v["label"] for k, v in data["res"]["schemes"].items()}
    cars, buses = occ["car_persons_per_vehicle"], occ["bus_passengers_per_bus"]
    head = ("| Scheme | " + " | ".join(f"Change at {b} per bus (person-h) [95% CI]" for b in buses) + " | " +
            " | ".join(f"Break-even per bus, {c:g} per car" for c in cars) + " |")
    out = [head, "|" + "---|" * (1 + len(buses) + len(cars))]
    for sc in dict.fromkeys(r["scheme"] for r in rows):
        rs = [r for r in rows if r["scheme"] == sc]
        cells = []
        for b in buses:
            r = next(x for x in rs if float(x["bus_passengers"]) == b and float(x["car_occupancy"]) == occ["car_central"])
            cells.append(f"{float(r['d_person_h_mean']):+,.1f} [{float(r['d_person_h_lo']):+,.1f}, "
                         f"{float(r['d_person_h_hi']):+,.1f}]")
        for c in cars:
            r = next(x for x in rs if float(x["car_occupancy"]) == c)
            be = r["break_even_bus_passengers"]
            cells.append(f"{float(be):.1f}" if be not in ("", "None", "nan") else "none (no trade-off)")
        out.append(f"| {labels[sc]} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def table_side_roads(data):
    rows = _csv(OUT / "results" / "side_roads.csv")
    labels = {k: v["label"] for k, v in data["res"]["schemes"].items()}
    out = ["| Scheme | Approach | Approach length (m) | Mean queue (m) | P95 queue (m) | Minutes with queue >= 90% of approach |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {labels[r['scheme']]} | {r['approach']} | {float(r['length_m']):.0f} | "
                   f"{float(r['mean_queue_m']):.1f} | {float(r['p95_queue_m']):.1f} | "
                   f"{100 * float(r['spillback_share']):.1f}% |")
    return "\n".join(out)


def table_calibration(data):
    rows = _csv(OUT / "calibration" / "links_at_chosen.csv")
    out = ["| Link (stops) | Corridor | Screen rank | Observed AM km/h (daily range) | Simulated km/h (SD over seeds) | Error |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['from_stop']} to {r['to_stop']} | {'yes' if r['corridor'] == 'True' else ''} | "
                   f"{r['screen_rank']} | {float(r['v_peak']):.1f} ({float(r['v_peak_min']):.1f} to "
                   f"{float(r['v_peak_max']):.1f}) | {float(r['sim_kmh_mean']):.1f} "
                   f"({float(r['sim_kmh_sd_over_seeds']):.1f}) | {float(r['error_kmh']):+.1f} |")
    return "\n".join(out)


def table_junctions(data):
    rows = _csv(OUT / "results" / "junction_bus_delay.csv")
    out = ["| Signal | Kind | Stop line (m along corridor) | Buses | Mean bus delay in last 150 m (s) | P90 (s) |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r.get('name') or r['tls'][:24]} | {r['kind']} | {float(r['stop_line_m']):.0f} | {r['buses']} | "
                   f"{float(r['bus_delay_mean_s']):.1f} | {float(r['bus_delay_p90_s']):.1f} |")
    return "\n".join(out)


def table_designs(data):
    """The three calibration designs and the best point of each (only the last is used)."""
    rows = []
    for name, path, desc in (
            ("1", OUT / "calibration" / "first_design_actuated.csv", "gap-actuated signals; per-lane rates only"),
            ("2", OUT / "calibration" / "second_design_webster_partial.csv",
             "Webster fixed-time plans; corridor inflow added; stopped part-way (see the text above)"),
            ("3", OUT / "calibration" / "grid_scores.csv", "as 2, plus a minimum green on main phases (used)")):
        g = _csv(path)
        b = min(g, key=lambda r: float(r["all_rmse"]))
        feed = f"{float(b['q_feed']):,.0f}" if "q_feed" in b else "rate"
        rows.append(f"| {name} | {desc} | {len(g)} | {float(b['q_major']):.0f} / {float(b['q_minor']):.0f} / {feed} | "
                    f"{float(b['all_rmse']):.1f} | {float(b['all_bias']):+.1f} | {float(b['corridor_rmse']):.1f} | "
                    f"{float(b['corridor_bias']):+.1f} |")
    head = ["| Design | Signals and demand | Grid points | Best: major / minor / Woodsville feed | RMSE all (km/h) | "
            "Bias all | RMSE corridor | Bias corridor |", "|---|---|---|---|---|---|---|---|"]
    return "\n".join(head + rows)


TABLES = {"corridors": table_corridors, "results": table_results, "person": table_person,
          "side_roads": table_side_roads, "calibration": table_calibration, "junctions": table_junctions,
          "designs": table_designs}


def render(template, data):
    def sub(m):
        key, spec = m.group(1).strip(), m.group(2)
        if key.startswith("table:"):
            return TABLES[key[6:]](data)
        return fmt(lookup(data, key), spec)
    return PLACEHOLDER.sub(sub, template)


# Labels that contain digits but are not numbers (a statistic's name, the interval level, a marking code).
LABELS = ("P90", "95%", "A1")


def strip_allowed(text):
    """The template text with placeholders, code, link targets, image paths and LABELS removed (digit check)."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = PLACEHOLDER.sub("", text)
    text = re.sub(r"`[^`]*`", "", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"https?://\S+", "", text)
    for label in LABELS:
        text = text.replace(label, "")
    return text


def main():
    data = load_data()
    for name, target in (("README.md", ROOT / "README.md"), ("sources.md", DOCS / "sources.md")):
        tpl = (TEMPLATES / name).read_text(encoding="utf-8")
        target.write_text(render(tpl, data), encoding="utf-8", newline="\n")
    print("README.md and docs/sources.md written")


if __name__ == "__main__":
    main()
