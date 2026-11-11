"""Figures: the scheme plans (lane allocation along the corridor) and the result charts.

    python -m sgbp.figures          # writes docs/figures/*.png
"""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

from . import network  # noqa: E402
from .corridor_net import STUDY_NET  # noqa: E402
from .paths import BUILD, CONFIG, FIG, OUT, load_json  # noqa: E402

# reference palette (dataviz skill): slot 1 blue, 2 orange, 3 aqua; yellow for bus lanes (as on the road)
INK, INK2, MUTED, GRID, AXIS, SURFACE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
BLUE, ORANGE, AQUA, YELLOW, RED = "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e34948"
LANE_GENERAL = "#d9d8d2"

plt.rcParams.update({"font.family": "sans-serif", "font.size": 9, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.facecolor": SURFACE,
                     "figure.facecolor": SURFACE, "savefig.facecolor": SURFACE, "axes.spines.top": False,
                     "axes.spines.right": False})


def corridor_layout():
    ce = pd.read_csv(OUT / "network" / "corridor_edges.csv")
    info = json.load(open(BUILD / "common" / "corridor_info.json", encoding="utf-8"))
    stops = json.load(open(BUILD / "net" / "stops.json", encoding="utf-8"))["stops"]
    start = dict(zip(ce.edge, ce.start_m))
    end = dict(zip(ce.edge, ce.end_m))
    stop_pos = {s: start[stops[s]["edge"]] + stops[s]["pos"] for s in info["corridor_stops"]}
    stop_name = {s: stops[s]["desc"] for s in info["corridor_stops"]}
    signals = [{"tls": s["tls"], "kind": s["kind"], "pos": end[s["edge"]]} for s in info["signals"]]
    return ce, stop_pos, stop_name, signals


def side_roads(ce):
    """Unsignalised side roads joining or leaving the corridor, with the side (kerb or median) they are on."""
    net = network.load(STUDY_NET)
    ids = list(ce.edge)
    out = []
    for e_id, end_m in zip(ce.edge, ce.end_m):
        e = net.getEdge(e_id)
        node = e.getToNode()
        if node.getType().startswith("traffic_light"):
            continue
        (x0, y0), (x1, y1) = e.getShape()[-2], e.getShape()[-1]
        for other in list(node.getIncoming()) + list(node.getOutgoing()):
            if other.getID() in ids or not other.getName() or other.getName() == e.getName():
                continue
            ox, oy = other.getShape()[0] if other in node.getOutgoing() else other.getShape()[-2]
            cross = (x1 - x0) * (oy - y1) - (y1 - y0) * (ox - x1)
            out.append({"pos": end_m, "name": other.getName(), "side": "kerb" if cross > 0 else "median"})
    seen, uniq = set(), []
    for r in out:
        k = (round(r["pos"]), r["name"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def cross_street(net, tls_id):
    names = sorted({c[0].getEdge().getName() for c in net.getTLS(tls_id).getConnections()} - {"Bendemeer Road", ""})
    return " / ".join(names) if names else "signal"


def lane_diagram(ax, ce, col, stop_pos, stop_name, signals, sides, net, title, notes=(), highlight=None):
    lane_h = 1.0
    maxl = int(ce.lanes.max())
    for r in ce.itertuples():
        for k in range(r.lanes):
            y = maxl - 1 - k  # lane 0 (kerb, left of travel) on top
            bus = bool(getattr(r, col)) and k == 0 if col else False
            ax.add_patch(Rectangle((r.start_m, y), r.end_m - r.start_m, lane_h * 0.92,
                                   facecolor=YELLOW if bus else LANE_GENERAL, edgecolor=SURFACE, linewidth=0.6))
    for s in signals:
        junction = s["kind"] == "junction"
        ax.plot([s["pos"], s["pos"]], [-0.4, maxl + 0.2], color=INK if junction else INK2,
                lw=1.6 if junction else 0.9, ls="-" if junction else (0, (2, 2)))
        if junction:
            ax.text(s["pos"], -0.75, cross_street(net, s["tls"]), ha="center", va="top", fontsize=7.5, color=INK,
                    fontweight="bold")
        else:
            ax.text(s["pos"], -1.75, "ped. crossing", ha="center", va="top", fontsize=6.5, color=MUTED,
                    rotation=0)
        if highlight and s["tls"] in highlight:
            ax.annotate(highlight[s["tls"]], xy=(s["pos"], maxl * 0.5), xytext=(s["pos"] - 40, maxl + 2.7),
                        fontsize=7.5, color=INK, ha="right",
                        arrowprops={"arrowstyle": "-", "color": INK2, "lw": 0.8})
    for sp, name in [(r["pos"], r["name"]) for r in sides]:
        ax.plot([sp], [maxl + 0.05], marker="v", color=MUTED, ms=4)
    for s, p in stop_pos.items():
        ax.plot([p], [maxl + 0.35], marker="o", ms=7, color=BLUE, markeredgecolor=SURFACE, markeredgewidth=1.5)
        ax.text(p, maxl + 0.75, f"{s}\n{stop_name[s]}", ha="center", va="bottom", fontsize=7, color=INK)
    ax.set_xlim(-20, ce.end_m.max() + 20)
    ax.set_ylim(-4.2, maxl + 3.4)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("distance along the southbound corridor (m)")
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    if notes:
        ax.text(0.0, -0.36, "\n".join(notes), transform=ax.transAxes, fontsize=7.5, color=INK2, va="top")
    ax.text(ce.end_m.max() + 15, maxl - 0.55, "kerb", fontsize=7, color=MUTED, va="center")
    ax.annotate("", xy=(160, -3.6), xytext=(0, -3.6), arrowprops={"arrowstyle": "->", "color": INK2})
    ax.text(170, -3.6, "direction of travel (southbound)", fontsize=7, color=INK2, ha="left", va="center")


def scheme_plans():
    ce, stop_pos, stop_name, signals = corridor_layout()
    sides = side_roads(ce)
    net = network.load(STUDY_NET)
    sch = load_json(CONFIG / "schemes.json")
    summ = load_json(OUT / "results" / "summary.json") if (OUT / "results" / "summary.json").exists() else {}
    bl = load_json(OUT / "network" / "corridor_bus_lane.json")
    hours = "Bus lane hours: part-day, Mon-Fri 07:30-09:30 and 17:00-20:00 (LTA); the simulated 07:30-08:45 is inside."
    qj = summ.get("queue_jump_junction", {}).get("tls")
    tsp_cfg = sch["tsp"]
    specs = {
        "no_bus_lane": (None, "Counterfactual: no bus lane (all lanes general traffic)", [hours.replace(
            "Bus lane hours", "Not a proposal; shows what the existing lane does. Bus lane hours")], None),
        "baseline": ("existing_bus_lane", f"Baseline: existing part-day bus lane from LTA lane markings "
                     f"({bl['existing_bus_lane_m']:.0f} m continuous; dashed sections open to all traffic)",
                     [hours], None),
        "bus_lane_extended": ("extended_bus_lane", f"(b) Bus lane extended: kerb lane bus-only for "
                              f"{bl['extended_bus_lane_m']:.0f} m, 30 m dashed breaks before left turns",
                              [hours, "Only where the carriageway has 4+ lanes, so 3 general lanes remain."], None),
        "tsp": ("existing_bus_lane", "(c) Transit signal priority at the two junction signals (existing bus lane)",
                [hours, f"Green extension up to {tsp_cfg['max_extension_s']} s or early green after "
                        f"{tsp_cfg['min_green_s']} s minimum green, for buses within {tsp_cfg['detect_m']:.0f} m; "
                        "one request per cycle; no priority at pedestrian crossings."],
                {s["tls"]: "TSP" for s in signals if s["kind"] == "junction"}),
        "bus_lane_extended_tsp": ("extended_bus_lane", "(b)+(c) Extended bus lane with TSP", [hours],
                                  {s["tls"]: "TSP" for s in signals if s["kind"] == "junction"}),
        "queue_jump": ("existing_bus_lane", "(d) Queue jump: buses may go straight from the kerb lane, "
                       f"with a {sch['queue_jump']['head_start_s']} s bus head start", [hours],
                       {qj: "queue jump + head start"} if qj else None),
    }
    FIG.mkdir(parents=True, exist_ok=True)
    for name, (col, title, notes, hl) in specs.items():
        fig, ax = plt.subplots(figsize=(13, 4.6))
        lane_diagram(ax, ce, col, stop_pos, stop_name, signals, sides, net, title, notes, hl)
        ax.legend(handles=[Patch(facecolor=YELLOW, label="bus-only kerb lane (AM peak)"),
                           Patch(facecolor=LANE_GENERAL, label="general traffic lane"),
                           plt.Line2D([], [], color=BLUE, marker="o", ls="", label="bus stop"),
                           plt.Line2D([], [], color=INK, lw=1.6, label="junction signal"),
                           plt.Line2D([], [], color=INK2, lw=0.9, ls=(0, (2, 2)), label="signalised crossing"),
                           plt.Line2D([], [], color=MUTED, marker="v", ls="", label="side road")],
                  loc="upper left", bbox_to_anchor=(0.0, -0.52), ncol=6, frameon=False, fontsize=7.5)
        fig.subplots_adjust(left=0.02, right=0.97, top=0.9, bottom=0.42)
        fig.savefig(FIG / f"scheme_{name}.png", dpi=130)
        plt.close(fig)


def corridor_map():
    """Plan view: the study network, the corridor, its existing and extended bus lane, stops and signals."""
    net = network.load(STUDY_NET)
    ce, stop_pos, stop_name, signals = corridor_layout()
    stops = json.load(open(BUILD / "net" / "stops.json", encoding="utf-8"))["stops"]
    fig, ax = plt.subplots(figsize=(7.5, 8.5))
    for e in net.getEdges():
        xs, ys = zip(*e.getShape())
        ax.plot(xs, ys, color=AXIS, lw=0.4 + 0.35 * e.getLaneNumber(), solid_capstyle="butt", zorder=1)
    for r in ce.itertuples():
        lane = net.getEdge(r.edge).getLanes()[0]
        xs, ys = zip(*lane.getShape())
        if r.existing_bus_lane:
            ax.plot(xs, ys, color=YELLOW, lw=4.5, solid_capstyle="butt", zorder=3)
        elif r.extended_bus_lane:
            ax.plot(xs, ys, color=YELLOW, lw=2.0, ls=(0, (2, 1.2)), zorder=3)
        exs, eys = zip(*net.getEdge(r.edge).getShape())
        ax.plot(exs, eys, color=INK2, lw=1.0, zorder=2)
    for s in signals:
        x, y = net.getEdge([r.edge for r in ce.itertuples() if r.end_m == s["pos"]][0]).getShape()[-1]
        ax.plot(x, y, marker="s", ms=6 if s["kind"] == "junction" else 4,
                color=INK if s["kind"] == "junction" else MUTED, zorder=4)
        if s["kind"] == "junction":
            ax.text(x - 25, y, cross_street(net, s["tls"]), fontsize=7.5, color=INK, ha="right", va="center",
                    fontweight="bold", zorder=6)
    for s in stop_pos:
        e = net.getEdge(stops[s]["edge"])
        x, y = position_on(e, stops[s]["pos"])
        ax.plot(x, y, marker="o", ms=7, color=BLUE, markeredgecolor=SURFACE, markeredgewidth=1.5, zorder=5)
        ax.text(x + 25, y, f"{s} {stop_name[s]}", fontsize=7.5, color=INK, va="center", zorder=6)
    xs = [p for r in ce.itertuples() for p, _ in net.getEdge(r.edge).getShape()]
    ys = [q for r in ce.itertuples() for _, q in net.getEdge(r.edge).getShape()]
    ax.set_xlim(min(xs) - 250, max(xs) + 350)
    ax.set_ylim(min(ys) - 150, max(ys) + 150)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.legend(handles=[plt.Line2D([], [], color=YELLOW, lw=4.5, label="existing part-day bus lane (LTA markings)"),
                       plt.Line2D([], [], color=YELLOW, lw=2.0, ls=(0, (2, 1.2)), label="added in scheme (b)"),
                       plt.Line2D([], [], color=INK, marker="s", ls="", label="junction signal"),
                       plt.Line2D([], [], color=MUTED, marker="s", ls="", label="signalised crossing"),
                       plt.Line2D([], [], color=BLUE, marker="o", ls="", label="corridor bus stop")],
              loc="lower right", frameon=False, fontsize=7.5)
    ax.set_title("Bendemeer Road southbound: study corridor (north at top)", loc="left", fontsize=10, color=INK)
    ax.text(0, -0.02, "Map data (c) OpenStreetMap contributors, ODbL. Bus lane from LTA Lane Marking (data.gov.sg).",
            transform=ax.transAxes, fontsize=6.5, color=MUTED, va="top")
    fig.tight_layout()
    fig.savefig(FIG / "corridor_map.png", dpi=130)
    plt.close(fig)


def position_on(edge, pos):
    shape = edge.getShape()
    scale = sum(np.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(shape, shape[1:])) / max(edge.getLength(), 1e-9)
    target, run = pos * scale, 0.0
    for a, b in zip(shape, shape[1:]):
        seg = np.hypot(b[0] - a[0], b[1] - a[1])
        if run + seg >= target:
            t = (target - run) / seg if seg else 0
            return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
        run += seg
    return shape[-1]


def calibration_plot():
    df = pd.read_csv(OUT / "calibration" / "links_at_chosen.csv")
    cal = load_json(OUT / "calibration" / "calibration.json")
    fig, ax = plt.subplots(figsize=(5.6, 5.2))
    lo = min(df.v_peak_min.min(), df.sim_kmh_mean.min()) - 3
    hi = max(df.v_peak_max.max(), df.sim_kmh_mean.max()) + 3
    ax.plot([lo, hi], [lo, hi], color=AXIS, lw=1, zorder=1)
    for corr, color, label in [(False, ORANGE, "other screened links in the model"), (True, BLUE, "corridor links")]:
        d = df[df.corridor == corr]
        ax.errorbar(d.v_peak, d.sim_kmh_mean, xerr=[d.v_peak - d.v_peak_min, d.v_peak_max - d.v_peak],
                    yerr=d.sim_kmh_sd_over_seeds, fmt="o", ms=6, color=color, ecolor=color, elinewidth=0.8,
                    capsize=0, markeredgecolor=SURFACE, markeredgewidth=1.2, label=label, zorder=3)
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_xlabel("observed AM speed, km/h (median of 6 mornings; bar = daily range)")
    ax.set_ylabel("simulated car speed, km/h (mean of seeds; bar = SD)")
    ax.set_title(f"Calibration: RMSE {cal['rmse_kmh']:.1f} km/h over {cal['targets']} links", loc="left",
                 fontsize=10, color=INK)
    ax.grid(color=GRID, lw=0.6)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(FIG / "calibration.png", dpi=130)
    plt.close(fig)


def forest_plot():
    s = load_json(OUT / "results" / "summary.json")
    order = [k for k in s["results"] if k != "baseline"]
    labels = {k: v["label"] for k, v in s["schemes"].items()}
    panels = [("bus_tt_mean_s", "Bus corridor time, mean (s)"), ("bus_tt_p90_s", "Bus corridor time, P90 (s)"),
              ("car_delay_veh_h", "General traffic delay (veh-h)"), ("person_delay_h", "Person delay (person-h)")]
    fig, axes = plt.subplots(1, len(panels), figsize=(13, 3.6), sharey=True)
    for ax, (k, title) in zip(axes, panels):
        for i, sc in enumerate(order):
            d = s["results"][sc][k]["vs_baseline"]
            ax.plot([d["lo"], d["hi"]], [i, i], color=BLUE, lw=2, solid_capstyle="round")
            ax.plot([d["mean"]], [i], marker="o", ms=7, color=BLUE, markeredgecolor=SURFACE, markeredgewidth=1.5)
        ax.axvline(0, color=INK2, lw=0.8)
        ax.set_title(title, loc="left", fontsize=9, color=INK)
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.set_xlabel("scheme minus baseline")
    axes[0].set_yticks(range(len(order)))
    axes[0].set_yticklabels([labels[k] for k in order], fontsize=8)
    axes[0].invert_yaxis()
    fig.suptitle(f"Paired differences from the baseline, mean and 95% CI over {len(s['seeds'])} seeds "
                 "(negative = less time or delay)", x=0.01, ha="left", fontsize=10, color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "results_paired_differences.png", dpi=130)
    plt.close(fig)


def delay_profile():
    df = pd.read_csv(OUT / "results" / "bus_edge_delay.csv")
    _, stop_pos, _, signals = corridor_layout()
    fig, ax = plt.subplots(figsize=(11, 3.6))
    for sc, color, label in [("baseline", BLUE, "baseline"), ("bus_lane_extended", ORANGE, "(b) extended bus lane"),
                             ("tsp", AQUA, "(c) TSP")]:
        d = df[df.scheme == sc].sort_values("end_m")
        if d.empty:
            continue
        ax.step(d.end_m, d.bus_delay_mean_s, where="pre", color=color, lw=2, label=label)
    for s in signals:
        ax.axvline(s["pos"], color=INK2 if s["kind"] == "junction" else AXIS, lw=0.8,
                   ls="-" if s["kind"] == "junction" else (0, (2, 2)))
    for p in stop_pos.values():
        ax.plot([p], [0], marker="o", ms=5, color=MUTED, clip_on=False)
    ax.set_xlabel("distance along the southbound corridor (m); lines = signals, dots = stops")
    ax.set_ylabel("mean bus delay per edge (s)")
    ax.set_title("Where buses lose time (delay beyond free-flow, excluding dwell), by corridor edge", loc="left",
                 fontsize=10, color=INK)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "bus_delay_profile.png", dpi=130)
    plt.close(fig)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    corridor_map()
    scheme_plans()
    if (OUT / "calibration" / "links_at_chosen.csv").exists():
        calibration_plot()
    if (OUT / "results" / "summary.json").exists():
        forest_plot()
        delay_profile()


if __name__ == "__main__":
    main()
